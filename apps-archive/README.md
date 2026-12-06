# Archived applications

This directory preserves the Argo CD Applications for retired workloads.
Their original manifests and Helm values are retained for recovery.

BookOrbit replaced ABS KOReader Sync, Audiobookshelf, its Hardcover sync,
and Grimmory. Discord–Beeper was retired separately. Live Argo inventory
confirmed that these five Applications managed only retained storage or
namespaces and had no cascading deletion finalizers before their entries
were removed from `apps/`. The shared `beeper` namespace still serves WhatsApp.

## Retirement rollout

Calibre-Web, CrossPoint Sync, Decypharr, Easynews Plus Plus, and Plex have
temporary Applications in `apps/` pointing to `manifests/retired/`. Argo CD
prunes their workload resources while retaining their existing claims and
managed namespaces. Plex's existing namespace was created by Argo CD's
`CreateNamespace` sync option. Both Plex claims are retained.

After syncing, confirm the five Applications are synced to the retirement
revision, their Deployments and Services are gone, and their existing claims
are still bound to the same volumes. Then verify the live Applications have
no cascading deletion finalizers and remove the five temporary entries from
`apps/` in a follow-up change. Keep the retained manifests and archived
Application definitions for recovery.

The BookOrbit download-cache cleanup CronJob is suspended because it needs
Decypharr's API. BookOrbit's configured Decypharr downloader will be
unavailable once Argo prunes its Service. Cloudflare routes are managed
outside this repository.

## Restore

Copy the archived Application back to `apps/` and verify that its retained
storage and out-of-band secrets exist. For workloads archived at zero
replicas, restore one replica in the original manifests or Helm values.
Grimmory requires both its application and MariaDB deployments.
