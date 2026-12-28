---
symptom: "Image installer, live session with `enforcing=1`: systemd-resolved, systemd-logind and agetty fail with `error while loading shared libraries: ... Permission denied`, sshd has no host keys, no AVC line in the serial log (run 45709421932)"
area: "installer"
---

# Image installer, live session with `enforcing=1`: systemd-resolved, systemd-logind and …

**Symptom:** Image installer, live session with `enforcing=1`: systemd-resolved, systemd-logind and agetty fail with `error while loading shared libraries: ... Permission denied`, sshd has no host keys, no AVC line in the serial log (run 45709421932)

**Measured cause:** The medium-only sysext had no SELinux labels. systemd-sysext merges it over `/usr`, so `/usr/lib64` shows the label of the top layer: `ls -dZ /usr/lib64` gave `unlabeled_t` (run 45722968317)

**Fix:** `sysext/selinux-pseudo.sh` gives each path of the sysext its label (`lib_t`, `bin_t`, `usr_t`) through mksquashfs pseudo definitions; the pack step fails on an image without xattrs
