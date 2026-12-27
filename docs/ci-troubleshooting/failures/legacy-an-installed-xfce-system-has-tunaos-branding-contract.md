---
symptom: "An installed XFCE system has `tunaos-branding-contract.service` failed; its serial log reads `TUNAOS_BRANDING_FAIL variant=bonito desktop=xfce failed=boot.efi,desktop.xfce` with `missing /etc/xdg/autostart/tunaos-xfce-wallpaper.desktop: nothing applies the wallpaper at first login` and `Boot0009 'TunaOS' ... is not labelled NAME 'Bonito'` (image-installer run 45681331980, bonito:xfce)"
area: "installer"
---

# An installed XFCE system has `tunaos-branding-contract.service` failed; its serial log …

**Symptom:** An installed XFCE system has `tunaos-branding-contract.service` failed; its serial log reads `TUNAOS_BRANDING_FAIL variant=bonito desktop=xfce failed=boot.efi,desktop.xfce` with `missing /etc/xdg/autostart/tunaos-xfce-wallpaper.desktop: nothing applies the wallpaper at first login` and `Boot0009 'TunaOS' ... is not labelled NAME 'Bonito'` (image-installer run 45681331980, bonito:xfce)

**Measured cause:** Two causes. `desktop.xfce`: `xfce-set-branding.sh` dropped the first-login applier (on Wayland it saw no monitor) and links xfdesktop's compiled `DEFAULT_BACKDROP` instead, but `verify-branding-xfce.sh` still asked for the applier. `boot.efi`: fishermand's bootloader step called `efibootmgr --label TunaOS` for every image

**Fix:** The check now holds the compiled-default link, the greeter and the per-account readback (#5025). fishermand takes the label from NAME of the deployment's os-release (tuna-os/fisherman#541)
