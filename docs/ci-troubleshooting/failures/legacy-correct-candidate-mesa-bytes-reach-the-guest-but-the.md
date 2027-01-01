---
symptom: "Correct candidate Mesa bytes reach the guest, but the `override` probe still exits 139"
area: "mesa"
---

# Correct candidate Mesa bytes reach the guest, but the `override` probe still exits 139

**Symptom:** Correct candidate Mesa bytes reach the guest, but the `override` probe still exits 139

**Measured cause:** [Run41234225393](https://github.com/tuna-os/tunaOS/actions/runs/41234225393), exact head `02f2746c217c8f15683f709e2a962625f5c2b5fc`: both full-rootfs commit guards passed and the RPM payload, committed image, derived image, guest deployment, running root and mapped libraries agreed. Candidate probe exits were `[0,4,139,4]`; the candidate GDM gate passed login, lock and unlock, while the control greeter crashed. Exact gallium bytes `e6576e5b…` and matching debuginfo BuildID `e38095a8415070636c5ff4f88533318bc0707aa1` resolve `+0x35d6f` to `drisw.c:623`, which reads `loader->base.version`. In both arms, `MESA_LOADER_DRIVER_OVERRIDE=swrast` selects `DRI_SCREEN_SWRAST`, but `device_probe_device` supplies image-loader extensions without a SWRAST loader. The pinned upstream patch changes software-device enumeration, not this independent loader mismatch.

**Fix:** Keep that run's `repair-not-demonstrated` verdict. Candidate-only `Patch1003`, `mesa-3969-device-swrast-loader.patch` (SHA256 `672af827af9650514ae6d069038272e9181c9e762b11f7132c852081f1c172b4`), selects the existing software-pbuffer loader table when `swrast_not_kms` selects a SWRAST screen. Hardware, KMS swrast and kopper keep image loaders. Preserve vendor patch order, upstream `Patch1002`, the unchanged control and all four probe/crash guards. The supplement is a source repair, not demonstrated native success: require actual API evidence from its built library before any costly guest campaign. Software/combined missing-device results are not successful EGL initialization. This is not ISO, hardware or epic qualification.
