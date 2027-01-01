---
symptom: "`build-icefish.yml`: a boot stops after `Starting Switch Root...`. The published-boot test times out after 900 s, or the install-boot reboot ends with `Shell disconnected` after about 58 minutes. The same image passes on a rerun (runs 47502339083, 47408358671, [#5488](https://github.com/tuna-os/tunaOS/issues/5488))"
area: "boot"
legacy_row: 133
---

# `build-icefish.yml`: a boot stops after `Starting Switch Root...`. The published-boot …

**Symptom:** `build-icefish.yml`: a boot stops after `Starting Switch Root...`. The published-boot test times out after 900 s, or the install-boot reboot ends with `Shell disconnected` after about 58 minutes. The same image passes on a rerun (runs 47502339083, 47408358671, [#5488](https://github.com/tuna-os/tunaOS/issues/5488))

**Measured cause:** plymouthd holds `/dev/console` with TIOCCONS (`--attach-to-session`). It reads key input with a poll, then a blocking `read()`. After switch-root, PID 1 queries the console size, and the VT writes the answer to the same tty. PID 1 reads or flushes the answer first, so the `read()` of plymouthd waits for a key. plymouthd then does not read the console, and PID 1 blocks in `redirected_tty_write`. sysrq-t of a stall shows both tasks (boot-loop run 47514549526). A key press on the VT resumed all 4 stalls

**Fix:** `icefish/patches/plymouth-nonblocking-input-read.patch` makes that `read()` non-blocking. To measure a boot stall, dispatch `build-icefish.yml` with `boot_loop=true`. Each arm boots the base image 200 times; set `boot_loop_arms` to `["debug"]` for sysrq task dumps
