---
symptom: "`90-image-info.sh` stops with `TUNAOS_EFI_LABEL_FAIL` after `bootupd would name the boot entry '<base>'` or `BOOT<ARCH>.CSV: shim*.efi is labelled '<base>'`, or `efi-boot-label: iconv is missing` ([#4864](https://github.com/tuna-os/tunaOS/issues/4864))"
area: "boot"
---

# `90-image-info.sh` stops with `TUNAOS_EFI_LABEL_FAIL` after …

**Symptom:** `90-image-info.sh` stops with `TUNAOS_EFI_LABEL_FAIL` after `bootupd would name the boot entry '<base>'` or `BOOT<ARCH>.CSV: shim*.efi is labelled '<base>'`, or `efi-boot-label: iconv is missing` ([#4864](https://github.com/tuna-os/tunaOS/issues/4864))

**Measured cause:** bootupd names the UEFI entry from `/etc/system-release` up to "release", and shim's fallback from the payload CSV. Installed yellowfin booted `"AlmaLinux Kitten"`, bonito `"Fedora"`. `efi-boot-label.sh` relabels both from os-release `NAME`; the check fails if a later step restored a base file, if a new CSV appeared that it did not relabel, or if `NAME` itself is an upstream name.

**Fix:** Make sure `efi-boot-label.sh` runs after the last step that installs a release or shim package. On an RPM base, install `glibc-common` for `iconv`. Do not rename `\EFI\<vendor>` or touch the signed `.efi` files.
