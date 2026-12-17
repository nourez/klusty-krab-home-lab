# RoMM production operations

RoMM indexes the files Samba serves at `smb://10.0.0.247/ROMs`. Both services
use `/mnt/retrogaming/ROMS` on `klusty-krab-node-1`. RoMM can write to the library for web uploads.
You can also copy ROMs over SMB and rescan the affected platform. The
existing platform folders fit RoMM's default layout. Check uncommon platforms
in Library Management and add folder aliases there if needed.

## Deploy and verify RoMM

The root Argo CD Application discovers `apps/romm-app.yaml`. The
`romm/romm-credentials` Secret must exist with independent random values for
`database-password`, `database-root-password`, and `auth-secret`. Preserve this
Secret across redeployments. Take a database backup and a RoMM data volume backup
before experimenting with save sync.

Get the LAN IP with `kubectl -n romm get svc romm`. Complete the first-run
wizard, create your administrator account, and scan GBA and a few other
representative platforms. Confirm you can download a game. Copy a disposable ROM
over SMB and rescan its platform to confirm RoMM sees the new file.

## Save bridge

The bridge reads the existing `/mnt/retrogaming/Saves` tree and uploads matched
saves to the RoMM account that owns the API token in Secret
`romm/romm-save-pilot`. The pilot's deployment and history claim retain their
original names. The dashboard is available with
`kubectl -n romm port-forward deploy/romm-save-pilot 18080:8080`.

Use the dashboard to review unmatched titles and conflicts. Keep upload-only
mode until a disposable save has passed a round trip for the group being enabled.
The standalone Dolphin, Cemu, and Eden trees continue to sync using their existing
Syncthing folders. Validate each format before giving it a RoMM writer.

## Production migration

The production backup is under
`/mnt/retrogaming/ROMM-MIGRATION-BACKUPS/20261217`. This directory sits outside
the ROM library and shares its physical disk. Keep it until every device passes
its acceptance checks.

Run `tools/romm/migrate_roms.py` on the storage node or in a temporary pod that
mounts `/mnt/retrogaming`. Pass the same `--retrogaming` and `--run-id` to all
subcommands. Start with `plan`, then run `stage` for a checksummed ROM backup and
extraction. Back up the database, assets, configuration, and save trees separately
into the same dated directory and test the database restore. With RoMM, the save
bridge, and the ROM Samba deployment stopped, run `cutover`. The tool checks the
ROM manifests before switching trees. Remount the library by starting the
deployments from Git and rescan RoMM. If the cutover fails, stop those writers
again and run `rollback`, which keeps the post-cutover tree for recovery.

Use the existing Cloudflare Tunnel with `romm.nourez.net` as the public hostname
and `http://romm.romm.svc.cluster.local:80` as its origin. The namespaced Issuer
uses `romm-cloudflare-dns` and writes the trusted certificate into `romm-tls`.
After the Certificate is Ready, configure AdGuard to resolve the exact hostname
to `10.0.0.225` and verify HTTPS from the LAN and an external connection.

## Device checklist

Back up each client's local saves and emulator configuration before pairing.
Use the same RoMM account as the GBA bridge. Test with one game before enabling
larger sync sets, and keep one active save sync method per local directory.

1. **RetroBat on the Windows 10 CRT VM.** Install RomMBat, point it at
   `https://romm.nourez.net`, and sync a small GBA set. Verify RetroBat launches
   the game on the CRT with the existing video settings, resumes an in-game save,
   and sends and retrieves a new disposable save.
2. **Steam Deck.** Install RetroDECK and the Tender Decky plugin. Pair to the
   same server, install one game, launch from Steam Gaming Mode, and verify a
   save round trip before widening the library.
3. **Linux PC.** Open the HTTPS library in the browser and confirm it can play
   and resume a game. If you prefer local RetroArch, check whether its build
   supports WebDAV Cloud Sync before switching that emulator's save directory.
4. **iPhone with Manic Emulator.** Pair Manic on the home LAN, import the
   uncompressed Metroid: Zero Mission (USA) from RoMM, and use Manic's manual
   sync to pull its in-game save. Confirm your save slot loads. Test upload
   only if the installed Manic build offers it.

Resume the Thor after its repair. Its existing Syncthing paths and folder IDs
remain the compatibility path for Cocoon.
