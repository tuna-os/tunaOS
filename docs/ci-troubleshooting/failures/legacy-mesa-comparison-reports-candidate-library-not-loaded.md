---
symptom: "Mesa comparison reports `candidate-library-not-loaded` and `first_divergence: committed_image`, or fails before guest boot with `Missing ostree.final-diffid`"
area: "mesa"
---

# Mesa comparison reports `candidate-library-not-loaded` and …

**Symptom:** Mesa comparison reports `candidate-library-not-loaded` and `first_divergence: committed_image`, or fails before guest boot with `Missing ostree.final-diffid`

**Measured cause:** [Run41155436774](https://github.com/tuna-os/tunaOS/actions/runs/41155436774), head `1d9a58e0`: both committed images retained Alma vault libEGL rather than their RPM payloads; all three files have size 317672 and mtime 1771891200. The run did not retain its storage driver, so metadata-only diff loss was not established for that runner. The subsequent run 411960 failed in both arms **before guest boot** with `Missing ostree.final-diffid`: `--squash` had removed the base layer. A private native-overlay proof retained changed bytes with identical size, mode, uid/gid and whole-second mtime while retaining the base diff-ID prefix.

**Fix:** Every runtime Podman command uses `--storage-opt overlay.mountopt=nodev,metacopy=off,redirect_dir=off`, without changing `/etc`. Before fetching inputs or loading images, require actual Store metadata to report driver `overlay` and `Native Overlay Diff=true`; refuse false, missing or other-driver metadata. Capture that store provenance. Use a normal layered commit with the original 1200-second deadline and require the exact base RootFS diff-ID prefix for image identity and cleanup. Preserve exact baseline/run/head ownership, command/entrypoint, complete filesystem byte/portable-metadata equality and selected RPM namespace/time metadata checks before the guest gate. This native-diff proof is not bootc import or UI qualification.
