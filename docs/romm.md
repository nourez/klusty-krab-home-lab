# RoMM and the GBA save pilot

RoMM indexes the files Samba serves at `smb://10.0.0.247/ROMs`. Both services
use `/mnt/retrogaming/ROMS` on `klusty-krab-node-1`. RoMM has read-only access.
Copy or remove ROMs over SMB, then rescan the affected platform in RoMM. The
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

## Run the save pilot

1. In RoMM, create a dedicated non-admin account with access to the test GBA
   ROM. While signed in as that user, create an unbound API token with
   `me.read`, `roms.read`, `assets.read`, and `assets.write`. Provision it as
   key `api-token` in the `romm/romm-save-pilot` Secret. Do not give the bridge
   a Syncthing API key.
2. In the server Syncthing UI, create folder ID `romm-gba-pilot` at
   `/romm-save-pilot`. Use Send & Receive and enable Staggered File Versioning.
   Share it only with the test client, using a new directory on that client.
   Leave existing folders and their IDs in place.
3. Point a dedicated RetroArch configuration at the new client folder for
   in-game saves. Keep save states elsewhere and keep native RoMM sync off in
   this configuration. Seed the share with a copy of one disposable GBA
   `.srm` whose basename matches the indexed ROM. Confirm Syncthing receives it
   before starting the bridge.
4. Set the bridge replicas to 1 in `manifests/romm/save-pilot.yaml` and sync via
   Argo. Inspect the bridge with
   `kubectl -n romm port-forward deploy/romm-save-pilot 18080:8080`.
   Verify the pilot account can download the uploaded save from RoMM.
5. Set `PUSH_ONLY` to `"false"` and remove `readOnly: true` from the bridge's
   **pilot** mount, then sync again. Keep snapshot mode off for this file-based
   test. Change the save using a compatible RoMM client signed in to the same
   account, then verify the bytes reach Syncthing and the game loads the save
   in RetroArch. Test competing changes on disposable copies and verify
   recovery with the bridge dashboard and Syncthing's version history.
6. To stop the pilot, return bridge replicas to 0 through Argo and pause the
   pilot share on both peers. Keep the pilot data and sync history for recovery.
   The existing save shares remain available throughout.
