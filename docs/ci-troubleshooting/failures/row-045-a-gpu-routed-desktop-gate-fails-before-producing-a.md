---
symptom: "A GPU-routed desktop Gate fails before producing a serial log, or reports the same blank screen as an image defect when the runner silently lacks virgl"
area: "desktop"
legacy_row: 45
---

# A GPU-routed desktop Gate fails before producing a serial log, or reports the same blank …

**Symptom:** A GPU-routed desktop Gate fails before producing a serial log, or reports the same blank screen as an image defect when the runner silently lacks virgl

**Root cause:** The Gate previously selected `virtio-vga-gl` only opportunistically. It recorded neither KVM/render-node availability nor the QEMU/Mesa/DRM versions, and could fall back to plain virtio on a mis-provisioned GPU runner. Separately, RunsOn fleet failures such as `VcpuLimitExceeded` happen before any repository step can execute; run 33041330231 measured the account's `g4dn` vCPU quota at **0**

**Fix:** `scripts/gpu-drm-preflight.sh` now runs before the candidate image is built or booted. It writes the KVM, render-node/driver, QEMU, Mesa, GL-device and `egl-headless` fingerprint to both the Gate summary and `runner-capability.txt`. GPU-routed cells require `virgl` and exit 78 with `GPU/DRM infrastructure unavailable` rather than booting the image on a fallback; the boot step is pinned to `TBOX_E2E_GPU=virgl` after that proof. A failure in GitHub's **Set up runner** phase still means no script could run: inspect that phase for the AWS quota/capacity error and do not classify it as a desktop failure
