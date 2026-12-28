---
symptom: "gurnard-pantheon LUKS leg: `prompt_observed_unbranded`, the passphrase prompt is the bare console agent (iso-builder run 44576182582)"
area: "installer"
---

# gurnard-pantheon LUKS leg: `prompt_observed_unbranded`, the passphrase prompt is the bare …

**Symptom:** gurnard-pantheon LUKS leg: `prompt_observed_unbranded`, the passphrase prompt is the bare console agent (iso-builder run 44576182582)

**Measured cause:** Ubuntu noble's dracut 060 plymouth module needs `plymouth-set-default-theme`, which noble's plymouth does not ship, so the initramfs held no plymouth. Noble's populate script also installs only `label-freetype.so`, which is absent; the package has the multiarch `label-pango.so`.

**Fix:** `plymouth-set-theme.sh` ships a query-only `plymouth-set-default-theme` where it is missing, and adds the multiarch `label-pango.so` and fonts to dracut when the populate script does not install that file. Verified by rebuilding the initramfs in the gurnard:pantheon image: plymouthd, script.so, the theme and virtio-gpu are in. The next run (44602172847) drew the robot splash but no prompt: `install_items` copied label-pango.so without libpango/libcairo, so the label libraries `ldd` lists are added too.
