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

## Update: run 53313424906 (fisherman 28a00a9)

Same cell, `installer_medium.fisherman_ref` bumped to `28a00a90`.

- **Stage 4 `unlock` passed on both boots** (CD-ROM and USB). The installed
  kernel command line now carries `rd.vconsole.keymap=fr`, the initramfs lists
  `fr.map.gz` under `@@ keymap files`, and `cdrom-unlock-keyboard-fr-prompt-*` /
  `cdrom-unlock-keyboard-fr-typed-*` (and the `usb-` pairs) show the prompt
  taking the passphrase typed on the French layout. The unlock half of #5090 is
  fixed by fisherman.
- **Stage 5 `first-boot-setup` is `unverified` and stage 6 `desktop-status`
  fails** with `no session of the user on a seat: the screen is a greeter or the
  login failed`. `cdrom-5-login.png` shows the LightDM greeter with "Your
  password is incorrect. Please try again."; `lightdm.log` has `Authentication
  complete with return value 7: Authentication failure`, and the journal
  `pam_unix(lightdm:auth): authentication failure ... user=tester`.

### Measured cause of the greeter failure

`e2e.log` says `greeter keyboard: fr`: `greeter_layout` read `X11 Layout: fr` from
the installed `localectl` and typed the password as on a French keyboard.
`localectl` reports what is configured (`/etc/vconsole.conf` `XKBLAYOUT=fr`); it
says nothing about the layout the running LightDM X server started with. The
artifact holds no `setxkbmap -query` of that server and no `x-0.log`, so the
layout the greeter really had is **not measured**. What is measured: the
password typed under `fr` was refused, and the account password was enrolled
while the live X server had US (`live_keys`). The harness trusted the
configuration instead of the server, the same mistake `TYPING_LAYOUT` already
avoids for the live session.

### Fix in the harness

`greeter_layout` (`scripts/installer-e2e/keyboard_lane.py`) now also asks the
LightDM X server (`DISPLAY=:0 XAUTHORITY=/run/lightdm/root/:0 setxkbmap -query`)
and types with the layout it reports. `localectl` stands in only when the caller
positively knows the greeter is not an X server (GDM active, or regreet running);
a LightDM or unknown greeter whose query fails raises `DriverError`, and
`log_in_at_greeter` records it at stage 5 without typing (test:
`test_an_unknown_greeter_layout_is_recorded_at_stage_5_not_raised`). When the two disagree `e2e.log` prints
`greeter X server has <layout>, localectl says <layout>`. Test:
`test_the_greeter_is_typed_with_what_its_x_server_has` failed before the change
(typed `fr` against a US server) and passes after.

If the next run prints that line with `us` while `localectl` says `fr`, the
installed system is configured for French but its greeter X server is not:
that is an image or fisherman fault (no `00-keyboard.conf` for X), not a harness
one.

A layout that is neither `us` nor the chosen keyboard (for example `de`) is not
guessed as US: `greeter_layout` raises `DriverError` ("not typing the password")
rather than type a password that the greeter would read differently. Tests:
`test_the_greeter_in_an_unsupported_layout_types_nothing` and
`test_localectl_in_an_unsupported_layout_types_nothing`.

## Update: run 53323819340 (fisherman 28a00a9, greeter_layout fix)

Run 53323819340 (`image-installer.yml`, `bonito:xfce`, `tpm=false`,
`keyboard=fr`, `publish=false`) passed all seven stages on the CD-ROM and the
USB boot (`cdrom-stages.json`, `usb-stages.json`; `results.json` has boot 0 on
both). Read from the artifact `image-installer-bonito-xfce`:

- Stage 1: `keyboard-chosen` is `fr`. Stage 4: `tpm` is `false`,
  `recovery-key-opens-the-disk` is `true`.
- Installed kernel command line: `rd.luks.name=...=root
  rd.luks.options=...=discard rd.vconsole.keymap=fr`.
- Installed `/etc/vconsole.conf`: `KEYMAP=fr`, `XKBLAYOUT=fr`,
  `XKBMODEL=pc105`. Installed `localectl`: `VC Keymap: fr`, `X11 Layout: fr`.
- Initramfs probe: `fr.map.gz` under `@@ keymap files`.
- Stage 6: `user-session` is `true` (user `tester` on `seat0`), `bootc-status`
  passes, SELinux Enforcing.

Pictures opened: `cdrom-unlock-keyboard-fr-prompt-1965.png`, `-2341.png`,
`-2426.png` and `cdrom-unlock-keyboard-fr-typed-1965.png`, `-2341.png`,
`-2426.png`; the `usb-` pairs `-2723`, `-3097`, `-3184`; also
`{cdrom,usb}-5-login.png`, `{cdrom,usb}-5-first-boot-setup.png` and
`{cdrom,usb}-6-desktop-status.png`. Each prompt picture shows the Plymouth
screen "Please enter passphrase for disk root:" with the empty field. Each typed
picture shows the same prompt with 17 masked characters. The disk then opened
with the passphrase typed at the French key positions, and the `-5-login` and
`-6-desktop-status` pictures show the Xfce desktop of `tester`;
`-5-first-boot-setup` shows the LightDM greeter.

`e2e.log` for both lanes:

```
greeter X server has us, localectl says fr
greeter keyboard: us
```

The harness read the LightDM X server, typed the password as US and logged in,
as the `greeter_layout` fix intends. This is a separate finding: the installed
system is configured for French (`vconsole.conf`, `localectl`) but the LightDM X11
greeter starts with `us`. It does not affect the unlock prompt, which is proven.

## Status

Proven for `bonito:xfce`, `tpm=false`, `keyboard=fr` (run 53323819340, CD-ROM and
USB): the layout chosen in the installer reaches the disk unlock prompt. Other
variants, desktops and layouts other than `fr` are not run. Open: the LightDM X11
greeter layout (`us` against `fr`), recorded above.
