---
symptom: "`bonito-rawhide:gnome` browser ISO builds and passes the live-source receipt, then the guest drops into the dracut emergency shell with `Could not boot` (iso-builder run [43570696690](https://github.com/tuna-os/iso-builder/actions/runs/43570696690)); the serial log shows `92-parse-nvmf-boot-connections.sh: /sbin/initqueue: No such file or directory` five times, then `74-nvmf.sh: [ -f /tmp/nvmf.done ]` never clearing after erofs mounted"
area: "installer"
---

# `bonito-rawhide:gnome` browser ISO builds and passes the live-source receipt, then the …

**Symptom:** `bonito-rawhide:gnome` browser ISO builds and passes the live-source receipt, then the guest drops into the dracut emergency shell with `Could not boot` (iso-builder run [43570696690](https://github.com/tuna-os/iso-builder/actions/runs/43570696690)); the serial log shows `92-parse-nvmf-boot-connections.sh: /sbin/initqueue: No such file or directory` five times, then `74-nvmf.sh: [ -f /tmp/nvmf.done ]` never clearing after erofs mounted

**Measured cause:** The tacklebox initrd overlay is unpacked before the stock initramfs and created `sbin/` as a real directory to hold `tbox-live-root`. Fedora rawhide's dracut 111 mirrors the host's merged-usr symlink `sbin -> usr/sbin`. The kernel cannot replace a non-empty directory with a symlink, so `/sbin` kept only our script and `/sbin/initqueue` vanished. Older dracut made real directories, so the overlay merged harmlessly.

**Fix:** [tacklebox#480](https://github.com/tuna-os/tacklebox/pull/480) installs the script at `usr/bin/tbox-live-root`. The cmdline hook and the generator unit resolve it by name. `TestOverlayNeverShadowsMergedUsrSymlinks` fails if the overlay creates `sbin`, `bin`, `lib` or `usr/sbin` again.
