---
symptom: "guppy:xfce live overlay fails: `Failed to install org.tunaos.InstallerXfce: This version of ostree is not compiled with libarchive support` (live-overlay run 43435829108)"
area: "installer"
---

# guppy:xfce live overlay fails …

**Symptom:** guppy:xfce live overlay fails: `Failed to install org.tunaos.InstallerXfce: This version of ostree is not compiled with libarchive support` (live-overlay run 43435829108)

**Measured cause:** flatpak imports OCI remote layers through ostree's archive importer. The tuna-os remote is `oci+https://tunaos.org/flatpak`. Gentoo's `dev-util/ostree` leaves USE `archive` off. guppy:gnome escaped because its installer does not come from that remote.

**Fix:** `Containerfile.gentoo` emerges ostree with `archive` and `--binpkg-respect-use=y`. An `ldd` check fails the build if libostree lacks libarchive. Guarded by `tests/test_guppy_ostree_reads_oci_flatpak_remotes.py`.
