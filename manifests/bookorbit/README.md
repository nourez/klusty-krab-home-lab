# BookOrbit

BookOrbit is the selected replacement for Grimmory, Audiobookshelf, ABS-KoSync
and ABS-Hardcover sync as of 2026-10-15. Those services are being retired; see
[retirement rollout](../../apps-archive/README.md). BookOrbit uses its dedicated
writable ebook, audiobook and comics folders. Retirement does not automatically
move media, import history, or configure integrations.

## Verified upstream configuration (3.14.0)

- [BookOrbit 3.14.0](https://github.com/bookorbit/bookorbit/releases/tag/v3.14.0)
  publishes `ghcr.io/bookorbit/bookorbit:3.14.0` for amd64 and arm64.
  The API and download-cache-cleanup helper use the same pinned GHCR
  multi-platform digest; the read-aloud worker is pinned to its matching release.
- [Official installation](https://bookorbit.app/installation) and
  [Compose](https://github.com/bookorbit/bookorbit/blob/main/docker-compose.yml)
  use port 3000, `/data`, PostgreSQL plus pgvector, and `POSTGRES_*`,
  `JWT_SECRET`, `SETUP_BOOTSTRAP_TOKEN`, `APP_URL`, `PUID` and `PGID`.
- Database: upstream's `pgvector/pgvector:pg18`, pinned to the multi-architecture
  digest for PostgreSQL 18.7. PostgreSQL 16+
  requires `uuid-ossp`, `pg_trgm`, `unaccent` and `vector`. The app runs database
  migrations at startup; verify the extensions after rollout.
- App probes use upstream's `/api/v1/health`; database probes use `pg_isready`.
- Writable storage must have local filesystem semantics; upstream does not
  support network/distributed writable filesystems. No Longhorn is used.

## Storage and prerequisites

The repository's actual media root is `/mnt/media`, not `/media`. During
preflight, Grimmory reported `/books` backed by ext4 on `/dev/sdc`, with owner
1000:1000. Verify the host mount again before creating directories.

Run on `klusty-krab-node-1`:

```sh
findmnt -T /mnt/media -o SOURCE,TARGET,FSTYPE,OPTIONS
mountpoint /mnt/media
df -h /mnt/media
sudo install -d -m 0755 -o 1000 -g 1000 \
  /mnt/media/BookOrbit/app /mnt/media/BookOrbit/books \
  /mnt/media/BookOrbit/audiobooks /mnt/media/BookOrbit/comics
sudo install -d -m 0700 /mnt/media/BookOrbit/postgres
```

Do not proceed if the USB drive is absent or the target resolves to the node's
root filesystem. Keep the drive mounted before k3s starts. The local PV paths
must exist; Kubernetes does not create them. The PostgreSQL init container sets
only its mounted volume root to the image's `postgres:postgres` owner and mode
0700. This allows PostgreSQL to traverse a directory created by root. The image
entrypoint initializes and owns its dedicated `pgdata` subdirectory. Never
recursively chown the media root.

- App and database have dedicated local PVs/PVCs, node affinity, `Retain`, and
  Argo `Prune=false`. Namespace and PVCs are also protected from pruning.
- PV capacities of 10Gi are binding declarations, **not disk quotas**. Both
  directories share the USB drive's free space. Monitor disk usage.
- `/mnt/media/BookOrbit/books` -> `/books/ebooks`: writable ebook library.
- `/mnt/media/BookOrbit/audiobooks` -> `/books/audiobooks`: writable audio library.
- `/mnt/media/BookOrbit/comics` -> `/books/comics`: writable comics library.
- `/mnt/media/BookOrbit/app` -> `/data`: writable BookOrbit state.
- Media directories must be owned by UID/GID 1000:1000. Startup adjusts
  ownership under `/data`, but does not repair the media directories.
- Uploads, folder creation, renames and metadata writeback can use BookOrbit's
  own libraries. Retained Grimmory and Audiobookshelf folders are not mounted
  or automatically migrated; verify any desired titles exist in BookOrbit before
  removing old data. The mounts listed above remain the current media locations.
- When upgrading from the initial shared-library manifests, remove any library
  configured for `/books/evaluation` from BookOrbit settings and review libraries
  using `/books/ebooks` and `/books/audiobooks`: those paths now point to fresh
  dedicated folders. The old `app/evaluation-books` directory is retained on disk
  but no longer mounted as a library; no files are moved or deleted. Do not run
  a missing-file cleanup against old library records until reviewing them.
- This is application/data isolation, not a security boundary for a compromised
  hostPath workload. PostgreSQL ingress is restricted to BookOrbit pods.

## Secrets

Create a dedicated `bookorbit-secrets` Secret out of band. Do not commit it or
reuse existing app/integration credentials. This script generates six
independent values without printing them or putting them in command arguments:

```sh
kubectl apply -f manifests/bookorbit/namespace.yaml
python3 - <<'PY'
import json, secrets, subprocess
values = {
    "POSTGRES_PASSWORD": secrets.token_hex(24),
    "JWT_SECRET": secrets.token_hex(32),
    "SETUP_BOOTSTRAP_TOKEN": secrets.token_hex(16),
    "BOOK_REQUEST_ENCRYPTION_KEY": secrets.token_hex(32),
    "READ_ALOUD_WORKER_TOKEN": secrets.token_hex(32),
    "AI_ENCRYPTION_KEY": secrets.token_hex(32),
}
resource = {
    "apiVersion": "v1", "kind": "Secret",
    "metadata": {"name": "bookorbit-secrets", "namespace": "bookorbit"},
    "type": "Opaque", "stringData": values,
}
existing = subprocess.run(
    ["kubectl", "-n", "bookorbit", "get", "secret", "bookorbit-secrets",
     "--ignore-not-found", "-o", "name"],
    check=True, capture_output=True, text=True,
)
if existing.stdout.strip():
    raise SystemExit("Secret already exists; do not rotate initialized database credentials")
subprocess.run(["kubectl", "create", "-f", "-"],
               input=json.dumps(resource), text=True, check=True)
PY
```

Retrieve the setup bootstrap token privately when opening the setup wizard:

```sh
kubectl -n bookorbit get secret bookorbit-secrets \
  -o jsonpath='{.data.SETUP_BOOTSTRAP_TOKEN}' | base64 --decode
```

Back up the Secret securely with the database and app data. Do not regenerate
the database password for an already initialized PGDATA directory.

`BOOK_REQUEST_ENCRYPTION_KEY` is a 32-byte random key encoded as 64 hex
characters (equivalent to `openssl rand -hex 32`). BookOrbit uses it to encrypt
saved download-client credentials. Preserve it with backups; replacing it can
make existing credentials unreadable. For an existing installation, add only
this missing key to the Secret, keeping all other values intact, before syncing
the deployment. Restart BookOrbit after adding the key if the deployment's
Secret reference is already present.

## AI provider encryption (BookOrbit 3.9.0+)

`AI_ENCRYPTION_KEY` encrypts saved AI provider keys and header values. It must
be an independent 32-byte random key encoded as 64 hex characters, as described
in the [upstream AI provider guide](https://github.com/bookorbit/bookorbit/blob/v3.9.0/docs/AI_PROVIDERS.md).
The deployment reads it from `bookorbit-secrets`. Back it up with the database;
replacing it makes previously saved AI credentials unreadable.

For an existing installation, run this before syncing the deployment. It adds
only the missing key and preserves all existing credentials without printing them:

```sh
python3 - <<'PY'
import json, secrets, subprocess
kubectl = ["kubectl", "--request-timeout=15s", "-n", "bookorbit"]
resource = json.loads(subprocess.check_output(
    [*kubectl, "get", "secret", "bookorbit-secrets", "-o", "json"], text=True))
if resource.get("data", {}).get("AI_ENCRYPTION_KEY"):
    print("AI_ENCRYPTION_KEY already exists; preserving it")
else:
    patch = {
        "metadata": {"resourceVersion": resource["metadata"]["resourceVersion"]},
        "stringData": {"AI_ENCRYPTION_KEY": secrets.token_hex(32)},
    }
    subprocess.run(
        [*kubectl, "patch", "secret", "bookorbit-secrets", "--type=merge",
         "--patch-file=/dev/stdin"],
        input=json.dumps(patch), text=True, check=True, capture_output=True)
    print("AI_ENCRYPTION_KEY added")
PY
```

Merge the deployment change and let Argo CD sync it. The new environment variable
triggers a rollout. If the reference was already deployed, restart BookOrbit
after adding the Secret key. Then retry saving the provider in Settings → Server → AI.

## CPU read-aloud worker

The API uses `ghcr.io/bookorbit/bookorbit:3.14.0`. The worker uses the
matching published `ghcr.io/bookorbit/bookorbit-read-aloud-worker:3.14.0`, pinned
to its GHCR multi-platform digest (linux/amd64 and linux/arm64). Configuration,
authenticated `/health`, UID/GID and filesystem layout follow
[upstream read-aloud documentation](https://github.com/bookorbit/bookorbit/blob/main/docs/READ_ALOUD.md),
the [3.14.0 Compose file](https://github.com/bookorbit/bookorbit/blob/v3.14.0/docker-compose.yml)
and [worker image](https://github.com/bookorbit/bookorbit/blob/v3.14.0/workers/read-aloud/Dockerfile).

This aligns an existing EPUB with its audiobook; it does not synthesize speech.
The worker runs one job at a time, explicitly on CPU, with requests of 150m CPU
and 1Gi RAM and limits of 2000m CPU and 4Gi RAM. Leave batch size and dtype at
upstream defaults until measured. The N100 node had approximately 8Gi RAM in
use at preflight; the worker's limit is a ceiling, not reserved headroom.

`read-aloud-worker.yaml` adds a single-replica Recreate Deployment and ClusterIP
Service at `bookorbit-read-aloud-worker:8787`. An ingress NetworkPolicy permits
only same-namespace BookOrbit pods. No public route is needed. Outbound traffic
remains allowed: first use of a language downloads its model over HTTPS
(approximately 190MB for English).

The three libraries use exactly the API's paths, mounted read-only in the
worker. Its only writable data mount is `bookorbit-data` with `subPath:
read-aloud` at `/data/read-aloud`; the API already sees this at
`/data/read-aloud`. ReadWriteOnce allows these two pods on the same node. Jobs,
scratch files and the model cache persist on the existing local USB volume;
the worker does not mount the rest of the API data. There is no new PVC, quota,
GPU allocation or model cache on the node root filesystem.

Before merging/syncing this change:

1. Back up app/database state and the Secret. On `klusty-krab-node-1`, verify the
   USB mount as above, then ensure the shared directory exists and is writable
   by UID/GID 1000. Preflight found it already present and correctly owned:

   ```sh
   sudo install -d -m 0755 -o 1000 -g 1000 /mnt/media/BookOrbit/app/read-aloud
   ```

2. Add only the missing token to the existing Secret. This preserves database
   and encryption credentials and never prints the token. Do not run the fresh
   installation Secret generator above against an initialized installation.

   ```sh
   python3 - <<'PY'
   import json, secrets, subprocess
   resource = json.loads(subprocess.check_output([
       "kubectl", "-n", "bookorbit", "get", "secret", "bookorbit-secrets", "-o", "json",
   ]))
   if resource.get("data", {}).get("READ_ALOUD_WORKER_TOKEN"):
       raise SystemExit("Token already exists; preserving it")
   patch = {
       "metadata": {"resourceVersion": resource["metadata"]["resourceVersion"]},
       "stringData": {"READ_ALOUD_WORKER_TOKEN": secrets.token_hex(32)},
   }
   subprocess.run([
       "kubectl", "-n", "bookorbit", "patch", "secret", "bookorbit-secrets",
       "--type=merge", "--patch-file=/dev/stdin",
   ], input=json.dumps(patch), text=True, check=True)
   PY
   ```

3. Review and merge the PR, then let Argo CD sync. Both containers reference
   `bookorbit-secrets/READ_ALOUD_WORKER_TOKEN`; the API gets
   `READ_ALOUD_WORKER_URL` from its ConfigMap. The API Deployment change causes
   a rollout. If rotating the token later, restart both Deployments through an
   authorized rollout because environment variables do not refresh in place.

After Argo sync, verify rollout and authenticated API-to-worker connectivity
without printing the token:

```sh
kubectl -n argocd get application bookorbit
kubectl -n bookorbit rollout status deployment/bookorbit --timeout=600s
kubectl -n bookorbit rollout status deployment/bookorbit-read-aloud-worker --timeout=600s
kubectl -n bookorbit exec deployment/bookorbit -- node -e '
fetch(process.env.READ_ALOUD_WORKER_URL+"/health", {
  headers: {authorization: "Bearer "+process.env.READ_ALOUD_WORKER_TOKEN},
  signal: AbortSignal.timeout(10000)
}).then(async r=>{if(!r.ok)throw Error("HTTP "+r.status);console.log(await r.json())})
  .catch(e=>{console.error(e.message);process.exit(1)})'
kubectl -n bookorbit exec deployment/bookorbit-read-aloud-worker -- sh -c \
  'id; cat /proc/mounts; df -h /data/read-aloud'
kubectl -n bookorbit top pods
kubectl top nodes
kubectl -n bookorbit logs deployment/bookorbit-read-aloud-worker --tail=100
```

Expect version `3.14.0`, CPU device, all three readable library roots, and free
space on the data volume. Confirm all `/books/*` mounts report `ro` and
`/data/read-aloud` reports `rw`. Readiness/startup/liveness probes authenticate
against `/health`; tokens are never embedded in probe arguments.

Run a small, legally owned EPUB plus matching audiobook through Book Details →
Files → Create read-aloud. Both must be files of the same book in a qualifying
multi-file library. Select the narration language and sentence highlighting.
Record the job ID, input duration, elapsed time and starting restart counts.
While it runs, use separate terminals for:

```sh
kubectl -n bookorbit logs -f deployment/bookorbit-read-aloud-worker --since=5m
kubectl -n bookorbit get pods -l app=bookorbit-read-aloud-worker -w
watch -n 10 'kubectl -n bookorbit top pods; kubectl top nodes'
```

Check model download, audio preparation, CPU inference, alignment and validation
in the job activity log; periodically repeat the authenticated health command
while inference is active. Confirm no OOM kills/restarts or node memory pressure,
and record peak sampled CPU/memory (the CPU ceiling is two cores). Check free
disk space: upstream estimates roughly 4× selected audio + 7× EPUB + emissions
(about 115MB per 10h audio) + 512MB, with another output copy needed to publish.
The existing PVC capacity is a binding declaration, not a quota.

Review chapter match rates before publishing. If review is required, inspect
unmatched chapters and re-sync or discard. For the sample, choose Keep both
when offered, publish only after review, then verify highlighting, audio seeking
and offline reading in a supported client. Confirm source EPUB/audio remain
intact. Record results and resource samples before calling runtime validation
complete. CPU jobs may take hours; a healthy HTTP endpoint alone is insufficient.

If rollout fails, inspect events/logs for missing token, subPath permissions,
image pull errors or model download failures. If a job exhausts the 4Gi limit,
retain its job folder and investigate before increasing limits on this 16Gi
host. Reverting this PR through GitOps disables the worker and API integration;
the existing retained data PVC, libraries and added Secret key remain intact.

## GitOps rollout and initial Cloudflare Tunnel access

1. Prepare the node directories and Secret before publishing the app manifest.
2. Merge the BookOrbit-only changes to the branch tracked by `root-app` (`HEAD`
   resolves to the repository default branch). Root-app discovers
   `apps/bookorbit-app.yaml` and BookOrbit automatically syncs.
3. In the existing remotely managed Cloudflare Tunnel, add one published
   application route:
   - Hostname: `bookorbit.nourez.net`
   - Service type: HTTP
   - URL: `http://bookorbit.bookorbit.svc.cluster.local:80`
   - Path: leave empty to cover the API, downloads and `/socket.io/`.
   This matches the live remotely managed route verified on 2026-10-09.
   Cloudflare terminates public HTTPS; the connector reaches the ClusterIP app
   Service directly. No HTTP Host Header override is required for this route.
   No router port forward, new MetalLB IP, or cloudflared manifest edit is needed.
4. `APP_URL` and `CLIENT_URL` are already `https://bookorbit.nourez.net`.
   Use this same URL in the web, iOS and KOReader clients. A browser-only Access
   login can interfere with native clients; evaluate that separately rather than
   placing an untested interactive login flow in front of the BookOrbit APIs.
5. Complete the bootstrap wizard and create an administrator account. Leave
   Hardcover disconnected and all migration credentials absent.

Cloudflare hostname/DNS routes are dashboard-managed, outside this GitOps repo.
Existing routes must remain unchanged. Cloudflare plan limits on uploads and
long requests should be tested with representative files before relying on
remote imports. A hostname response alone is not proof that audiobook seeking,
downloads or Watch transfers work.

### Local HTTPS and AdGuard split DNS

LAN clients using AdGuard resolve `bookorbit.nourez.net` to Traefik at
`10.0.0.225`. This keeps uploads and downloads on the LAN while the same HTTPS
URL uses the Cloudflare Tunnel off the LAN. `http://10.0.0.225` is available for
direct IP testing.

1. Provision the `bookorbit-cloudflare-dns` Secret in namespace `bookorbit`
   with a Cloudflare DNS API token under `api-token`. Use the same `nourez.net`
   zone permissions documented for [Jellyfin](../jellyfin/README.md#one-time-credential-setup).
   Cert-manager uses DNS-01 to issue and renew `bookorbit-tls`.
2. After Argo syncs, verify trusted HTTPS directly against Traefik.

   ```sh
   kubectl -n bookorbit wait --for=condition=Ready certificate/bookorbit-tls --timeout=300s
   curl --fail --resolve bookorbit.nourez.net:443:10.0.0.225 \
     https://bookorbit.nourez.net/api/v1/health
   ```

3. In AdGuard Home at `http://10.0.0.241`, add an exact DNS rewrite for
   `bookorbit.nourez.net` to `10.0.0.225` under **Filters → DNS rewrites**.
   AdGuard stores the rewrite on its PVC.
4. From a LAN client using AdGuard, verify the hostname returns `10.0.0.225`
   and check that AAAA queries do not return a public address. Test a file
   upload on the LAN and open the same hostname from a cellular connection.

## Validation

BookOrbit requests 1Gi of memory and has a 4Gi limit. Its Node old-space heap is
explicitly capped at 2048MB, leaving room for buffers, native allocations and
other container memory. The initial 2Gi limit resulted in OOM kills during
evaluation. Increasing the container limit with `auto` heap sizing would also
increase the heap, so keep the explicit setting while monitoring memory and
restart counts. This provides headroom; it does not establish or fix the cause
of any application memory growth.

From the repository:

```sh
yamllint -d relaxed apps/bookorbit-app.yaml manifests/bookorbit/*.yaml
kubeconform -summary -ignore-missing-schemas manifests/bookorbit/*.yaml
kubectl apply --dry-run=server -f manifests/bookorbit/
kubectl apply --dry-run=server -f apps/bookorbit-app.yaml
```

Live rollout:

```sh
kubectl -n argocd get application bookorbit
kubectl -n bookorbit get pvc,pods,services
kubectl -n bookorbit rollout status deployment/bookorbit-postgres --timeout=300s
kubectl -n bookorbit rollout status deployment/bookorbit --timeout=600s
kubectl -n bookorbit logs deployment/bookorbit --tail=100
kubectl -n bookorbit exec deployment/bookorbit-postgres -- \
  psql -U bookorbit -d bookorbit -c \
  "SELECT extname FROM pg_extension WHERE extname IN ('uuid-ossp','pg_trgm','unaccent','vector');"
curl --fail https://bookorbit.nourez.net/api/v1/health
kubectl -n bookorbit exec deployment/bookorbit -- sh -c \
  'awk '\''$2 == "/books/ebooks" || $2 == "/books/audiobooks" || $2 == "/books/comics" {print $2, $4}'\'' /proc/mounts'
```

All three dedicated media mounts must report `rw`. Verify folder creation and an
upload in each library through BookOrbit. Check the active Argo apps remain
healthy and verify the retired services using the retirement runbook. Backups must cover all three media directories as well as app/database state.

Client and integration validation (initial evaluation checklist):

1. Create separate libraries using `/books/ebooks`, `/books/audiobooks` and
   `/books/comics`.
   Upload independent books or explicitly copy sample files into these new
   directories; do not move files out of the existing libraries. Use Folder as
   Book for multi-track audiobooks. Confirm counts and representative titles.
2. On cellular, log into the official BookOrbit iOS app, play/seek an audiobook,
   download it, play offline, reconnect and verify progress reconciliation.
   Upstream requires server 3.0+, iOS 26+, and watchOS 26+ for Watch features.
3. Transfer an audiobook to Watch and play offline with the phone unavailable.
4. Pair a test KOReader profile with BookOrbit's official plugin. Test sync in
   both directions without changing the existing bridge/client profiles.
5. Test CrossPoint KoSync separately against the pinned server and record the
   firmware version; compatibility has had upstream regressions. Do not assume
   the KOReader plugin and CrossPoint share exact position representations.
6. Put a legally owned test EPUB3 with SMIL media overlays and embedded narration
   in `/books/ebooks`; test Read Along and offline playback. Separate EPUB
   and M4B files alone do not provide sentence-aligned read-along timing.
7. Hardcover is a required later test, but **do not supply a token or enable
   sync until explicitly approved**. Use selected books only when approved,
   verify matches and edition page counts, and test with an isolated book.
   ABS-Hardcover sync is retired and no longer owns synchronization. BookOrbit
   is the intended integration owner, but retirement does not enable its
   Hardcover integration or prove it is configured. Verify BookOrbit settings
   and obtain approval before enabling it; avoid competing writers.
8. History import is a separate evaluation step after scanning: back up
   BookOrbit, perform a dry run and review user/path mapping before import.
   Upstream supports Grimmory and ABS, with source-dependent omissions; this
   repo's ABS 2.34.0 is older than the docs' tested 2.36.0. No source database,
   credential, or live config PVC is attached by this deployment.

References: [Hardcover](https://bookorbit.app/hardcover/),
[migration](https://bookorbit.app/migration/),
[read-along](https://bookorbit.app/storyteller-read-aloud/),
[KOReader](https://bookorbit.app/koreader/),
[CrossPoint issue](https://github.com/bookorbit/bookorbit/issues/951).

## Backup and rollback

Back up the dedicated BookOrbit database with `pg_dump`, app state, the Secret
and all three media directories before image upgrades or history imports. Do not
copy live PGDATA as a database backup. Stop BookOrbit while taking a consistent app/database backup;
set replicas to zero **in git**, since Argo self-heal reverts live scaling.

To stop BookOrbit, set both BookOrbit deployment replicas to zero in git
and let Argo sync. Remove only `bookorbit.nourez.net` from the Cloudflare Tunnel.
Archived services do not restart automatically; restore them explicitly using
the retirement runbook if needed.

For removal, first stop BookOrbit via git, then remove its app and manifests.
Since the child Application has no cascade finalizer, deleting it alone does
not remove its workloads. Explicitly remove only BookOrbit's Deployments,
Services, ConfigMap, IngressRoute and NetworkPolicy if they remain. Keep its
namespace, Secrets, PVCs, PVs and `/mnt/media/BookOrbit` directories until the
evaluation data is no longer needed. Do not delete the namespace: that would
also delete its Secrets and PVCs.

For a failed upgrade, restore the corresponding database backup into a fresh
BookOrbit-only data directory and restore matching app state and image version.
Reverting an image alone may fail after automatic schema migrations. Never
delete or restore over existing Audiobookshelf/Grimmory directories.
