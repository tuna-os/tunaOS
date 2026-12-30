---
symptom: "Row 'stuck at Installing bootloader via bootupd', narrowed: the install is not stuck. Run 43615332319 shows `efibootmgr --create` at 17:12:25, the target unmounted at 692 s of uptime, and no fisherman, bootc or bootupd process at 900, 1500 and 2400 s, while the frame never leaves `Installing bootloader via bootupd`. The kernel logs `INFO: task kworker/u16:5:153 blocked ... Workqueue: events_unbound commit_work ... dma_fence_default_wait ... drm_atomic_helper_wait_for_fences` from about 739 s"
area: "installer"
legacy_row: 85
---

# Row 'stuck at Installing bootloader via bootupd', narrowed: the install is not stuck. Run …

**Symptom:** Row 'stuck at Installing bootloader via bootupd', narrowed: the install is not stuck. Run 43615332319 shows `efibootmgr --create` at 17:12:25, the target unmounted at 692 s of uptime, and no fisherman, bootc or bootupd process at 900, 1500 and 2400 s, while the frame never leaves `Installing bootloader via bootupd`. The kernel logs `INFO: task kworker/u16:5:153 blocked ... Workqueue: events_unbound commit_work ... dma_fence_default_wait ... drm_atomic_helper_wait_for_fences` from about 739 s

**Root cause:** Measured: the virtio-gpu (virgl on karnataka) atomic commit waits forever on a fence, so the display froze at about the moment the install ended. The harness then waits for a done page that cannot be drawn until its deadline. [INFERENCE] the trigger is unknown (idle blanking, the installer leaving its progress page, or the host's egl-headless/VNC path)

**Fix:** The live report prints the DRM connector status/enabled/dpms, D-state tasks with kernel stacks, the compositor's thread states and the installer process at 900, 1500 and 2400 s. The next GPU run narrows the trigger
