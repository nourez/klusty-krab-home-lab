#!/usr/bin/env python3
"""Back up and unpack a RoMM library on the retrogaming filesystem."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import stat
import zipfile


PRESERVE = set("""
arcade mame mame-advmame mame2003 mame2003-plus advmame fbneo fba fbalpha
neogeo neogeocd neogeo-cd neogeoaes neogeomvs neogeoarcade aes mvs
naomi naomi2 naomigd atomiswave gaelco daphne singe model1 model2 model3
cps1 cps2 cps3 system16 system32 lindbergh teknoparrot triforce
cave cave3rd taito typex zinc finalburnneo finalburnalpha cdi dos win win3x win9x
""".split())


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def inventory(root):
    entries = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError(f"Unexpected filesystem entry: {path}")
        if path.is_file():
            entries[path.relative_to(root).as_posix()] = digest(path)
    return entries


def fingerprint(root):
    entries = {}
    for path in sorted(root.rglob("*")):
        status = path.lstat()
        entries[path.relative_to(root).as_posix()] = [
            status.st_mode, status.st_ino, status.st_size,
            status.st_mtime_ns, status.st_ctime_ns,
        ]
    return entries


def archive_plan(root, path, occupied):
    relative = path.relative_to(root)
    if relative.parts[0].lower() in PRESERVE:
        return {"archive": relative.as_posix(), "keep": "archive-dependent platform"}
    try:
        with zipfile.ZipFile(path) as archive:
            members = []
            names = set()
            for entry in archive.infolist():
                member = PurePosixPath(entry.filename)
                mode = stat.S_IFMT(entry.external_attr >> 16)
                if (member.is_absolute() or ".." in member.parts or not member.parts
                        or any(char in entry.filename for char in "\\\x00:\r\n")
                        or mode not in (0, stat.S_IFREG, stat.S_IFDIR)
                        or entry.flag_bits & 1):
                    raise ValueError("unsafe or encrypted archive member")
                if entry.is_dir():
                    continue
                folded = member.as_posix().casefold()
                if folded in names:
                    raise ValueError("duplicate archive member")
                names.add(folded)
                members.append(entry)
            if len(members) == 1:
                member = PurePosixPath(members[0].filename)
                if not member.suffix or member.suffix.lower() in {".zip", ".7z", ".rar", ".txt", ".nfo", ".cue", ".m3u"}:
                    raise ValueError("single member is not a standalone ROM")
                target = relative.with_suffix(member.suffix)
                outputs = [target]
            elif any(PurePosixPath(item.filename).suffix.lower() in {".cue", ".m3u"} for item in members):
                group = relative.with_suffix("")
                outputs = [group / item.filename for item in members]
            else:
                raise ValueError("ambiguous or empty archive")
            for output in outputs:
                folded = output.as_posix().casefold()
                parents = [parent.as_posix().casefold() for parent in output.parents]
                if folded in occupied or any(occupied.get(parent) == "file" for parent in parents):
                    raise ValueError(f"destination collision: {output}")
            for output in outputs:
                occupied[output.as_posix().casefold()] = "file"
                for parent in output.parents:
                    occupied.setdefault(parent.as_posix().casefold(), "directory")
            return {"archive": relative.as_posix(),
                    "bytes": sum(item.file_size for item in members),
                    "outputs": {item.filename: output.as_posix() for item, output in zip(members, outputs)}}
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        return {"archive": relative.as_posix(), "keep": str(error)}


def plan(root):
    entries = list(root.rglob("*"))
    occupied = {path.relative_to(root).as_posix().casefold(): "directory" if path.is_dir() else "file"
                for path in entries}
    return [archive_plan(root, path, occupied) for path in sorted(entries)
            if path.suffix.lower() == ".zip" and path.is_file()]


def write_json(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n")
    temporary.replace(path)


def stage(source, backup):
    if backup.exists():
        if (backup / "staged.sha256.json").is_file():
            print("Verified staging manifest already exists. Run verify before cutover.")
            return
        raise ValueError(f"Backup directory already exists. Preserve it and use a fresh run ID: {backup}")
    migration = plan(source)
    tree_size = sum(path.stat().st_size for path in source.rglob("*") if path.is_file())
    expanded = sum(item.get("bytes", 0) for item in migration)
    needed = 2 * tree_size + expanded + 5 * 2**30
    if shutil.disk_usage(source).free < needed:
        raise ValueError(f"Insufficient free space for backup and staging. Need {needed} bytes.")
    backup.mkdir(mode=0o700, parents=True)
    print("Copying and verifying original ROM tree", flush=True)
    original = inventory(source)
    shutil.copytree(source, backup / "original")
    if original != inventory(backup / "original"):
        raise ValueError("Backup checksum mismatch")
    write_json(backup / "original.sha256.json", original)
    staged = backup / "staged"
    shutil.copytree(backup / "original", staged)
    print("Extracting approved archives into staging", flush=True)
    for item in migration:
        if "outputs" not in item:
            continue
        archive_path = staged / item["archive"]
        with zipfile.ZipFile(archive_path) as archive:
            for member, relative in item["outputs"].items():
                target = staged / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(member) as contents, target.open("xb") as output:
                    shutil.copyfileobj(contents, output)
                if target.stat().st_size != archive.getinfo(member).file_size:
                    raise ValueError(f"Extraction size mismatch: {target}")
        archive_path.unlink()
    write_json(backup / "plan.json", migration)
    source_before = fingerprint(source)
    if original != inventory(source) or source_before != fingerprint(source):
        raise ValueError("The live ROM tree changed during staging")
    snapshots = {"source": source_before, "original": fingerprint(backup / "original"),
                 "staged": fingerprint(staged)}
    write_json(backup / "staged.sha256.json", inventory(staged))
    if snapshots != tree_fingerprints(source, backup):
        raise ValueError("A migration tree changed during verification")
    write_json(backup / "verified-fingerprints.json", snapshots)
    print(f"Verified backup and staging complete: {backup}", flush=True)


def tree_fingerprints(source, backup):
    return {"source": fingerprint(source), "original": fingerprint(backup / "original"),
            "staged": fingerprint(backup / "staged")}


def verify(source, backup):
    before = tree_fingerprints(source, backup)
    for tree, manifest in ((source, "original"), (backup / "original", "original"),
                           (backup / "staged", "staged")):
        print(f"Verifying {tree}", flush=True)
        if inventory(tree) != json.loads((backup / f"{manifest}.sha256.json").read_text()):
            raise ValueError(f"Checksum mismatch: {tree}")
    if before != tree_fingerprints(source, backup):
        raise ValueError("A migration tree changed during verification")
    write_json(backup / "verified-fingerprints.json", before)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["plan", "stage", "verify", "cutover", "rollback"])
    parser.add_argument("--retrogaming", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    if not args.run_id or any(char not in "0123456789TtZz-_" for char in args.run_id):
        parser.error("Use a timestamp for --run-id")
    source = args.retrogaming / "ROMS"
    backup = args.retrogaming / "ROMM-MIGRATION-BACKUPS" / args.run_id
    previous = backup / "pre-cutover"
    if args.action == "plan":
        print(json.dumps(plan(source)))
    elif args.action == "stage":
        stage(source, backup)
    elif args.action == "verify":
        verify(source, backup)
    elif args.action == "cutover":
        verified = backup / "verified-fingerprints.json"
        if not verified.is_file():
            verify(source, backup)
        if json.loads(verified.read_text()) != tree_fingerprints(source, backup):
            raise ValueError("A migration tree changed after verification. Run verify again.")
        source.rename(previous)
        try:
            (backup / "staged").rename(source)
        except OSError:
            previous.rename(source)
            raise
    else:
        if not previous.is_dir():
            raise ValueError("No pre-cutover tree to restore")
        if source.exists():
            source.rename(backup / "post-cutover")
        previous.rename(source)


if __name__ == "__main__":
    main()
