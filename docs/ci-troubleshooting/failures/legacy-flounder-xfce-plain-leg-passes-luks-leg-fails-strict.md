---
symptom: "flounder:xfce plain leg passes, LUKS leg fails: `strict luks cold boot asked for the passphrase on the text console, not the branded Plymouth prompt`; the frame is verbose kernel text then `Please enter passphrase for disk root::` (iso-builder run [43566303620](https://github.com/tuna-os/iso-builder/actions/runs/43566303620); the first run 43560366058 sat on frozen kernel text for 10 minutes)"
area: "installer"
---

# flounder:xfce plain leg passes, LUKS leg fails …

**Symptom:** flounder:xfce plain leg passes, LUKS leg fails: `strict luks cold boot asked for the passphrase on the text console, not the branded Plymouth prompt`; the frame is verbose kernel text then `Please enter passphrase for disk root::` (iso-builder run [43566303620](https://github.com/tuna-os/iso-builder/actions/runs/43566303620); the first run 43560366058 sat on frozen kernel text for 10 minutes)

**Measured cause:** The published image's initramfs holds plymouthd, `script.so`, `drm.so`, `virtio-gpu.ko`, the pufferfish theme and `default.plymouth` pointing at it, so the theme is fine. `/usr/lib/bootc/kargs.d` carries only `audit=0`: `plymouth-set-theme.sh` wrote the `splash` karg only when the `update-alternatives` path ran, and on trixie it took the symlink fallback. Without `splash` or `rhgb` plymouthd stays in text mode (same cause as grouper, guppy and marlin).

**Fix:** `plymouth-set-theme.sh` also writes the `splash` karg when `ID` or `ID_LIKE` is debian. Bats test `Debian gets the splash karg even when the alternatives path did not run`. flounder and flounder-sid images and their live overlays need a rebuild, then flounder-xfce a re-run.
