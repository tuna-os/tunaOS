---
symptom: "`live-media-preflight.sh --iso` reports `truncated or corrupt` for the rootfs of an ISO from the browser or Media Writer (tacklebox `purebuild`), or fisherman stops with `bound OCI layout is not on a read-only filesystem` ([#4904](https://github.com/tuna-os/tunaOS/issues/4904))"
area: "installer"
legacy_row: 201
---

# `live-media-preflight.sh --iso` reports `truncated or corrupt` for the rootfs of an ISO …

**Symptom:** `live-media-preflight.sh --iso` reports `truncated or corrupt` for the rootfs of an ISO from the browser or Media Writer (tacklebox `purebuild`), or fisherman stops with `bound OCI layout is not on a read-only filesystem` ([#4904](https://github.com/tuna-os/tunaOS/issues/4904))

**Measured cause:** `purebuild` writes `LiveOS/<id>.rootfs.sfs` as an EROFS image, and the script read every rootfs with `unsquashfs`. Its receipt names `/run/initramfs/live/OCI`, but the script did not put the ISO there. fisherman calls `statfs` on the layout or store and refuses one that is not mounted read-only; the script unpacked the store into a writable directory.

**Fix:** The script finds EROFS by its magic (`e2 e1 f5 e0` at offset 1024) and mounts it. For a root with a receipt it mounts the ISO at `/run/initramfs/live` and the store at `/var/lib/superiso-store`, read-only. Run it as root on a host with loop devices. If it says that it left the work directory in place, unmount what is below that directory before you delete it. Test: the EROFS cases in `tests/bats/test-installer-medium.bats`. tacklebox [run 51270468465](https://github.com/tuna-os/tacklebox/actions/runs/51270468465) verified every blob of one real `purebuild` ISO (`yellowfin:niri`) with `--root` and its own mounts. tacklebox [run 51415195951](https://github.com/tuna-os/tacklebox/actions/runs/51415195951) later verified every blob of one intact `yellowfin:niri` `purebuild` ISO with `--iso`; its corrupted-blob check used `--root`.
