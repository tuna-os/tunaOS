---
symptom: "A TPM-enrolled install asks for the disk passphrase at every boot, or stops in the dracut emergency shell with `/dev/mapper` empty (`gurnard:pantheon` run 46105553747, `marlin:tuna` run 46211392105, `hummingbird:tuna` run 46235546660)"
area: "boot"
legacy_row: 99
---

# A TPM-enrolled install asks for the disk passphrase at every boot, or stops in the dracut …

**Symptom:** A TPM-enrolled install asks for the disk passphrase at every boot, or stops in the dracut emergency shell with `/dev/mapper` empty (`gurnard:pantheon` run 46105553747, `marlin:tuna` run 46211392105, `hummingbird:tuna` run 46235546660)

**Measured cause:** The initramfs held `systemd-cryptsetup` but no libtss2 and no `libcryptsetup-token-systemd-tpm2.so`. Dracut's `tpm2-tss` module returns 255 unless something requires it. Arch and openSUSE passed `--omit tpm2-tss`, because the build installed no `tpm2-tools`. The published `hummingbird:tuna` initramfs has only the fido2 and pkcs11 plugins

**Fix:** Ubuntu: `25-tunaos-tpm2.conf` adds the module, and `verify-initramfs-tpm2.sh` checks the plugin (tunaOS#5142; #5143 fixes a SIGPIPE in the check). Arch and openSUSE install `tpm2-tools`, request the module and run the same check (#5180). `tests/regressions/test_issue_5141_ubuntu_initramfs_unlocks_luks_with_the_tpm.py` and `test_issue_5175_opensuse_initramfs_unlocks_luks_with_the_tpm.py` pin it. The dnf path (hummingbird) is tunaOS#5187, merged. Stages 4 and 5 on `hummingbird:tuna` are proven on the rebuilt image (`sha256:0c52658b0ffaa69f62f7e0ebbf195d140d8e0dc4eb5f584e01f6f71330ec142c`, digest match) via run 52116840296 (2026-12-27; stages 1–6 pass on USB and CD, `tpm-unlock: pass`, `recovery-key-source: atspi`, `recovery-key-opens-the-disk: true`, no passphrase prompt on installed boot; stage 7 `switch-rollback` fails on both lanes). Earlier un-rebuilt run 46235546660 failed stage 5 with `recovery-key-source` `null`. Other un-rebuilt images still need a rebuild
