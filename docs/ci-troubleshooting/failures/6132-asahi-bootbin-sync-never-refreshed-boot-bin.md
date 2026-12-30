---
symptom: "sha512sum: .../esp/m1n1: Is a directory"
area: "boot"
---

# asahi-bootbin-sync never refreshed boot.bin

## Symptom

`<ESP>/m1n1/boot.bin` does not change after `bootc upgrade` on an Apple Silicon
Mac. The service is skipped at every boot. Run by hand, the script prints
`sha512sum: .../esp/m1n1: Is a directory`.

## Cause

Three causes in the pair from `tuna-os/bootc-installer-asahi` at `b263b740`:

1. The unit had `ConditionKernelVersion=asahi`. With no operator, systemd matches
   the value as a glob on the whole release string (`condition.c`, v258), so no
   kernel matched.
2. The script ran `update-m1n1 "$ESP/m1n1"`. The argument is the output file.
3. Fedora and EL10 `update-m1n1` take device trees from `/boot/dtb`, which the
   image does not supply. The config overrides the environment.

## Packaged defaults, measured 2026-12-30

No package sets `TARGET`, so the argument is the output file on every family.

| Family | Package | Config file | `TARGET` | `DTBS` |
|---|---|---|---|---|
| Fedora 44 | `update-m1n1` 20250713-7 | `/etc/sysconfig/update-m1n1` | unset | `/boot/dtb` |
| EL10 Hyperscale | `update-m1n1` 20250426.1-1 | `/etc/sysconfig/update-m1n1` | unset | `/boot/dtb/apple/t6*.dtb`, `t81*.dtb` |
| openSUSE `home:mrkcee` | `update-m1n1` 20261205-1.1 | template for `/etc/sysconfig/update-m1n1` | unset | `/boot/dtb/apple/*` |
| Asahi ALARM | `asahi-scripts` 20261212-1 | none shipped | unset | `/lib/modules/*-ARCH/dtbs/*.dtb` |
| Debian trixie | `asahi-scripts` 20250130-3+deb13u2 | none shipped | unset | `/usr/lib/linux-image-*asahi*/apple/*.dtb` |
| Ubuntu | `asahi-scripts` 20250713-1ubuntu1 | none shipped (`/etc/default/update-m1n1` is read if present) | unset | newest `/lib/firmware/*/device-tree`, expanded to `apple/t6*.dtb` and `apple/t81*.dtb` |

## Fix

The pair is in `build_scripts/asahi/`. The script passes
`$ESP/m1n1/boot.bin` and sets `DTBS` to the running image's
`/usr/lib/modules/<kver>/dtb/apple`. `install-bootbin-sync.sh` adds one line to
the packaged config so that `BOOTBIN_SYNC_DTBS` can replace its `DTBS`. The unit
has no kernel condition; the script's Apple device-tree check is the gate.

Test: `tests/regressions/test_issue_6132_bootbin_sync_writes_no_boot_bin.py`.
No real Mac was tested.
