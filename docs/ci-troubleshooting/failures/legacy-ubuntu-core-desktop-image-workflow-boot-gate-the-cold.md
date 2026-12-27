---
symptom: "Ubuntu Core Desktop image workflow, boot gate: the cold boot never reaches `snapd.seeded`; `snap changes` shows `Initialize system state` in `Error` about 3 minutes in, and the VM stops answering SSH (gnome run 45928752151, kde run 45934043254)"
area: "boot"
---

# Ubuntu Core Desktop image workflow, boot gate: the cold boot never reaches …

**Symptom:** Ubuntu Core Desktop image workflow, boot gate: the cold boot never reaches `snapd.seeded`; `snap changes` shows `Initialize system state` in `Error` about 3 minutes in, and the VM stops answering SSH (gnome run 45928752151, kde run 45934043254)

**Measured cause:** The `snapd` journal reads `Start snap "plasma-desktop-session" (x1) services failed: some user services failed to start`. The gate's SSH poll opened and closed the `gate` user's only login session every 10 seconds, so `systemd --user` started and stopped during first-boot seeding. This is the measured correlation, not a proven cause: before the fix GNOME passed 1 of 2 runs and KDE 0 of 1, after it both passed (runs 45935173447, 45935184347)

**Fix:** The gate holds one SSH session open for the whole boot; on an error it records `snap change`, the `snapd` journal and `dmesg` in `cold-diag.log` and stops waiting 2 minutes after the first errored change
