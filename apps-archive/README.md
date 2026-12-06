# Archived applications

These Argo CD Application definitions are kept for reference outside the
root application's sync path.

ABS KOReader Sync, Audiobookshelf, its Hardcover sync, Discord–Beeper,
Grimmory, Calibre-Web, CrossPoint Sync, Decypharr, Easynews Plus Plus, and Plex
are retired. Their workloads and Services were pruned before the remaining
Application entries and retirement manifests were removed. Their dedicated
Longhorn claims are no longer retained for recovery.

The shared SMB media volume `media-pv` and its contents under `/mnt/media`
are outside this retirement. WhatsApp continues to use the shared `beeper`
namespace and its own claim. Jellyfin is active under `apps/jellyfin-app.yaml`.
The archived Jellyfin definition is historical.

The BookOrbit download-cache cleanup CronJob is suspended because it needs
Decypharr's API. Cloudflare routes are managed outside this repository.

Restoring any of the retired apps requires provisioning storage as needed
and recreating its out-of-band secrets. Check replica counts and settings
in the original workload definitions before restoring an Application.
