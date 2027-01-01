---
symptom: "A TPM cell stops on the first installed boot at `Please enter passphrase for disk root (luks-…)`. Stage 5 says only `the VM did not boot the installed system`, and stage 4 says `the key was not read` although `recovery-key-present` is true (`marlin:kde` run 46703632252)"
area: "boot"
legacy_row: 128
---

# A TPM cell stops on the first installed boot at …

**Symptom:** A TPM cell stops on the first installed boot at `Please enter passphrase for disk root (luks-…)`. Stage 5 says only `the VM did not boot the installed system`, and stage 4 says `the key was not read` although `recovery-key-present` is true (`marlin:kde` run 46703632252)

**Measured cause:** On a TPM cell the harness typed nothing at the prompt, so the run could not go on and the installed journal was never read. `finish()` wrote "not read" for every run that stopped before stage 6. On that image the initramfs has the TPM2 token plugin and tss2 (dracut 112, `tpm2-tss` module), so the cause is not #5175

**Fix:** After 120 s at the prompt the harness types the recovery key that stage 4 read. Stage 4 then records `tpm-unlock: fail`, and stage 5 holds the `systemd-cryptsetup` and TPM lines of the installed journal. Read those lines for the cause (tunaOS#5299)
