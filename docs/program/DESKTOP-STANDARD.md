# Installer standard for every desktop

Date of this version: 2026-11-29. It comes from the installer program of
November 2026.

This is one checklist. A desktop is done when every line is true and has
evidence. Evidence is a run id and a picture that a person opened. Status lives
in the runs and in [WHAT-WE-CAN-PROVE.md](../WHAT-WE-CAN-PROVE.md). Do not
write status in other prose.

The website shows a short form of this page in
[tuna-os/docs](https://github.com/tuna-os/docs/blob/main/docs/validation.mdx).
Keep the two in step.

## A. Frontend (the installer app)

1. The frontend follows `shared/flow/screens.yaml` in tuna-os/installer. Every
   screen that the spec marks for the daemon path exists. A conditional screen
   shows only when its condition holds. The step count never counts a hidden page.
2. The look is native to the toolkit. These are GNOME HIG and libadwaita, Breeze
   and Kirigami, COSMIC, GTK for XFCE, and the toolkit of niri. No page shows a
   raw id, a locale code or a daemon name. Lists of languages, keyboards and time
   zones use human names and show the selected value. What the list shows as
   selected is what the frontend sends.
3. The disk page shows a friendly name, the size and the bus. A disk below the
   minimum size is in the list, and the user cannot select it. The confirm page
   repeats the name, the path, the size and the erase warning. The Install button
   has the destructive style.
4. Encryption is on by default. It uses TPM2 and a recovery key. It uses a
   passphrase when there is no TPM. The recovery key page keeps Done off until the
   user ticks the box. It offers copy and a QR code.
5. The install page shows a percentage and a friendly step text. The log is
   behind "details". The failure page has one sentence. It says if the disk
   changed. The log is reachable. It has a Try again button.
6. Accessibility. A keyboard-only walk works. The screen reader switch is
   reachable early, or the shortcut of the desktop works in the live session. The
   image ships a screen reader. The settings reach the installed system. Text at
   200 % and a 1024 by 600 screen do not clip.
7. Translations load where the toolkit supports them. New strings have no
   hard-coded English.
8. Tests. CI runs unit tests and a walk against the mock daemon. CI makes the
   walkthrough pictures of every page again. The pictures say that they come from
   the mock.

## B. Medium and live session

1. CI builds the medium for the cells of the desktop. The size stays in the
   budget of #4974. The fixed Flatpak set is in the medium and works offline.
2. In the live session the user logs in on their own. The display stays on during
   an install. There are no stray desktop icons. The locale is set. The installer
   starts and writes the readiness stamp.
3. SELinux is `Enforcing` in the live session (#4973), where the base has SELinux.

## C. End to end (the `image-installer.yml` workflow, a real install)

All seven stages pass from a USB image and from a CD image. A person has read the
pictures.

1. Live boot.
2. Installer pages.
3. Install.
4. Recovery key saved and TPM unlock. The key also unlocks the disk without the TPM.
5. First-boot setup.
6. Desktop, and `bootc status`.
7. `bootc switch`, then rollback.

The walkthrough pictures of the real install come from that run.

## D. Release

The installer image comes from `main`. CI signs it. Tacklebox verifies it. The
cell has a nightly schedule. Set `promoted` for a cell only when A to C hold.

ADR 0018 then asks for 14 green nightlies. After that, the old installer path
can end.

## Ownership

- Each desktop has one owner. The owner has four parts. The first is the frontend in
  `frontends/<desktop>/` of tuna-os/installer. For GNOME it is the gnome-setup
  patch series in `installer-medium/frontends/gnome-setup/` of this repository.
  The others are the live-session files of the desktop in this repository, its
  image package additions, and its notes.
- Shared code has one owner. Others send a request, or a small PR that the owner
  reviews.
- Shared code is the e2e harness, the medium build, the CI workflows and the
  pins. It is also the fishermand daemon, and the flow spec and copy in `shared/`
  of tuna-os/installer.
- A change to shared code gets a reviewer from another desktop.
- Runners are scarce. Dispatch one run for each desktop at a time. Cancel a run
  that a newer one replaces. Batch fixes before you dispatch.

## Siblings (BuildStream and other images that are not bootc)

Brussels, Tromsø and Athens meet the same lines A to D as a matrix desktop. Ubuntu
Core Desktop is the analogue for a disk image. Icefish (Nix) does not meet them
yet: it has no installer medium (tunaOS#5246). The sibling text and the status
table are in
[`installer-medium/docs/retire-path.md`](../../installer-medium/docs/retire-path.md).
This page only points there.

- **Stages 1 to 5.** The same stages, from USB and from CD. The cell is
  `<id>:<desktop>` on `image-installer.yml`. A person reads the pictures. Ubuntu
  Core Desktop has no installer medium. Its analogue is the first boot of the built
  image (#5130).
- **Stage 6.** `bootc status` for a sibling that uses bootc. For the others, the
  update status of the image (`updatectl` or `snap changes`). Record it.
- **Stage 7.** Switch to a second digest, then roll back. Or use the real A/B
  rollback or `snap revert` of the image. With one digest, write
  `todo: needs 2 digests` (#5128). Never skip a stage without saying so.
- **Signed image.** An anonymous pull, then `cosign verify` against the registry
  (#5125). The public pull is anonymous.
- **Security module.** Stage 6 records `Enforcing` for the module that the image
  ships: SELinux or AppArmor. `none` also covers AppArmor with loaded
  complain-only profiles, which observe accesses but do not enforce policy.
  Icefish's GNOME flavor uses AppArmor profiles in enforce mode for fishermand
  and gnome-setup. These profiles stay unproven until the log of an install-boot
  run for GNOME shows that the AppArmor gate passed. Flavors without
  the medium payload ship no AppArmor profiles and record `none`. The `lsm` field records the kernel's
  LSM list to distinguish AppArmor from its absence. An image with neither
  module records `none` and says so (#5126).
- **Boot gate.** The sibling CI boots the image before it publishes `latest`
  (#5087, and #5129 for Athens).
- **Screen reader.** The image ships one, and its setting reaches the installed
  system (#5127).

The status of each sibling cell is in `retire-path.md` and in
[WHAT-WE-CAN-PROVE.md](../WHAT-WE-CAN-PROVE.md). A gate with no run is `unproven`.
