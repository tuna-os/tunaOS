---
symptom: "bonito:xfce tpm=false keyboard=fr: first-boot-setup fails, the VM did not boot the installed system; the disk unlock prompt rejects the passphrase typed on the French layout"
area: "installer"
---

# 5090: the French layout does not reach the disk unlock prompt (bonito:xfce, tpm=false)

## Symptom

bonito:xfce tpm=false keyboard=fr: first-boot-setup fails, the VM did not boot the installed system; the disk unlock prompt rejects the passphrase typed on the French layout.

Run 53216840740 (`image-installer.yml`, `bonito:xfce`, `tpm=false`,
`keyboard=fr`). Both the CD-ROM and the USB boot record
`first-boot-setup: fail: the VM did not boot the installed system`. Stage 3
(`install`) passed and stage 4 (`unlock`) is `unverified`, because the run
stopped at stage 5 (`first-boot-setup`) before stage 6 (`desktop-status`) could
test the recovery key.

## Measured cause

Read from the artifact `image-installer-bonito-xfce`, not inferred:

- Live session: `/etc/vconsole.conf` has `KEYMAP=fr` and `localectl` reports
  `VC Keymap: fr`. The e2e lane did choose French.
- The installed kernel command line (`serial-cdrom-installed.log`) carries
  `rd.luks.name=...=root rd.luks.options=...=discard` and **no**
  `rd.vconsole.keymap`. The only keymap source left is `vconsole.conf` inside
  the initramfs.
- The initramfs probe of the live record (`locale-at-start`) lists nothing
  under `@@ vconsole.conf` and `@@ keymap files`.
- The unlock prompt (`cdrom-unlock-keyboard-fr-typed-*.png`) took the
  passphrase typed at the French key positions. `systemd-cryptsetup` then logged
  `Failed to activate with specified passphrase. (Passphrase incorrect?)` three
  times and `Too many attempts to activate; giving up`. The VM fell to the
  emergency shell (`cdrom-5-emergency-shell.png`), which is the recorded
  failure of stage 5.

So the layout chosen in the installer does not reach the initramfs prompt: the
prompt reads the US map. The harness is not at fault; `layout_keys` typed what
the French layout needs.

## Not proven

The installed `/etc/vconsole.conf` and the installed initramfs content were not
captured (the run died before a shell on the installed root). It is therefore
not measured whether the installer wrote `vconsole.conf` and the initramfs was
built without it, or whether the file was never written.

## Fix and status

Unfixed here. The installed-system configuration is written by the installer
(`tuna-os/fisherman`, the install step that runs on the target) and the
initramfs is regenerated on the medium. The change needed there: write the
chosen `KEYMAP` into the target `/etc/vconsole.conf` and make the initramfs
carry it (`rd.vconsole.keymap=<keymap>` on the kernel command line, or
regenerate the initramfs with `vconsole.conf` after writing it). Repository
`tuna-os/tunaos` already fails stage 6 on this (`evidence_checks.py`), which is
the test that will turn green.

Next run to take: the same cell after the fisherman change, with stage 6
reached, and the picture pair `unlock-keyboard-fr-prompt-*` and
`unlock-keyboard-fr-typed-*`. Status stays unproven.
