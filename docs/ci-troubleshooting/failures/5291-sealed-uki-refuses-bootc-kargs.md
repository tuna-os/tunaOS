---
symptom: "Cannot use externally specified kernel arguments with a prebuilt boot image"
area: "installer"
---

# bootc refuses --karg for a sealed UKI

**Symptom:** `Cannot use externally specified kernel arguments with a prebuilt boot image` (image-installer run 46966328356, `icefish:gnome`).

**Measured cause:** the command line of a sealed UKI is part of the image. `build-to-disk.sh` passed `--karg rhgb --karg quiet` to every cell.

**Fix:** `build-to-disk.sh` passes no kernel arguments to a `live_payload = "image"` cell. The live arguments go in the addon of the live entry. Test: `tests/bats/test-installer-medium.bats`, "a cell with its own live payload installs its sealed UKI with no kernel arguments".
