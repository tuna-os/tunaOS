---
symptom: "Boot gate timeout — desktop experience contract never emitted"
area: "boot"
---

# 2. Boot gate timeout — desktop experience contract never emitted
**Affected workflows:** `Build Yellowfin` (gnome gate), `Publish Grouped Dedup
ISOs` (boot gate), any workflow that runs `iso-e2e.sh --disk` or `iso-e2e.sh`
ready mode.

**Symptom (disk mode):**
```
ERROR: desktop experience contract marker was not emitted
==> Screenshot 10-ready stddev=0
==> Screenshot 10-ready looks blank (stddev=0 <= 0.02)
```

**Symptom (ISO ready mode):**
```
ERROR: readiness marker not seen within 900s
[serial output stops growing after ~2 min]
```

**Root cause chain:**
```
Server-oriented bootc bases (AlmaLinux) default to multi-user.target
  → display manager enabled but system never transitions to graphical.target
    → tunaos-desktop-contract.service (WantedBy=graphical.target) never runs
      → TUNAOS_DESKTOP_CONTRACT_OK / TUNAOS_LIVE_READY never emitted
        → boot gate times out
```

**Architecture context:**

The readiness markers live in two places, one for each boot mode:

| Mode | Script | Waits for | Who emits it |
|------|--------|-----------|--------------|
| ISO boot (`ready`) | `iso-e2e.sh` ready mode | `TUNAOS_LIVE_READY` | `tunaos-live-ready.service` (set up by `customize-live.sh`) |
| Disk boot (`--disk`) | `iso-e2e.sh` disk mode | `TUNAOS_DESKTOP_CONTRACT_OK` | `tunaos-desktop-contract.service` (set up by `install-desktop.sh`) |

Both services are WantedBy/After `graphical.target` or `display-manager.service`,
so neither runs if the system stays at multi-user.target.

**Three fixes, all applied:**

1. **Build-time: `systemctl set-default graphical.target`** in
   `install-desktop.sh` — sets the default target in the image layer.
   Commit `0c36e46`.

2. **Bootc install: `--karg systemd.unit=graphical.target`** in the `Justfile`
   `qcow2` recipe. `bootc install to-disk` creates a fresh OSTree deployment.
   That deployment does NOT preserve the default.target symlink from step 1.
   The kernel cmdline override is the only reliable way. Commit `40c66b8`.

3. **Service timeout: `TimeoutStartSec=30`** on `tunaos-desktop-contract.service`
   — a hung `systemctl is-active` call then cannot block the boot indefinitely.
   Commit `ebdb0cd`.

**Also:** we hardened `verify-desktop-experience.sh --runtime` to use
individual gated checks with diagnostic `TUNAOS_DESKTOP_CONTRACT_FAIL` markers,
instead of `set -e`, which killed the script silently. Commit `ebdb0cd`.

**Caveat for NVIDIA images:** The flagship group of the grouped ISO boots
`gnome-nvidia` by default. In QEMU with virtio-gpu (no NVIDIA hardware),
the NVIDIA kernel modules may interfere with DRM initialisation. This produces
a blank framebuffer even if the system reaches graphical.target. Two mitigations:
1. The `graphical.target` fix should at least let the contract service run
   (marker appears on serial even if screen is blank).
2. For CI boot gates, consider a change of the flagship group's default boot
   entry from `gnome-nvidia` to `gnome`. A new `--boot-entry <name>` option
   for `iso-e2e.sh` is an alternative.

**Timing note:** We pushed the fix commits 2026-07-15 ~14:00 UTC. To test the
full fix chain, dispatch Build Yellowfin from the branch.
