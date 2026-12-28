---
symptom: "An arm64 live ISO or image panics under TCG at a random point, and often passes on a second run. Many processes on all CPUs fail within a second: `Unable to handle kernel write to read-only memory at virtual address ffff0000c3d70000`, then NULL pointer faults, `pc : 0x0` with `lr : ftrace_caller`, and `pc : __memset+0x10/0x20` ([run 51821471137](https://github.com/tuna-os/tunaOS/actions/runs/51821471137): `bonito-rawhide` niri before readiness, kde in both attempts and cosmic after readiness; [#2989](https://github.com/tuna-os/tunaOS/issues/2989): `albacore:kde`)"
area: "installer"
legacy_row: 287
---

# An arm64 live ISO or image panics under TCG at a random point, and often passes on a …

**Symptom:** An arm64 live ISO or image panics under TCG at a random point, and often passes on a second run. Many processes on all CPUs fail within a second: `Unable to handle kernel write to read-only memory at virtual address ffff0000c3d70000`, then NULL pointer faults, `pc : 0x0` with `lr : ftrace_caller`, and `pc : __memset+0x10/0x20` ([run 51821471137](https://github.com/tuna-os/tunaOS/actions/runs/51821471137): `bonito-rawhide` niri before readiness, kde in both attempts and cosmic after readiness; [#2989](https://github.com/tuna-os/tunaOS/issues/2989): `albacore:kde`)

**Measured cause:** QEMU, not the image or the kernel. `-cpu max` offers FEAT_MOPS, so the guest kernel clears memory with `SETP`/`SETM`/`SETE`. QEMU before 9.1.2 underflows in `do_setm` ([upstream fix `bab209af3503`](https://gitlab.com/qemu-project/qemu/-/commit/bab209af35037b33f7eb1b8a3737085935bec3a3)), and Ubuntu 24.04 ships 8.2.2 without the fix. The niri registers show it: `clear_highpages` asked for 32 KiB (`x0` ffff0000c36f0000, end `x8` ffff0000c36f8000), but `x2`, the bytes left, was +0x678000 instead of 0. End plus `x2` is ffff0000c3d70000, the address of the first fault. The clear had zeroed 6.5 MiB of other memory. A bare-metal test reproduces it on 8.2.2: an 8 KiB `SETM`, restarted one byte into its first page, with executed code in the page after the block, zeroes RAM to the end. The start state needs an interrupt at one exact point, so the failure is rare and moves.

**Fix:** `scripts/iso-e2e.sh`, `scripts/arm64-boot-probe.sh` and `scripts/hardware-overlay-install-smoke.sh` use `neoverse-n1` for arm64 under TCG, which has no MOPS. `-cpu max,mops=off` is not a property of QEMU 8.2.2. The gate now prints the serial log too: `tail ... 2>/dev/null >&2` had sent it to `/dev/null`. Regression test: `tests/regressions/test_issue_2989_arm64_tcg_guests_get_no_mops.py`.
