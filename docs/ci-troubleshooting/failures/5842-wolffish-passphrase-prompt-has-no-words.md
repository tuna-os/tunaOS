---
symptom: "plymouth-set-theme: no font for /usr/lib/plymouth/label-pango.so; the LUKS prompt text will not render"
area: "boot"
---

# The wolffish disk passphrase prompt has no words

**Symptom:** The Build Wolffish log (run 52932097536, base, GNOME and XFCE) prints:

```text
plymouth-set-theme: no fc-match/fontconfig; the LUKS prompt text may not render
plymouth-set-theme: no font for /usr/lib/plymouth/label-pango.so; the LUKS prompt text will not render
WARNING: plymouth-set-theme.sh failed; the distro boot splash stays
```

The build passes. Image-installer runs 53092339759 (GNOME) and 53092341522 (XFCE)
then pass stages 1 to 6 and fail `switch-rollback`: after `bootc switch` to the
newest image and a restart, the VM does not come back.

**Measured cause:** `Containerfile.wolfi` builds the initramfs in the base stage.
That stage had no fontconfig and no font: the desktops bring them later. So
`plymouth-set-theme.sh` shipped no label plugin, no `fc-match` and no font.
`dracut-config.sh` makes that a warning, because a missing splash must not stop
a build, and no check looked at the initramfs.

**Link to the failed restart (measured):** these runs have Secure Boot off, so the
disk asks for its passphrase, and the harness waits for the word "passphrase".
Run 53117434515 (XFCE, USB) saved the screen of the switched image: 30 to 240
seconds after the restart it shows only the wolf. The harness then typed the
passphrase without a visible question, and the VM started. After the rollback the
installer's own initramfs showed "Please enter passphrase for disk root:". All
7 stages passed.

**Fix:** The base stage installs `fontconfig` and `ttf-dejavu`. After dracut, the
build fails if the initramfs has no label plugin, `fc-match`, `fonts.conf` or font.
`tests/regressions/test_issue_5842_wolffish_passphrase_prompt_has_words.py` runs
that check on a complete list and on lists with one part missing.
