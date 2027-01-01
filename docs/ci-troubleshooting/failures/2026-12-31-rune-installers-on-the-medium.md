---
symptom: "A Rune installer lane fails: `Install` stays off on the account page (KDE), the disk row is pressed again and again, or the `unlock` stage waits for a TPM"
area: "installer"
---

# Rune installers on the medium: four ways a lane failed

**Symptom:** A Rune installer lane fails: `Install` stays off on the account page (KDE), the disk row is pressed again and again, or the `unlock` stage waits for a TPM

| Symptom | Measured cause | Fix |
|---|---|---|
| bonito:kde stops at "Create your account", `Install` is off, warning `no window of the installer has the focus` (run 53042133933) | The passwords are typed on the keyboard and the installer window had no focus. At its default focus level KWin gives the keyboard to each new window. Which window took it was not recorded | `medium-live-setup` writes `kwinrc` and `kwinrulesrc`: only the installer takes the focus. The same page passed in run 53051179675 |
| Pantheon, Niri and COSMIC press the disk row 60 times (runs 53037585594, 53037492916, 53037489339) | A Rune row has no `checked` or `selected` state | `walk_native` goes on when "Next" is ready |
| xfce, cosmic and niri install and log in, then `unlock` and `switch-rollback` fail (runs 53042142694, 53042151590, 53042160487) | With Secure Boot off the installer seals nothing to the TPM (tuna-os/installer#852); the harness waited for a TPM unlock on every desktop without gnome-setup | `asks_passphrase_with_tpm` depends on Secure Boot only |
| albacore:kde and bonito:kde pass every stage but `unlock`, with `recovery-key-present: false` (runs 53051181691 and 53051179675) | Our KDE installer hides the recovery key from the accessibility tree; the other five show it there | tuna-os/installer#877 shows it on KDE too; the pin has it. Reading the clipboard did not work: `wl-paste` from the runner hangs in the Plasma session (run 53061741571) |
