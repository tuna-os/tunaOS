---
symptom: "NVIDIA builds fail with `the initramfs does not carry the modprobe path` even though the path is present ([#4449](https://github.com/tuna-os/tunaos/issues/4449))"
area: "nvidia"
---

# NVIDIA builds fail with `the initramfs does not carry the modprobe path` even though the …

**Symptom:** NVIDIA builds fail with `the initramfs does not carry the modprobe path` even though the path is present ([#4449](https://github.com/tuna-os/tunaos/issues/4449))

**Measured cause:** `verify-nvidia.sh` sends `lsinitrd` straight to `grep -q` under `set -euo pipefail`. `grep -q` stops at the first match while `lsinitrd` still writes. The closed pipe kills `lsinitrd` with SIGPIPE (exit 141), and `pipefail` fails the gate. Local run: the pipe form gives 141 and the read-first form gives 0 for the same input.

**Fix:** The gate now reads the list saved for the boot-driver check, then greps the saved text. On failure it logs the list length and the modprobe lines it holds. A bats test feeds a list with the path first and 200k filler lines next. It fails on the old pipe and passes on the new read.
