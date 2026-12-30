---
symptom: "Network pull stall (bug #20) is a symptom: the ISO already embeds an offline payload store (`LiveOS/store.squashfs.img`, built by tacklebox's `BuildOfflineStore()`) but the live system never mounts it, so fisherman's only option was the network path"
area: "installer"
legacy_row: 21
---

# Network pull stall (bug #20) is a symptom: the ISO already embeds an offline payload …

**Symptom:** Network pull stall (bug #20) is a symptom: the ISO already embeds an offline payload store (`LiveOS/store.squashfs.img`, built by tacklebox's `BuildOfflineStore()`) but the live system never mounts it, so fisherman's only option was the network path

**Root cause:** tacklebox correctly builds an overlay-driver containers-storage of the payload image and places it at `LiveOS/store.squashfs.img` on the ISO (confirmed by reading tacklebox's `offline_store.go` and `build.go`). However: (1) the live system had no systemd mount unit to loop-mount it, (2) `/etc/containers/storage.conf` had no `additionalimagestores` entry pointing at the mount point, so podman/buildah/bootc could never find images inside the additional store even if it were mounted. Pattern: projectbluefin/dakota-iso's approach (their `configure-live.sh` mounts/registers the store), adapted for tacklebox's separate-store format (dakota-iso has since moved to embedding the store directly in the main squashfs as VFS at `/var/lib/containers/storage`, but the mount-based approach is correct for tacklebox's current output).

**Fix:** **Part 1 — `customize-live.sh`**: Added `var-lib-superiso\x2dstore.mount` systemd unit (loop-mounts `LiveOS/store.squashfs.img` → `/var/lib/superiso-store`), enabled via `local-fs.target.wants`. Added `/etc/containers/storage.conf.d/99-tunaos-offline-store.conf` with `additionalimagestores = ["/var/lib/superiso-store"]`. The existing `fuse-overlayfs` mount_program config (bug #10) is still required — the live rootfs is overlayfs and the additional store is overlay-driver. **Part 2 — `scripts/iso-e2e.sh`**: Probes the guest for `podman image exists localhost/<v>:<f>` (dev ISOs) and `ghcr.io/tuna-os/<v>:<f>` (production ISOs); if found, sets recipe `image` to `containers-storage:<ref>` — no network pull needed. Falls back to the bug #20 retry loop only when the offline store is absent (older ISOs). `targetImgref` always names the GHCR production ref so the installed system tracks the right image for updates.
