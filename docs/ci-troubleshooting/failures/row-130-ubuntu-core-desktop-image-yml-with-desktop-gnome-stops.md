---
symptom: "`ubuntu-core-desktop-image.yml` with `desktop=gnome` stops in the boot gate. The console repeats `Job snapd.seeded.service/start running (11min ...)` until the gate kills QEMU at about 12 minutes (runs 46896492915, 46902872966). KDE passes on the same day"
area: "boot"
legacy_row: 130
---

# `ubuntu-core-desktop-image.yml` with `desktop=gnome` stops in the boot gate. The console …

**Symptom:** `ubuntu-core-desktop-image.yml` with `desktop=gnome` stops in the boot gate. The console repeats `Job snapd.seeded.service/start running (11min ...)` until the gate kills QEMU at about 12 minutes (runs 46896492915, 46902872966). KDE passes on the same day

**Measured cause:** The workflow checks out `canonical/ubuntu-core-desktop` at the pinned `upstream_ref`, but it downloads the `desktop-26-latest` snaps, and those move. The pin `7a1e8b2b` was older than the upstream fix for a seeding stall (`issues/done/20261201-store-assertions-deny-polkit-wedge-seeding.md`, `tools/unassert-store-snaps.py`)

**Fix:** The default `upstream_ref` is `f1d47eb8`, the commit of the green upstream run 46815244687. Run 46913236529 passes the gate with it. When the gate stalls in `snapd.seeded`, compare the pin with the head of `desktop/26` before you read the snaps
