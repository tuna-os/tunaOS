# Snapper and Ubuntu Core Desktop

Snapper is the TunaOS image of the Ubuntu Core Desktop snaps. Its design and its
status are in [Snapper: the snaps as a bootc image](#snapper-the-snaps-as-a-bootc-image).

The other sections are background. They are about the Ubuntu Core Desktop disk
image of Canonical, which TunaOS built and published for a short time.

## The disk image is retired (2026-12-22)

The owner decided to keep three Ubuntu images: Snapper, Grouper (26.04 LTS) and
Stingray (the current interim release). So `ubuntu-core-desktop` is retired
([#6006](https://github.com/tuna-os/tunaOS/issues/6006)). Snapper has the same
snaps, and `bootc` updates it.

If you use `ghcr.io/tuna-os/ubuntu-core-desktop:gnome` or `:kde`:

- The image gets no more updates. Its session, base, gadget and `snapd` snaps
  are local builds, so the Snap Store does not update them.
- The tags stay in the registry, and the signature stays valid. The last image is
  from 2026-12-02.
- Move to Snapper. This is a new installation, not a switch in place:
  `bootc switch` does not work on this image. Copy your files to another disk
  first.
- Snapper is experimental. Canonical continues to release its own disk image at
  [canonical/ubuntu-core-desktop](https://github.com/canonical/ubuntu-core-desktop).

### What a person tested

This is a manual test of the two published images on 2026-12-22, in QEMU with
UEFI and no TPM. It has no CI run id.

| Step | GNOME | KDE |
| :--- | :--- | :--- |
| Signature, checksum, write to disk, boot | Pass | Pass |
| First-boot wizard to a new account | Pass | Pass |
| Log in, reboot, log in again | Pass | Pass |
| `snap refresh` | Pass: the kernel went from 7.0.0-44 to 7.0.0-56 and booted | Not run |
| `snap revert` | Pass: `snap revert pc-kernel`, reboot, back on 7.0.0-44 | Not run |
| Install and open a store app | Fail (#6005) | Fail (#6005) |

### Known limits of the retired image

These limits stay in the published image. This table does not say if Snapper has
them.

| Limit | Detail |
| :--- | :--- |
| Apps from the store do not open ([#6005](https://github.com/tuna-os/tunaOS/issues/6005)) | The display slots (`wayland`, `x11`, `desktop`) belong to the session snap and not to the system. The base declaration of the `snapd` fork denies the automatic connection to such a slot, and AppArmor blocks the app. Upstream knows this (issues `20260915` and `20261108`, open at `0b8fd16` on 2026-12-22). |
| Workaround on GNOME | `snap connect <app>:<slot> ubuntu-desktop-session:<slot>`, for `wayland`, `desktop` and `x11`. Calculator and Firefox then opened. |
| No workaround on KDE | With `wayland` and `desktop` connected, KCalc still failed. `/run/user/1000/wayland-0` pointed at a socket that did not exist, and the session used `wayland-1`. This was seen after the second boot. The first login was not checked. |
| No browser | Neither image has a browser preinstalled. |
| Keyboard layout | The wizard preselects none. GNOME disables Next until the user chooses one. KDE lets the user continue without one. |
| KDE | There is no app store. The leave screen (Ctrl+Alt+Del) offers only Log Out and Cancel. Restart and Shut Down are on the login screen. |

### What the CI build showed

The workflows `ubuntu-core-desktop-image.yml` and `ubuntu-core-desktop-publish.yml`
built, booted, published and signed the image. They are in the git history. These
facts can help Snapper, because it uses the same snaps:

- The snaps are the moving `desktop-26-latest` release assets. With an old commit
  of `canonical/ubuntu-core-desktop`, the seed of these snaps can stop (row 130 of
  the [failure catalog](ci-troubleshooting/failures/row-130-ubuntu-core-desktop-image-yml-with-desktop-gnome-stops.md)).
- The seed failed in 2 of 3 runs while the gate opened and closed the only login
  session every 10 seconds. With one SSH session held open, both desktops passed
  (runs 45935173447 and 45935184347). This is a correlation, not a proof.
- A gate that waits for the session process does not see if apps open. The gate
  passed on both desktops while #6005 was present.

## Why the disk image is not an OCI base

| | TunaOS (`Containerfile.ubuntu`) | Ubuntu Core Desktop |
| :--- | :--- | :--- |
| Unit of build | OCI image, `FROM ubuntu:<release>` | Signed model assertion plus snaps |
| Packages | `apt` | Snaps: base, gadget, kernel, `snapd`, session |
| Image tool | `podman build`, then `bootc` | `ubuntu-image` writes `pc.img` |
| Updates | `bootc upgrade` from a registry | `snapd` refreshes from the Snap Store |
| Boot chain | systemd-boot and composefs | Ubuntu Core initramfs and its own run mode |

- Ubuntu Core has no OCI base image, so a `FROM` line has nothing to name.
- Our variants install deb packages. On Core every payload is a snap.
- Both systems own `/usr`, the boot chain and the update path. A hybrid would
  make them fight over each.
- The model has `grade: dangerous`, and a local test key signs it. A `signed`
  model needs every snap in the Snap Store and a brand account.

## Practices checked against TunaOS

The first version of this section did not check each practice against this
repository. This version does. Checked on 2026-11-27; the disk cache and PNG
rows on 2026-12-22.

| Practice | TunaOS today | Verdict |
| :--- | :--- | :--- |
| Boot a throwaway image before publish | Every bootc cell boots in the Gate job of `reusable-build-image.yml` (`scripts/corral-boot-gate.sh`) before it is promoted. The BuildStream siblings do not: Brussels and Tromsø publish `latest` without a boot. | Gap for the siblings. The first Brussels boot test found four faults (session, network, SSH key, CD root). |
| Gate the installer medium every night | `image-installer.yml` runs the promoted cells Monday to Saturday and all grid cells (`matrix.py --grid`) on Sunday, test only. | Partial. The schedule runs, but most cells are not green yet. |
| Two boots for a slow first boot | The corral gate and the e2e harness wait with long timeouts. | No change. |
| Check the real mode, not the command line | The harness reads the root device of the installed system (`INSTALLED_PROBE`). | Done. |
| Disposable images: `cache=unsafe`, four vCPUs | The harness sets `-smp 4` and has an opt-in `--disk-cache` flag. | Cache measured: `unsafe` was not faster in one pair of runs, so the default stays ([numbers](IMAGE-INSTALLER.md#stage-timing-and---disk-cache-tunaos5089)). Four vCPUs: done. |
| PNG screendumps | The harness asks QEMU for PNG and falls back to PPM. QEMU 10.2.1 shears PPM when the width is not divisible by 4. | Done. |
| One manifest with each release | `docs/matrix-provenance.json` and the SBOM attestation. | Done. |
| Land fixes in git | `AGENTS.md` has the rule. | Done. |

Ideas from their issue list, not yet in TunaOS:

- **A block map for USB writes.** Their install wrote 21.5 GB, and only 4.8 GB
  held data (issue `20261111`). Our medium is a hybrid disk image
  that a person writes to a USB drive. A `.bmap` file, made in CI, lets a tool
  skip the empty blocks.
- **A network install.** Their image carries snaps that the first update
  replaces (issue `20261116`). Our medium carries a full image for an offline
  install, and `bootc upgrade` then fetches a newer one. A smaller medium that
  pulls the image at install time is a choice to make.
- **The keyboard layout at the unlock prompt.** An unusual layout can lock a
  person out of an encrypted disk (issue `20260930`). A TunaOS install
  without a TPM asks for the passphrase at every boot. Check that the layout
  from the installer reaches the initramfs prompt.
  Status: proven for `bonito:xfce` with `tpm=false` and `keyboard=fr`. The
  installer e2e record lists `rd.vconsole.*` from the kernel command line and the
  keymap files inside the initramfs, and stage 6 of a no-TPM install fails when a
  non-US layout of the live session is not in the installed `vconsole.conf` and
  initramfs (tunaOS#5090).
  A test-only French lane runs that check: the `keyboard: fr` input of
  `image-installer.yml` (`run_e2e.py --keyboard fr`), which never publishes. It
  handles the installers on Rune that make the account. It takes a picture of
  the unlock prompt before the typing and another before Return. The prompt
  masks the characters, so the proof of the layout is that the French key
  positions open the disk.
  History: run 53216840740 failed. The installed kernel command line had no
  `rd.vconsole.keymap` and the prompt rejected the passphrase, so
  `first-boot-setup` failed on CD-ROM and USB. Run 53313424906, on the fisherman
  fix, passed the unlock but failed at the greeter login (the harness typed the
  password under the layout `localectl` reported). Run 53323819340
  (`bonito:xfce`, `tpm=false`, `keyboard=fr`) passed all seven stages on CD-ROM
  and USB: `rd.vconsole.keymap=fr` on the installed command line, `fr.map.gz` in
  the initramfs, and the `unlock-keyboard-fr-prompt-*` / `unlock-keyboard-fr-typed-*`
  pictures show the French key positions opening the disk.
  Open: `e2e.log` prints `greeter X server has us, localectl says fr`, so the
  LightDM X11 greeter starts with a US layout on an image configured for French.
  See
  [the failure record](ci-troubleshooting/failures/5090-bonito-xfce-keyboard-fr-unlock.md).

Already done here: one script with per-desktop functions
(`manifests/desktops/*.yaml`), and the display manager of each desktop
(`display_manager` in every manifest).

## Pantheon on Ubuntu Core Desktop

Status: closed as a plan for the disk image, which is retired. Snapper has a
Pantheon image now (see [In-house session snaps](#in-house-session-snaps-5428)). The
results of the build probe stay as background. Read on 2026-11-27.
Source: [canonical/ubuntu-core-desktop](https://github.com/canonical/ubuntu-core-desktop)
at commit `df928ff`, and its component repositories on branch `desktop/26`.
The owner asked: "Could we put Pantheon on Ubuntu Core Desktop?"

### Verdict

- Yes, it is possible. No law of the platform forbids it. Both existing
  sessions are ordinary snaps, and the build tools take a list of them.
- It is not cheap. A Pantheon session is a new set of snaps, a new model and
  a new block of image glue. It is about the size of the KDE work, with less
  prior art.
- Nobody has built it. The upstream tools know two desktops: `gnome` and `kde`.
- Nothing here boots. The probe below proves that the shell compiles and that
  `snapcraft` can pack a `core26` snap. It does not prove a session.
- Upstream would need to accept a third desktop, or TunaOS carries a patch on
  top of a pinned checkout. The second path needs no one's permission.

### How the GNOME and KDE sessions are packaged

All facts come from the repositories at the commit above.

| Item | GNOME | KDE |
| :--- | :--- | :--- |
| Model | `ubuntu-core-desktop-26-amd64-dangerous.json` | `ubuntu-core-desktop-kde-26-amd64-dangerous.json` |
| Session snap | `ubuntu-desktop-session`, base `core26`, 1997 lines of `snapcraft.yaml`, 72 apps | `plasma-desktop-session`, base `core26-desktop`, 934 lines, 19 apps |
| Runtime snaps | `gnome-desktop-runtime` (content snap with mutter, GNOME Shell, `gsd`, GDM) | `kf6-core26` (Qt 6, KDE Frameworks) and `plasma-core26-desktop` (Plasma) |
| Helper snaps | `accountsservice`, `provd`, `fprintd`, `bolt`, `geoclue`, `ubuntu-desktop-a11y`, `pipewire` | none of those; the model lists `udisks2`, `avahi`, `bluez` |
| Display manager | GDM, part of the `core26-desktop` base (variant `desktop`) | SDDM, shipped inside the session snap and wired into the image by `kde_sddm_integration` in `build.sh` |
| Session entry | a `wayland-sessions` file that starts `core-desktop-session-wrapper.sh` | the same wrapper, other arguments: `plasma-desktop-session KDE` |
| Plug wiring | `gnome_gadget_connections` in `build.sh`, written into `gadget.yaml` | `kde_gadget_connections`, a shorter list |
| First boot | `ubuntu-desktop-init`, started by GDM initial setup | `plasma-setup`, started by a unit that `build.sh` installs |
| Fork of `snapd` | interfaces such as `systemd-user-control`, `desktop-launch`, `login-session-*`, `gdm-session-control` | at least five more commits for KDE (`kde-kauth`, `pam-unix-chkpwd`, KWin session environment, XDG directories) |
| Source repositories | `canonical/*` | `chris-bainbridge/*` forks of KDE Neon Core |
| Build | each repository builds its snap in CI and updates a rolling `desktop-26-latest` release; the image workflow downloads them | the same |

How the tools choose a desktop:

- `build-snaps.sh` reads a table with one row per component: name, repository,
  release tag, asset, local name, `gnome`, `kde` or `both`, branch.
- `build.sh` has a `case` on `--desktop` for the model and the wrapper
  arguments. It calls one function for the gadget. For KDE it calls a second
  function for the display manager.
- The image is one `ubuntu-image` run on a signed `grade: dangerous` model.
  Local snaps replace the store snaps that the model names.

Cost evidence from the git history of `canonical/ubuntu-core-desktop`:

| Date | Event |
| :--- | :--- |
| 2026-10-06 | The KDE model and the SDDM integration land. |
| 2026-10-13 | CI builds and publishes a KDE image. |
| 2026-10-16 to 2026-11-07 | The first-boot wizard, PAM services, `kauth` and XKB fixes land. |
| 2026-11-27 | KDE still has open AppArmor issues and no `arm64` image. |

The KDE snaps were not new work. They started as `core24` packages from the Neon project of KDE. Pantheon has no such base. This is an estimate, not a measure:
expect more than the first week.

### What Pantheon needs

Facts about Pantheon come from the `elementary/*` repositories and from the
Athens recipe (`tuna-os/athens`), which already builds Pantheon on a GNOME OS
runtime.

| Piece | What it does | Where it comes from on core26 |
| :--- | :--- | :--- |
| `gala` | Compositor and window manager, built on libmutter | Source. Release 8.6.2 builds against Ubuntu 26.04 (probe). The elementary PPA has a `resolute` package of `gala`, but not of the rest. |
| `wingpanel` and indicators | Top panel | Source. Release 8.0.4 does not configure against mutter 50. `main` does not compile with the `gtk4` Vala bindings of 26.04 (probe). |
| `io.elementary.dock` | Dock | Source. Release 8.3.3 builds (probe). |
| `io.elementary.settings` (Switchboard) and plugs | System settings | Source. Release 8.0.3 builds (probe). The plugs are about 20 more repositories. |
| `io.elementary.settings-daemon` | Pantheon's own settings daemon | Source. Release 8.5.0 builds (probe). |
| `io.elementary.greeter` | Login screen for LightDM | Source. `main` needs the LightDM Vala binding, which 26.04 does not ship (probe). Athens builds LightDM from source. |
| `granite` 6, 7 | Toolkit. Version 6 is GTK 3 and `gala` and the greeter still need it. | Version 7 is in the Ubuntu archive (7.8.0). Version 6 is source only (6.2.0 builds, probe). |
| `pantheon-wayland` | Wayland helper library for the shell | Source. Release 1.1.0 builds (probe). The PPA has a `resolute` package. |
| Session files | `gala@wayland.service`, `gala.target`, `io.elementary.desktop.wm.shell`, session settings | In the `gala` and `session-settings` repositories. They are `systemd` user units that start the GNOME Settings Daemon units too. |
| Portals, polkit agent, notifications | Shell integration | `io.elementary.portals`, `pantheon-agent-polkit`, `io.elementary.notifications`. All build (probe). |

Library versions in the Ubuntu 26.04 (`resolute`) archive, from the Launchpad API:

| Package | Version |
| :--- | :--- |
| `mutter` | 50.1 |
| `gtk4` | 4.22.4 |
| `libadwaita-1` | 1.9.1 |
| `vala` | 0.56.18 |
| `granite-7` | 7.8.0 |
| `gnome-settings-daemon` | 50.0 |
| `lightdm` | 1.32.0 |

`gala` main accepts mutter 50 and 51.

The stable PPA of elementary has only seven sources for `resolute` today:
`gala`, `io.elementary.settings`, `granite7`, `elementary-icon-theme`,
`livechart2`, `pantheon-wayland-1` and `vala-language-server`. It publishes 84
for `noble`. This changes the note in `tunaos.toml`, which says that the PPA
has nothing for `resolute`.

### Design choices

| Question | Options | Lean |
| :--- | :--- | :--- |
| Display manager | GDM from the base, or LightDM with `io.elementary.greeter` | Start with GDM. The base ships it and the session needs one `wayland-sessions` entry. LightDM costs a block like `kde_sddm_integration`, about 500 lines of rootfs glue, and the Vala binding gap. |
| Runtime | Reuse `gnome-desktop-runtime` for mutter, GTK 4 and `gsd`, or ship a Pantheon runtime | Reuse first. `gala` links libmutter 18, and the content snap already carries it. Add a small Pantheon content snap for granite, stylesheet and icons. |
| Session start | Wrapper script as KDE does | Same. Note that GDM starts a literal `gnome-session`. Pantheon's session also uses it. The thin base re-homes this to `gnome-content-launch`. A Pantheon session must use the same hook. |
| First boot | `ubuntu-desktop-init` (shared) or Pantheon initial setup | Shared snap first. It is the same for GNOME and KDE images. |
| Release pins | Release tags or `main` | `main`, pinned by commit. Two release tags do not build on mutter 50. Athens already pins `main`. |
| Upstream or patch | Ask Canonical for a third desktop, or carry a patch | Carry a patch. A patch on a pinned commit needs no other party. Never post to Canonical from this repository. |

### Work breakdown

Sizes are estimates, not measures.

| Step | Work | Done when | Size |
| :--- | :--- | :--- | :--- |
| 0 | This probe | The shell compiles on 26.04 and `snapcraft` packs it | Done |
| 1 | Pantheon content snap | Granite 6 and 7, stylesheet, icons, wallpapers and fonts in one snap with a content slot | Days |
| 2 | Session snap | `gala`, `wingpanel`, dock, notifications, portals, polkit agent and `dconf` as apps, with slots, plugs and a launcher | One to two weeks |
| 3 | Image glue | A `pantheon` branch in `build.sh` and `build-snaps.sh`, a model file, `pantheon_gadget_connections`, the session entry | Days |
| 4 | Fork of `snapd` | Complain-mode run, then the missing AppArmor rules. KDE needed at least five commits. | One to three weeks |
| 5 | Settings | Switchboard and the plugs that work without root-only services | Days to weeks |
| 6 | TunaOS gate | `desktop: pantheon` in `ubuntu-core-desktop-image.yml`, gate on a `gala` process, screenshots | Days |
| 7 | Login screen | LightDM and the greeter, if GDM is not enough | One to two weeks |

### Risks

- **Releases lag libmutter.** `wingpanel` 8.0.4 and `greeter` 8.1.2 fail.
  The mutter of 26.04 is too new for them.
- **Main needs newer tools.** `wingpanel` main needs a newer `gtk4` Vala
  binding than 26.04 has. `greeter` main needs the LightDM Vala binding.
  Athens builds both toolchains from source. A snap must do the same.
- **No stable base.** The archive has no Pantheon. The PPA has seven sources
  for `resolute`. Each part is a source build that we own.
- **GNOME underneath.** Pantheon uses `gnome-session`, `gsd` units,
  `gnome-keyring` and a GNOME portal stack. Each one runs confined here, and
  the GNOME session needed 72 apps to do it.
- **Confinement debugging is slow.** Upstream still has open AppArmor
  backlogs for both desktops (issues `20261109` and `20260918`).
- **One desktop per image.** Upstream notes that two sessions on one image
  are not supported (issue `20260922`).
- **Grade and updates.** The same limits as GNOME and KDE apply. The image is
  `dangerous` and gets no store refresh.
- **Names.** "Pantheon" and "elementary" are the names of other projects.
  A TunaOS product name for this image is an owner decision.

### The minimal experiment

The workflow `.github/workflows/ucd-pantheon-probe.yml` runs by hand. It has
`contents: read` and publishes nothing. It has two jobs.

1. `libs` compiles each Pantheon component in an `ubuntu:26.04` container. It
   tries the newest release tag, then `main`.
2. `snap` packs `experiments/ucd-pantheon/snap/snapcraft.yaml` with
   `snapcraft` on the `ubuntu-26.04` runner. The snap has base `core26` and
   builds granite 6, `pantheon-wayland`, `gala` and the settings daemon.

Result of run [46065468620](https://github.com/tuna-os/tunaOS/actions/runs/46065468620)
on 2026-11-27 (both jobs green; the workflow ran from a pull request trigger
that the merged version no longer has):

| Component | Release tag | Tag builds | `main` builds |
| :--- | :--- | :--- | :--- |
| granite | 6.2.0 | yes | not tried |
| pantheon-wayland | 1.1.0 | yes | not tried |
| gala | 8.6.2 | yes | not tried |
| wingpanel | 8.0.4 | no: no supported mutter library | no: `gtk4` Vala binding lacks `gtk_interface_color_scheme` |
| greeter | 8.1.2 | no: no supported mutter library | no: Vala binding `liblightdm-gobject-1` missing |
| settings (Switchboard) | 8.0.3 | yes | not tried |
| settings-daemon | 8.5.0 | yes | not tried |
| notifications | 8.1.2 | yes | not tried |
| portals | 8.2.0 | yes | not tried |
| pantheon-agent-polkit | 8.1.0 | yes | not tried |
| dock | 8.3.3 | yes | not tried |
| stylesheet | 8.2.2 | yes | not tried |
| default-settings | 8.1.1 | yes | not tried |
| session-settings | 8.1.0 | no: needs the files of `gnome-settings-daemon` | yes |

The probe builds granite 6, `pantheon-wayland` and `gala` first and installs
them. The probe container does not hold `gnome-settings-daemon`, so the
`session-settings` result at the release tag is a gap of the probe.

The `snap` job packed `pantheon-desktop-session_experiment_amd64.snap`
(4.3 MiB, base `core26`, `devmode`). It holds `gala`, `gala-daemon`,
`gala-daemon-gtk3`, `libgala` and `io.elementary.settings-daemon`. The
first run failed on the missing `meson-deps` part. Later runs failed on
`desktop-file-utils`, on the Vala search path for the staged `granite`, and
on a stage package that `snapcraft` could not find. Each fix is in the
workflow history. So the lessons for a real snap are these: stage parts need
`XDG_DATA_DIRS` set for `valac`, and runtime libraries need a separate step.

What the probe does not show:

- It does not start a session. No picture exists, because nothing boots.
- It does not use confinement. The snap uses `devmode`.
- It does not test the greeter, `wingpanel` or Switchboard in a snap.

The next experiment is a session snap that starts `gala` on a GDM seat. A
patched `build.sh` puts it into an image. A gate waits for a `gala` process,
as the GNOME and KDE gates do. That needs steps 1 to 3 and part of step 4.

## Snapper: the snaps as a bootc image

Snapper is the name of the modified image (epic #5317, spike #5315). It makes
a bootc composefs image from the snaps of Ubuntu Core Desktop. The sibling
record is `snapper` in `tunaos.toml`. The workflow is `build-snapper.yml`, and
the stages are in `snapper/ci.sh`.

Status: the GNOME and KDE sessions start on the installed disk. Proven in the
spike run 46966325294, with pictures and `snap list` in its evidence
artifacts. `snapper:gnome` is a cell of the installer medium, declared and
not promoted. In `image-installer` run 52116840296 it passes stages 1 to 7 on
USB and CD. There the installer makes the account, and no first-boot wizard
runs.

Store apps ([#6005](https://github.com/tuna-os/tunaOS/issues/6005)): the lifecycle
stage of `snapper/ci.sh` installs `gnome-calculator` from the Snap Store and
runs it for 45 seconds in the session of the gate account. Each evidence
artifact of `build-snapper.yml` has the result: the `store app:` line in
`facts.txt`, and `store-install-exit`, `store-app-exit` and the sockets in
`store-app.log`.

- Proven, run 52037877528: the app stayed open for 45 seconds (`store-app-exit=124`)
  on GNOME, KDE, Xfce, COSMIC, Niri and Pantheon.
- Proven, run 52483307735 (with the `run-session.sh` fix): the app stayed open
  for 45 seconds (`store-app-exit=124`, `store-install-exit=0`, `wayland-0 after 0s`)
  on Tuna, GNOME, Xfce, COSMIC, Niri and Pantheon. KDE did not run the VM gate
  in run 52483307735 because its `build_upstream` job failed to build
  `plasma-desktop-session` (`apt update` failed on all 3 tries). Earlier on
  Tuna in run 52037877528 (and run 52447906977 after a 120 s socket wait):
  `store-app-exit=1`, `Failed to open display`, `WAYLAND_DISPLAY=unset`. On boot
  1, `tuna-compositor` created `$XDG_CACHE_HOME/tuna` under Ubuntu's default
  `umask 0002` with mode `0775` (group-writable). On boot 2+ (`boot N` and
  `rollback`), `tuna-compositor`'s startup directory check
  (`user_upgrade::prepare`) rejected `0775` (`st_mode & 0o022 != 0`) and exited
  before binding any socket, so GDM fell back to `gdm-greeter` (cause and fix:
  [failure 6005](ci-troubleshooting/failures/6005-snapper-tuna-umask-user-upgrade.md));
  `snapper/snaps/tuna-desktop-session/scripts/run-session.sh` fixes this by
  setting `umask 022` and stripping `go-w` from existing `$XDG_*_HOME` and
  `tuna` / `tuna-shell` directories.
- Proven, run 53307352976: on all seven desktops (GNOME, KDE, Xfce, COSMIC,
  Niri, Tuna and Pantheon) the `store app:` line of `facts.txt` says
  `gnome-calculator stayed open for 45 seconds`, with `store-install-exit=0`
  and `store-app-exit=124` in `store-app.log`. KDE is now proven: run
  52483307735 never ran its VM gate.

The stage is a gate for the app. An app that was installed and did not stay
open stops the VM and fails the build. A store that cannot install it after
three tries, or a result that does not come back over SSH, is a warning and
`facts.txt` says `did not run`. The image is not a cell of the installer medium.

### The workflow

- The `snapper` record in `tunaos.toml` sets the desktops and the image. The
  `resolve` job reads the record with `scripts/sibling-flavors.py`. Each
  desktop of the record is one tag. To add a desktop, add it to the record and
  give it its snap inputs in `desktop_specs` of `snapper/ci.sh`.
- Each run builds a gate image with a test account that logs in
  automatically. `bootc install` writes it to a disk, and QEMU boots the disk.
  The run fails if the session of the account does not start.
- After the gate, the lifecycle test boots the same disk again. It runs
  `bootc switch` to a next image from a local registry, reboots and checks
  the image. Then it runs `bootc rollback`, reboots and checks again.
- The live test boots the same disk with `tunaos.live`, as the installer
  medium does. The root then has a RAM overlay, and the live account logs in.
  A second boot without `tunaos.live` must show no change on the disk. The
  medium parts come from `installer-medium/live` and go into the initramfs
  of Snapper.
- A pull request stops after these tests and does not push.
- On `main`, the `publish` job also builds the release image. The release
  image has no account: the first boot starts the setup wizard. The job pushes
  `<image>:<desktop>` (the `image` of the record) and a dated tag, signs the digest with
  `cosign` (keyless) and verifies the signature.
- The snapd changes are the patch files in `snapper/snapd/`.

### How it is built

1. Upstream `build.sh` patches the `core26-desktop` base and the gadget. A
   stub replaces `ubuntu-image`, because Snapper needs the patched snaps and
   not a Core disk.
2. The patched base is the root file system. The `pc-kernel` snap gives
   `vmlinuz` (the `.linux` section of `kernel.efi`) and the modules. `dracut`
   with the bootc module makes the initramfs for that kernel.
3. snapd seeds the desktop snaps in classic mode, with the `generic-classic`
   model. A unit makes the gadget connections after the seed.
4. `bootc install to-disk --composefs-backend --bootloader systemd` writes the
   disk. QEMU boots it, and a timer writes the state to the serial console.

### What a Core base needs on a bootc root

| Problem (run) | Change |
| :--- | :--- |
| The base `fstab` binds paths from `/writable`. Emergency mode (46889440657). | Empty `fstab`. Copy the factory files into `/etc` and `/var` at build time. |
| The snapd snap binaries load `ld.so` from `/snap/snapd/current` (46904372294). | Set the interpreter of the classic copies to the base loader. |
| The seed stops: `experimental.user-daemons` is off (46913043234). | Apply the gadget `defaults: system:` before the seed. |
| A store snap declaration blocks `polkit` and `dbus` plugs on the `generic` brand (46928918989). | Seed local rebuilds of the snaps, without assertions. |
| `snap-confine` does not accept a symbolic link for `/home` or `/root` (46921277769, 46928918989). | Real directories, with the `/var` copies bind-mounted on them. |
| `snap-confine` thinks a root with `/meta/snap.yaml` is Core (46936233034). | Remove `/meta` and `/writable` from the root. |
| The base makes NetworkManager the netplan renderer (since 2026-12-11), and the image has no `network-manager` snap: no address, no DNS, no SSH (50970512346). | Remove `00-default-nm-renderer.yaml` when the seed has no `network-manager` snap. networkd then does DHCP. |
| The snapd fork has the session slots (`systemd-user-control`, `gdm-session-control`, `polkit-agent` and others) only on Core (46956505249). | Build the daemon from the same fork commit, with these slots on classic too. |
| The base names NetworkManager as the netplan renderer. The wizard and the network menu also need it (#6008). | Seed the `network-manager` snap from the store. A system that was installed without it keeps networkd (`snapper-network-renderer.service`). |
| On classic, snapd lets a plug talk only to the NetworkManager of the host. | `0002-network-manager-snap-on-classic.patch`: the peer is the snap that has the slot. |
| On classic, snapd offers its own slots for `wayland` and `x11`. The session snap offers them too, so a store app has two candidates and snapd connects none (#6005). | `0003-session-snap-display-slots.patch` removes the slots of snapd: no display server runs on the host. It also skips the GNOME session snap on an image with a session of its own, where that snap serves the greeter only. |
| The base links `/run/user/<uid>/wayland-0` to a socket of that name in the directory of the session snap. KWin, cosmic-comp and Niri make `wayland-1`, and Tuna makes `tuna-nested-<pid>`, so no store app opens (#6005, 51158370060). | `snapper-link-wayland` waits for the socket of the session and links it. The Tuna session starts its compositor with `--socket wayland-0`. |
| labwc (Xfce) sends its keymap in `/dev/shm/wlroots-*`. AppArmor does not let a store app read it, and the app loses its display (#6005, 51158370060). | `0004-wlroots-shared-memory.patch`: read-only access to these files for an app that is connected to the slot of a session snap. |
| `payload.sh` brings back a D-Bus policy that the base removed. The keyboard page of the wizard never finishes (#6008). | Remove `org.freedesktop.locale1.read-only.conf`. |
| Since 2026-12-17 the base links `/etc/subuid` and `/etc/subgid` to `/var/lib/extrausers`. The stock `useradd` does not follow links there, so it makes no account (#6008). | `snapper/build-shadow.sh` builds `useradd`, `usermod`, `userdel` and `newusers` with the patch that the base has for `newuidmap`, and with one that writes next to the link target: `/etc` and `/var` are two mounts on a booted system, and a rename does not cross them (51116713942). The build then makes an account in a throwaway container with the same split. |
| The first start seeds the snaps for some minutes, and the screen shows nothing (#6008). | `snapper-first-start.service` shows the progress on the screen until the display manager starts. |

### Gaps

- The snapd change is local to Snapper. Canonical owns the fork. The upstream
  request is a draft that the owner keeps.
- The Ubuntu marks. `snapper/branding.py` makes the marks of Snapper from the
  config at build time. It reads `[project]`, `[defaults.branding]` and the
  `branding` row of the `snapper` sibling record. It finds the wallpaper and
  the logo with `branding_assets()` in `scripts/lib/tunaos_config.py`. GNOME
  gets the wallpaper, the accent colour and the logo of the login screen. The
  logo also replaces the Ubuntu logo on the dock button. KDE gets the accent
  colour. Each in-house session snap (`xfce`, `cosmic`, `niri`, `tuna`,
  `pantheon`) also receives its generated wallpaper, accent colour and logo when
  `seed_overlay` packs it through `unasserted`. A fork changes these items in
  `tunaos.toml` only. Other marks need a rebuild of a snap. They are the rest
  of the Yaru icons, the wizard text ("Welcome to Ubuntu") and the session name
  `ubuntu`.
- Core manages the kernel and boot assets through the model. On Snapper,
  `bootc upgrade` replaces them.
- The first boot of a GNOME release image written with `bootc install` (#6008),
  from run 52939629567 (pull request build, 4 vCPU, 6 GB). A report-only check
  (`snapper/ci.sh firstboot`, keys in `snapper/firstboot-steps.txt`) runs in
  merge-queue entries that match the path list in `build-snapper.yml`. The picture
  names are files in `evidence/firstboot/`.
  - Proven: the first start shows a progress screen (`001-0020s-boot` to
    `021-0421s-boot`). Its last line, "Starting the desktop", does not change
    from 60 s on (`003-0060s-boot`), and `022-0441s-boot` is blank. The first
    wizard page is up at 462 s (`023-0462s-boot`).
  - Proven: the wizard pages advance to the end with no error dialog in the
    pictures before and after each step (`025-0522s-locale-before` to
    `040-0752s-telemetry-after`). The key step names `pro` and `timezone` are
    both on the timezone page.
  - Proven: the wizard makes the account. `account.txt` has the `snaptest`
    line of the passwd file.
  - Proven: that account gets a desktop session when the wizard ends
    (`040-0752s-telemetry-after`, `041-0753s-desktop`). `last-report.txt` shows
    its `gnome-shell` and its session on `seat0`.
  - Proven: quick settings in that desktop has a "Wired" network tile
    (`042-0758s-top-bar`), and nmcli reported `enp0s2:ethernet:connected`
    (`last-report.txt`).
  - Seen: the keyboard page has no layout selected, and Next is disabled until
    one is (`029-0563s-keyboard-before`). The cause is not known.
  - Not run: a login with the password at the login screen. The session opened
    without one, so the check sent no login keys (`frames.log`).
  - Unproven: power off. After the power-off request the guest still wrote
    reports to `serial.log` (uptime 862 s). The cause is not known.
- Not run: the installer medium of desktops other than GNOME.

### In-house session snaps (#5428)

Upstream builds session snaps for GNOME and KDE only. No session snap exists
for Xfce, COSMIC, Niri, Tuna or Pantheon. TunaOS CI builds these snaps itself.
It never uploads a snap to the Snap Store.

The design:

| Item | Choice |
| :--- | :--- |
| Recipes | `snapper/snaps/<name>/snap/snapcraft.yaml`, one directory per snap, with the launcher scripts beside it. |
| Model | The two upstream session snaps: `canonical/ubuntu-desktop-session-snap` (branch `desktop/26`) and the KDE neon `plasma-desktop-session`. |
| Record | The header of each recipe names its sources (URL and commit or package version) and each change from them, with the reason. |
| Build | The `snaps` stage of `snapper/ci.sh` runs `snapcraft pack --destructive-mode` on the `ubuntu-26.04` runner. |
| Into the image | `seed_overlay` adds the snap to the classic seed as a local snap. |
| Package sources | Each recipe names the Ubuntu 26.04 archive as a package repository. In `--destructive-mode`, `snapcraft` does not read the deb822 sources of the runner (run 48212053295). The repository of the project comes from `tunaos.toml`: `snapper/ci.sh` writes its URL and key into the recipe. |
| Upstream recipes | `snapper/snaps/<name>/upstream.env` names the repository, the commit and the build command of an upstream session snap. The `snaps` stage builds it in LXD with `snapcraft` from the edge channel, as its upstream CI does. `fetch` then uses that snap and does not download the release asset. |
| Selection | The `desktop_specs` table of `snapper/ci.sh`: `LOCAL_SNAPS`, `SESSION` and `SESSION_PROCESS` for each desktop. The list of desktops is the `snapper` record in `tunaos.toml`. |
| Session start | `bootcify.sh` points the session shim of the base (`/usr/bin/gnome-session`) at the wrapper of the base, `core-desktop-session-wrapper.sh <snap> <type>`. The GDM session file keeps the name `ubuntu.desktop`, because GDM falls back to that name for an account without a session (run 48222990351). The session does not register with GDM, so `gdm-wayland-session` registers it. The image adds two rules to the `gdm` AppArmor profile of the base for that call (run 48302589823). |
| Gate | The boot and live gates wait for `SESSION_PROCESS`, the process of this desktop only. A fall back to another desktop fails the gate. |
| Picture | The boot gate compares the picture of the session with the wallpaper from the config (`snapper/session_gate.py`). For Xfce, COSMIC, Niri and Pantheon it fails when the wallpaper or the panel is not on the screen. For the others it only reports the numbers. The job log has a brightness map of the picture. |
| Display of Niri | niri skips software renderers. So the boot gate gives its guest a virgl GPU, which runs on the software renderer of the hosted runner. The lifecycle and live tests check the process only. |

Why `--destructive-mode` on the runner:

- The `core26` base is Ubuntu 26.04, and the hosted runner is Ubuntu 26.04.
  So the runner is the build environment. LXD and Multipass are not necessary.
- The Pantheon probe packed a `core26` snap in this way (run 46065468620).

Why the seed takes local snaps without assertions:

- Snapper already seeds every snap without assertions. The `unasserted`
  step of `snapper/ci.sh` repacks the downloaded snaps, because the store
  declarations block their plugs on the `generic` brand (run 46928918989).
- The model is `generic-classic`. `snap prepare-image --classic` accepts local
  snaps for it, and snapd installs them in the `--dangerous` way.
- A local snap gets no store refresh. The image is the unit of update:
  `bootc upgrade` replaces it, and `cosign` signs it. So the trust boundary
  is the signed image, not a store assertion.
- The downstream snapd patch (`snapper/snapd/`) is not necessary for this.
  It gives the session slots on classic. It does not change how snaps are
  installed.

What needs a Snap Store account: nothing in this design. A store account is
necessary only to publish the snaps for other systems, and that is not a goal.

Status of each desktop:

| Desktop | Snap | Payload | Status |
| :--- | :--- | :--- | :--- |
| Xfce | `xfce-desktop-session` | Xfce 4.20 and `labwc` from the Ubuntu 26.04 archive | The `devmode` snap passed the boot gate, the lifecycle test and the live boot (run 48433508870); the picture shows the panel, the desktop icons and the dock, with no wallpaper. The snap is now `strict`, which is unproven: no gate has passed with it (#5608). |
| Niri | `niri-desktop-session` | niri 26.04, built with `cargo` from the upstream tag (Ubuntu 26.04 does not ship it), and `waybar`, `fuzzel` and `foot` from the archive | The boot gate, the lifecycle test and the live boot pass (run 48433508870). They check the compositor process. niri skips software EGL renderers, so a runner without a GPU shows no display, as in the Icefish job without a GPU. Display: unproven. |
| COSMIC | `cosmic-desktop-session` | COSMIC 1.12, the packages that System76 builds for Ubuntu 26.04 from the pop-os `debian/` packaging (`apt.pop-os.org/release`, suite `resolute`) | Proven: the boot gate, the lifecycle test and the live boot pass (runs 48401106450 and 48433508870). The picture shows the panel and the dock. |
| Tuna | `tuna-desktop-session` | `tuna-desktop` 1.0.0~beta.3, which the package factory builds for Ubuntu 26.04 (the `ubuntu` apt repository of the `tuna` desktop in `tunaos.toml`) | Proven: the boot gate, the lifecycle test and the live boot pass (runs 48401106450 and 48433508870). The picture shows the shell overview. |
| Pantheon | `pantheon-desktop-session` | `gala`, `wingpanel` and the dock, which the package factory builds for Ubuntu 26.04 (the same repository), and mutter 50 from the archive | The boot gate, the lifecycle test and the live boot pass (runs 48401106450 and 48433508870), and the `wingpanel` process runs. The picture shows only the dock button, with no top panel and no wallpaper. Display: unproven. |
| GNOME, KDE | `ubuntu-desktop-session`, `plasma-desktop-session` | The upstream recipes, unchanged, at the commits in `snapper/snaps/<name>/upstream.env` | Built by TunaOS CI in LXD, as upstream CI builds them (#5626). Proven: the GNOME and KDE gates pass with these builds (run 48556081520). |

Limits of the first in-house snaps:

- The Xfce snap is `strict`, which is unproven until `gate (xfce)` passes. The
  other in-house session snaps are `devmode` (#5608). The `strict` Xfce session
  of run 53019784619 did not start: seccomp refused `lsm_get_self_attr` to the
  private `dbus-daemon`, so the session had no bus.
  `snapper/snapd/0008-session-snap-dbus-label.patch` grants that call. See
  [the record](ci-troubleshooting/failures/5608-xfce-strict-session-gate.md#strict-run-53019784619-did-not-start).
- An earlier `strict` Xfce session did not start. Run 52425515838, with
  `login-session-observe` connected, logged `Backend 'logind' failed to open
  seat: Permission denied`, with no denial line of the session snap. In run
  52670972520 the session did not come up either, and the report does not show
  why: its report had only the first 60 lines of the session output (it has
  200 now). The cause is not known. `run-session.sh` tries to read the session file and to call logind
  before it starts labwc, and logs `cannot ...` when one is refused.
- Groundwork for `strict`: `snapper/ci.sh` connects `login-session-control`
  and `hardware-observe` for each in-house session, and `login-session-observe`
  for Xfce (libseat reads `/run/systemd/sessions/*`; run 52356491836 logged
  `Could not check if session was active: Permission denied` without it).
- The devmode gate of run 52779447825 recorded what a strict Xfce session
  would be denied. For it, the recipe has the `accountsservice`,
  `mount-observe` and `shutdown` plugs and a `dbus` slot for each of the 12
  bus names the session binds, and
  `snapper/snapd/0005-session-snap-xfce-record.patch` adds rules for
  `/dev/shm/wlroots-*`, the AppArmor query of `dbus-daemon` and the logind
  `Ping`. Some recorded lines are still denied, and the file list of that run
  is cut (384 lines, 150 shown). See
  [the list](ci-troubleshooting/failures/5608-xfce-strict-session-gate.md#grouped-record-of-run-52779447825).
- Run 52883354798 recorded the session after those grants. Its file list is cut
  too (301 lines, 150 shown), and `xfce4-session` still read the host's
  `/etc/xdg/autostart/`. The recipe now binds `$SNAP/etc/xdg` to `/etc/xdg`.
  See
  [that record](ci-troubleshooting/failures/5608-xfce-strict-session-gate.md#record-of-run-52883354798-after-the-grants).
- The whole `devmode` record of run 52963358121 has no `snap run` line and no
  host `/etc/xdg` read. The snap now removes the sources of more lines: it starts
  no `ssh-agent` and no `systemctl`, and keeps the ICE authority file in its
  runtime directory. So the Xfce session has no SSH agent of its own.
  `snapper/snapd/0006-session-snap-xfce-reads.patch` adds read-only rules for
  the keyboard layout and `cpu.max`. See
  [the record](ci-troubleshooting/failures/5608-xfce-strict-session-gate.md#record-of-run-52963358121-whole-list).
- The record of run 53002465231 has one AppArmor line left, `/dev/udmabuf`,
  which Mesa's software renderer opens.
  `snapper/snapd/0007-session-snap-udmabuf.patch` adds its AppArmor rule and
  udev tag. It answered none of the three seccomp calls. See
  [the record](ci-troubleshooting/failures/5608-xfce-strict-session-gate.md#record-of-run-53002465231-after-the-sources-were-removed).
- The boot gate fails on a strict session's AppArmor denials. `snapper-report`
  prints every `apparmor="DENIED"` line of the session snap's profiles in
  `--- apparmor session denials`, and `boot()` in `snapper/ci.sh` fails on any
  line, or on a report without the section, and saves the lines as
  `session-denials.txt`. The check covers the session snap only: a denial of
  another snap (pipewire, GNOME) does not fail it, also when its `peer_label`
  names the session snap. A denial of `snap-update-ns.<session>`, the mount
  helper of snapd, does not count either.
- The boot gate also saves `session-allowed.txt`: what strict confinement
  would block in a `devmode` session. It has the `ALLOWED` and seccomp lines of
  the session snap's profiles, at most 400 file lines and 150 D-Bus and 150
  seccomp lines. A `snapper-cut:` line gives the total of a kind that was cut. The
  list does not fail the gate.
- The login screen is GDM from the GNOME snap set, and the first-boot wizard
  is the GNOME wizard. These images seed the GNOME snaps for them.
- Each session runs on a private session bus. The user bus of the host does not
  see the services in the session snap.

### Architecture support (`arm64`)

`snapper/ci.sh`, `snapper/Containerfile`, `snapper/payload.sh`,
`snapper/medium-payload.sh`, `snapper/bootcify.sh`, `snapper/runner-setup.sh`,
and `snapper-report` support both `amd64` and `arm64` (selected by `ARCH` or
`uname -m`). Each in-house session recipe (`snapper/snaps/*/snap/snapcraft.yaml`)
declares both `amd64` and `arm64` platforms. On `arm64`, `snapper/ci.sh snaps`
rewrites the Ubuntu archive URL to `ports.ubuntu.com/ubuntu-ports`. The
`snaps` and `build` stages build for the host, so `ARCH` must match it. The
in-house snaps pack on an Ubuntu 26.04 host only (`--destructive-mode`).

The image names one serial console for each architecture in
`usr/lib/bootc/kargs.d/`: `ttyS0` on `x86_64`, `ttyAMA0` on `aarch64`. The
`arm64` QEMU machine gets a USB keyboard for the first-boot keys.

Limits on `arm64`:

- **KDE stays `amd64`-only.** Upstream `kf6-core26` and `plasma-core-desktop`
  dropped `arm64`, so `snapper/ci.sh` refuses `DESKTOP=kde` when `ARCH=arm64`.
- **Missing KVM on CI runners.** `.github/workflows/build-snapper.yml` still runs on
  `ubuntu-26.04` (`amd64`), because GitHub-hosted `arm64` runners lack `/dev/kvm`
  for the QEMU boot, lifecycle, and live gates. Native `arm64` VM boots remain
  unproven in CI.
