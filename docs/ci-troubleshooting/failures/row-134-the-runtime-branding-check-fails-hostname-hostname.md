---
symptom: "The runtime branding check fails `hostname`: `hostname 'archlinux' names upstream (archlinux); DEFAULT_HOSTNAME=marlin /etc/hostname=unset`. Every marlin flavor is affected, in the Gate and on installed systems (iso-builder strict run 47568465089, [#5509](https://github.com/tuna-os/tunaOS/issues/5509))"
area: "installer"
legacy_row: 134
---

# The runtime branding check fails `hostname` …

**Symptom:** The runtime branding check fails `hostname`: `hostname 'archlinux' names upstream (archlinux); DEFAULT_HOSTNAME=marlin /etc/hostname=unset`. Every marlin flavor is affected, in the Gate and on installed systems (iso-builder strict run 47568465089, [#5509](https://github.com/tuna-os/tunaOS/issues/5509))

**Measured cause:** Arch's kernel is built with `CONFIG_DEFAULT_HOSTNAME="archlinux"`. PID 1 applies os-release `DEFAULT_HOSTNAME` only when the kernel has no hostname yet, so it keeps "archlinux". The initramfs is correct: its initrd-release has `DEFAULT_HOSTNAME="marlin"`

**Fix:** `90-image-info.sh` installs `tunaos-default-hostname.service`, enabled by a static `sysinit.target.wants` link. It applies `DEFAULT_HOSTNAME` early in the real root when no `/etc/hostname`, `systemd.hostname=` or `system.hostname` credential set one. Test: `tests/regressions/test_issue_5509_kernel_default_hostname_yields_to_default_hostname.py`
