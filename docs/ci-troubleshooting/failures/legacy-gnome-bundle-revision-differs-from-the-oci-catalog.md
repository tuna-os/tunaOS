---
symptom: "GNOME bundle revision differs from the OCI catalog"
area: "desktop"
---

# GNOME bundle revision differs from the OCI catalog
**Symptom:** The GNOME legacy bundle installs, but its deployed commit does
not match the commit of the GNOME OCI catalog.

**Measured cause:** Release `v2026.10.31-23e47c51` has legacy bundle deployment
`1d6a03929950bd8b51fea16f8fccd247b8ead6ae515768003882f69e06df7168`.
The commit of the OCI export starts with `5c285`, so the two exports are different.
The bundled fisherman SHA256 is
`96a8d855bce2e0decbcfa5fd5b408b3acb213905affd0cf31a7ef4e3d6814561`.
It was built with Go 1.26.1 and has no embedded VCS stamp. Source revision
`230f6ec856bf70f40faf76dc1c9e7327cf1a7a2f` is the declared build source,
not a VCS identity read from the binary. The deployed `published_version.py`
reports `VERSION = 3.0`; there is no helper minimum-version field in
`image-versions.yaml`.

**Fix:** Compare the actual `flatpak info --system --show-commit` value with
`installer_revision` in `/etc/tunaos/live-installer-info`. Check the bundle
SHA256 against the architecture's pin in `image-versions.yaml`, and inspect
the deployed helper bytes and `published_version.py`. Do not replace the
receipt's legacy commit with the OCI commit. The bundle pins affect only
GNOME/Pantheon imports; the minimum fisherman source for production applies to all
five frontends. Measure a pilot on one GNOME cell before a wider rollout.
Workflow activation, a native window render and a remote app install without
launch are not proof of a VM desktop boot or an end-to-end installation.
