---
symptom: "A `sailfin` (openSUSE Tumbleweed) cell: the live session reaches the installer, which shows `No Usable Disks Detected`. The guest journal has `medium-fishermand: /usr/libexec/medium-sysinstall/systemd-repart is missing and no medium-sysinstall.raw was found` and `fishermand.service: Start request repeated too quickly` (run 46800165385)"
area: "installer"
legacy_row: 129
---

# A `sailfin` (openSUSE Tumbleweed) cell: the live session reaches the installer, which …

**Symptom:** A `sailfin` (openSUSE Tumbleweed) cell: the live session reaches the installer, which shows `No Usable Disks Detected`. The guest journal has `medium-fishermand: /usr/libexec/medium-sysinstall/systemd-repart is missing and no medium-sysinstall.raw was found` and `fishermand.service: Start request repeated too quickly` (run 46800165385)

**Measured cause:** The build places the image correctly, in the state var under `state/os/default/var`. sailfin ships bootc 1.15.2 from openSUSE. With the live entry's `[root] transient = true`, that release mounts `/sysroot` under the transient overlay, so the live system sees an empty `/sysroot`. bootc 1.16 (1692bb85a1) mounts it on the overlay

**Fix:** tunaOS#5305: `medium-fishermand` mounts the root that `root=` names read-only on `/run/medium-sysinstall-root` and takes the image from there. If it recurs, look in the journal for the `mounting ... read-only` line, and check `root=` in `/proc/cmdline`
