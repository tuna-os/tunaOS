---
symptom: "A smart card cannot log in or unlock at GDM on `marlin:tuna`; the journal shows PAM failing to open `pam_pkcs11.so` ([#6149](https://github.com/tuna-os/tunaOS/issues/6149), tuna-desktop PR #2792, gate `V-LOCK-SMARTCARD-MISSING`)"
area: "desktop"
legacy_row: 272
---

# A smart card cannot log in or unlock at GDM on `marlin:tuna`; the journal shows PAM …

**Symptom:** A smart card cannot log in or unlock at GDM on `marlin:tuna`; the journal shows PAM failing to open `pam_pkcs11.so` ([#6149](https://github.com/tuna-os/tunaOS/issues/6149), tuna-desktop PR #2792, gate `V-LOCK-SMARTCARD-MISSING`)

**Measured cause:** Arch GDM's `/usr/lib/pam.d/gdm-smartcard` runs `pam_pkcs11.so`, which only the AUR has

**Fix:** `tuna-arch` installs `sssd`, and `tuna-gdm-smartcard.sh` writes `/etc/pam.d/gdm-smartcard` with `pam_sss.so require_cert_auth allow_missing_name` as the first auth rule, so a card login needs no typed username; without a configured sssd the service denies. Reading a card also needs `opensc`, `ccid`, `pcsclite` and `pcscd.socket` enabled. The hook stops the build if a PAM module it names is missing. An unlock with a real sssd and an emulated card is unproven
