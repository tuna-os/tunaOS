---
symptom: "grouper: `ERROR: dev ISO requested but no SSH service is installed`"
area: "installer"
legacy_row: 7
---

# grouper: `ERROR: dev ISO requested but no SSH service is installed`

**Symptom:** grouper: `ERROR: dev ISO requested but no SSH service is installed`

**Root cause:** `Justfile`'s `iso` recipe only rebuilt with `ENABLE_SSHD=1` when `repo == "local"`; the workflow calls `... ghcr "" 1`, so the SSH-enabling rebuild never ran for `repo=ghcr`

**Fix:** `dev=1` now always triggers the local SSH-enabled rebuild, regardless of `repo`
