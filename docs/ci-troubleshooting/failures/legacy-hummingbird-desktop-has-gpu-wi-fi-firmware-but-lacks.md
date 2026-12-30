---
symptom: "Hummingbird desktop has GPU/Wi-Fi firmware but lacks laptop audio (#2064)"
area: "desktop"
---

# Hummingbird desktop has GPU/Wi-Fi firmware but lacks laptop audio (#2064)

**Symptom:** Hummingbird desktop has GPU/Wi-Fi firmware but lacks laptop audio (#2064)

**Measured cause:** The maintainer's audit found no audio firmware. Rawhide names the SOF package `alsa-sof-firmware`; it has no `sof-firmware` package or provide. `linux-firmware` supplies neither audio package. The regression still read generated desktop YAML.

**Fix:** Request both audio packages in each desktop's Hummingbird policy and check the expanded primary TOML policy. Verify both names in the rebuilt image's `.packages` artifact; QEMU virtio does not exercise vendor firmware.
