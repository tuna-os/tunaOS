---
symptom: "LUKS E2E of a niri cell fails with exit 6 (pixel gate)"
area: "installer"
---

# LUKS E2E of a niri cell fails with exit 6 (pixel gate)

**Symptom.** `luks-e2e.yml` for `bonito:niri` ends with exit 6 (run
51946887644). `iso-e2e.sh` returns 6 for `pixel gate FAILED`, and also when the
install VM survives SIGKILL. Read the log to tell them apart.

**Cause (not confirmed from that run's artifact).** The job gave QEMU no render
node, so the guest had plain virtio-vga. niri does not draw there (runs
45637943733 and 45651256265).

**Fix.** Dispatch with `virgl=true`. The job uses the hosted `vgem` path of
[IMAGE-INSTALLER.md](../../IMAGE-INSTALLER.md#the-hosted-gpu-path). The pixel
gate stays fatal and needs a drawn VNC capture. Without that rule, virgl makes
the gate report `skipped_virgl` and pass.

`tuna-iso-gpu` is not an option here: its job-started hook admits only
`build-icefish.yml`.
