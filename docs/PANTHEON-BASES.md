# Pantheon on every base: package availability

Research for [#4731](https://github.com/tuna-os/tunaos/issues/4731), part of
[#4730](https://github.com/tuna-os/tunaos/issues/4730). It answers one
question per base: can the Pantheon stack be installed from that base's package
manager, and what would a flavor need?

**Gurnard retired on 2026-12-04.** Pantheon is on `marlin:pantheon`. The
`ghcr.io/tuna-os/gurnard` tags stay frozen, and users can still pull them;
nothing builds them. Ubuntu Pantheon users move to `grouper:pantheon` when it
lands. The package work for the other bases is in #5433 (apt), #5434 (rpm),
#5435 (zypper) and #5436 (guppy).

This is a **dated measurement** (2026-11-25), not live status. Repositories
move; re-run the commands below before acting on a row. The gurnard package set
in `tunaos.toml` (`[desktops.pantheon.packages.apt]`) is the reference: `gala`,
`wingpanel`, `switchboard`-family, greeter, initial-setup, polkit agent,
session settings, default settings, icon theme, terminal and settings daemon.

## Result

| Base | Package base | Source that carries Pantheon | Verdict |
|---|---|---|---|
| gurnard | Ubuntu 24.04 noble | `ppa:elementary-os/stable` (gala 8.6.2, wingpanel 8.0.4, greeter 8.1.2, initial-setup 8.0.1) | **Shipping.** X11 session, LightDM, GPU runner |
| marlin | Arch | `extra`: full `pantheon` group (gala 8.6.2, wingpanel 8.0.4, switchboard 8.0.3, `pantheon-session` 8.1.0, `pantheon-default-settings` 8.1.1, `lightdm-pantheon-greeter` 8.1.2, `pantheon-initial-setup`, `pantheon-polkit-agent`, `pantheon-wayland`) | **Candidate: all packages in the base repo.** Do first |
| bonito (Fedora 44) | Fedora 44 | Partial: gala 8.4.1, wingpanel 8.0.4, `elementary-settings-daemon`, granite, plank, lightdm. No `switchboard`, greeter, initial-setup or polkit agent | **Needs packages** in `tunaos-packages` (greeter, switchboard, initial-setup, polkit agent, session/default settings). Shelf life: see bonito-rawhide |
| bonito-rawhide | Fedora Rawhide / 45 | None. `gala` and `wingpanel` are orphaned in dist-git (`dead.package`: "Orphaned for 6+ weeks"); F45 and rawhide repos carry only granite, plank, slingshot, icon theme | **Unsupported** until Fedora re-adopts them. F44 loses them at its own EOL for the same reason |
| albacore, yellowfin, skipjack | AlmaLinux 10 / Kitten / CentOS Stream 10 | None. EPEL 10 matched zero Pantheon names (not even `plank`); BaseOS/AppStream have none | **Unsupported for now.** Packaging the whole stack in `tunaos-packages` (as for `xfce-wayland`) is the only route; it is large (granite, gala against EL10's mutter, switchboard plugs, greeter). Needs a maintainer decision |
| flounder, flounder-sid | Debian 13 / sid | Archive has `plank` and `elementary-icon-theme` only (trixie 8.1.0, sid 8.2.0). No gala, wingpanel, switchboard, greeter | **Unsupported** unless built in-house (Tideforge). `PACKAGE-SOURCING.md` forbids using the Ubuntu PPA |
| grouper | Ubuntu 26.04 resolute | Archive: `plank`, icon theme only. Tideforge builds the stack (see [grouper](#grouper-the-apt-stack-from-tideforge)) | **Declared, held from promotion.** Running it is unproven |
| stingray | Ubuntu rolling (26.10 stonking) | Archive: `plank`, icon theme only. PPA publishes nothing for stonking | **Unsupported** |
| sailfin | openSUSE Tumbleweed | Partial: `pantheon-*` apps, `switchboard` 8.0.3, `pantheon-agent-polkit`, `pantheon-settings-daemon`, `pantheon-dock`, lightdm. No `gala`, `wingpanel`, greeter, initial-setup. `X11:Pantheon` OBS repo returns 404 | **Unsupported** without in-house `gala`/`wingpanel`/greeter packages |
| guppy | Gentoo | Not in `::gentoo`. Third-party overlay `pimvullers/elementary` (listed in the Gentoo overlay index, last push 2026-11-24) has gala 8.6.2, wingpanel, pantheon-greeter 8.1.2, pantheon-meta | **In progress.** The ebuilds live in the in-repo `gentoo-overlay/` (owner decision 2026-12-04, #5436). The pantheon profile has an `emerge` section. The overlay set, plugs included, resolves and builds (proven). The `guppy:pantheon` image builds and passes its desktop checks (proven, run 52568048210). The flavor is declared and held from promotion. Running the desktop is unproven (see below) |
| wahoo | Fedora ELN (tracks Rawhide) | Not measured directly; ELN follows Rawhide, where `gala`/`wingpanel` are retired | **Unsupported** (inference from Rawhide) |
| hummingbird | Rawhide fork | Ships no desktop by design (`docs/HUMMINGBIRD.md`) and Rawhide has no gala | **Unsupported** |

## Per-base record the issue asked for

| Base | Package source | Session | Display manager | GPU runner |
|---|---|---|---|---|
| gurnard | PPA (tier 3 exception) | X11 `pantheon` (Wayland autologin failed, #4547/#4573) | LightDM | yes |
| marlin | Arch `extra` (tier 1) | Wayland only: `pantheon-session` 8.1.0 ships `pantheon-wayland.desktop` and no X11 session, because `gnome-session` 51 has none (file list, 2026-12-04) | LightDM with `lightdm-pantheon-greeter`, which also runs on Wayland (`gala --wayland`) | yes (software GL does not draw Pantheon) |
| bonito (if packaged) | Fedora + Tideforge | X11 first; `pantheon-wayland` 1.1.0 is in F44 but unmeasured | LightDM (in Fedora) | yes |
| all others | none | n/a | n/a | n/a |

## Defects to carry over from gurnard

Marlin and bonito reuse the fixes in #4609, #4591, #4633, #4642, #4647, #4661
and #4724 only where they are not apt-specific. Two of them concern the
package contents, not the harness. Check each one for every family:

- The session needs the `gnome-session` systemd user units
  (`gnome-session-*@.target`). On Debian-family they come from
  `gnome-session-common`; Arch `gnome-session` and Fedora `gnome-session`
  (plus `gnome-session-wayland-session`) carry them in one package. Verify in
  the built image, not the manifest.
- The `gnome-settings-daemon` and `at-spi2-core` components must be present.
- The session needs its own user units enabled for every account. Arch's
  `pantheon-polkit-agent` and `pantheon-bluetooth-daemon` ship
  `io.elementary.desktop.agent-polkit.service` and
  `io.elementary.bluetooth.service` with
  `WantedBy=gnome-session-initialized.target`. But the packages do not
  enable them, and they ship no `/etc/xdg/autostart` entry. On the published
  marlin:pantheon (sha256:5f45098a3b8d6d2e455bd2d146ae77c5e76ed06c0c273410bac6eba55b5ecfa0)
  `systemctl --global is-enabled` reported `disabled` for both. The session
  had no polkit agent and no bluetooth daemon (#5650).
  `pantheon-session-user-units.sh` enables each unit the image ships. It
  fails when a unit stays disabled. `verify-desktop-experience.sh`
  (pantheon) also fails a unit that ships without enablement. Debian is the
  reference: the polkit deb's postinst enables its unit, and Ubuntu starts
  bluetooth from `/etc/xdg/autostart/io.elementary.bluetooth.desktop`.
- `tmp.mount` (#4715) is a Debian-family root-filesystem issue; check it per base.
- Super+T opens the terminal on elementary OS through the media-keys
  `terminal` key, which only Ubuntu's `gnome-settings-daemon` has (#5649).
  On every other base, `pantheon-terminal-shortcut.sh` binds it in
  `io.elementary.settings-daemon.applications` and enables
  `io.elementary.settings-daemon.service`. Arch ships that user unit
  disabled. The desktop contract for Pantheon checks the binding.

On marlin, `[desktops.pantheon-arch]` in `tunaos.toml` names `gnome-session`,
`gnome-settings-daemon` and `at-spi2-core`. The `pantheon-session-setup`
operation restarts the greeter after setup, sets the wallpaper, binds
Super+T and enables the session user units, because only
`Containerfile.ubuntu` runs `configure-desktop-runtime.sh`. The installer
medium sets the X11 login default only when the image has an X11 Pantheon
session (`installer-medium/live-pantheon-session.sh`).

## grouper: the apt stack from Tideforge

`grouper:pantheon` installs `[desktops.pantheon.packages.apt]`, which takes the
Pantheon packages from the Tideforge `ubuntu` index
([tunaos-packages](https://github.com/tuna-os/tunaos-packages), #5433). The
table above is the 2026-11-25 measurement, and this section is newer.

Measured on 2026-12-31, amd64: the dependency closure of the list resolves
against resolute `main` and `universe` plus the served Tideforge index (622
packages). The session is Wayland only: `io.elementary.session-settings` 9.1.0
ships `pantheon-wayland.desktop` and no X11 session, and the greeter runs
`gala --wayland`.

Not installed, because neither source has it:

- the Switchboard plugs, so Settings has no panels of its own from elementary
- `io.elementary.mail`, so its dock launcher stays empty
- the elementary wallpapers (the TunaOS wallpaper is the default)
- `touchegg`, so there are no multi-touch gestures

The flavor is declared as an image-only cell with `promotion_hold`. The image
build, the desktop checks, the running desktop, the GPU-runner strict test, the
signed publish and the installer cell are **not run** (unproven).

stingray, flounder and flounder-sid have no Pantheon packages in their
Tideforge indexes (2026-12-31).

## Version limits for the guppy overlay

`gentoo-overlay/` follows the elementary OS 8 releases, because it has gala
8.6.2. Do not update one of these packages alone:

- `session-settings` must be 9.0.0. Release 8.1.0 reads autostart files that
  `gnome-settings-daemon` 49 removed, so its build fails. Release 9.1.0 needs
  `io.elementary.gala.service`, but gala 8.6.2 installs
  `io.elementary.gala.target`.
- `settings-daemon` 8.5.0 builds without PackageKit, because `::gentoo` does not
  have it. The patch removes the `SystemUpdate` D-Bus object and its timer.
- `wingpanel` 8.0.4 supports mutter 45 to 48. The ebuild adds 49 and 50 with
  the `wingpanel-interface` part of upstream commits `cd4852e3` and `8bc5eeb8`,
  and takes `vapi/` from a snapshot of `8bc5eeb8`. A newer release tarball is
  not used: the GTK 4 port came before that commit, and the indicators here are
  GTK 3. It does not build with mutter 51.
- `wingpanel-quick-settings` 1.4.0 builds without PackageKit, for the same
  reason. The patch removes the "Install pending system updates" check box from
  the shutdown dialog.
- `wingpanel-indicator-ayatana` 2.0.3 is written for the Wingpanel 2.0 API and
  Canonical's `libindicator`, which `::gentoo` lacks, and upstream archived the
  project. `files/wingpanel-8.patch` ports it to Wingpanel 8 and
  `libayatana-indicator`. The port builds in Portage (run 51871970108). The plugin shows
  nothing unless `ayatana-indicator-application` supplies `libapplication.so`,
  and `::gentoo` does not have that package. No other ebuild depends on it.
- `greeter` 8.1.2 supports mutter 45 to 49, but `::gentoo` has 48.8 and 50
  (2026-12-22). The ebuild applies three upstream commits made after 8.1.2:
  libmutter-18 support, a Wayland session type for LightDM, and a fix for a
  crash at start with mutter 47 and later. It does not build with mutter 51.
- `bluetooth-daemon` must be 8.0.0. Release 1.1.0 has no systemd user unit, so
  `pantheon-session-user-units.sh` has nothing to enable.

Atoms to use in an ebuild of this overlay:

- Granite 6 (GTK 3) is `<dev-libs/granite-7:0`. `::gentoo` has granite 7 in
  `SLOT=0`, so `dev-libs/granite:0` selects a library without `granite.pc`.
- Mutter is `x11-wm/mutter`, not `gnome-base/mutter`.

The `emerge` section sets `USE=non-root` for `x11-misc/lightdm`. Without it,
`::gentoo` runs the greeter as root, and the polkit rule of Initial Setup names
the `lightdm` user. It also names `icons`, `stylesheet`, `wallpapers` and the
`switchboard-plug-*` packages, because no other ebuild depends on them. It
leaves out `wingpanel-indicator-ayatana`, which shows nothing on Gentoo.

### Switchboard plugs

The plugs follow the Arch profile `[desktops.pantheon-arch]` and build against
`switchboard` 8.0.3. They resolve and build (proven): run
[51903548195](https://github.com/tuna-os/tunaOS/actions/runs/51903548195)
(pull request #6292, head `5c45f9f5b`) succeeded. Using them in a running
desktop is unproven.

- **About is not carried.** `elementary/settings-system` 8.2.3 needs
  `packagekit-glib2`, and `::gentoo` does not have PackageKit.
- The plugs stay on the 8 series, with the `gala` 8.6.2 shell and `switchboard`
  8.0.3. Seven of them have a newer release that is not used and was not built
  (2026-12-26): `datetime`, `desktop`, `display`, `mouse-touchpad`, `power` and
  `user-accounts` 9.0.0, and `keyboard` 9.1.0. Upstream also has `gala` and
  `settings` 9.0.0. Moving the overlay to that series is separate work.
- `network` needs `net-misc/networkmanager[vala]` for `libnm.vapi`.
- `locale` installs languages, and `keyboard` installs input method engines,
  with Ubuntu tools. Those parts cannot work on Gentoo.
- The on-screen keyboard settings button of `keyboard` starts
  `onboard-settings`. `::gentoo` has no `onboard` package (2026-12-26), so the
  button only logs an error.
- The Rotation Lock control of `display` needs the `iio-sensor-proxy` service.
  No such package was found in `::gentoo` (2026-12-26), so the control stays
  hidden.

## Recommendation

1. Use **marlin** as the second reference base. It is the only base where
   the system repo already has every package, so no new package work is
   necessary. Add these items:
   - `manifests/desktops/pantheon-arch.yaml` (pattern: `xfce-arch.yaml`)
   - a `[[variants.marlin.flavors]]` entry with `id = "pantheon"`
   - a live-ISO adapter
   - a strict run on the GPU runner

   Open that work as its own issue.
2. **bonito** is feasible, but `tunaos-packages` must build five packages for
   it. It also has an end date, because Rawhide orphaned gala and wingpanel.
   Do not start it before marlin passes. Ask the maintainers if the work is
   worth it for a flavor that will retire.
3. Mark these bases unsupported for Pantheon, for the reasons above.
   They are bonito-rawhide, EL10 (albacore, yellowfin, skipjack), flounder,
   flounder-sid, stingray, sailfin, wahoo and hummingbird. Record
   them in the coverage page that #4730 tracks. Revisit a base when its
   package route changes. For example, the PPA publishes for 26.04, Fedora
   adopts gala again, or a maintainer approves in-house builds.
4. **guppy** takes the stack from the in-repo `gentoo-overlay/` (#5436). The
   pantheon profile has an `emerge` section, and it builds in an image (see the
   image probe below). The `guppy:pantheon` flavor is declared and held from
   promotion (`promotion_hold`), and the About plug is left out (see above).
   Running the desktop is unproven.

   The workflow `.github/workflows/guppy-pantheon-overlay-probe.yml` measures
   the overlay build. It runs on pull requests that change the overlay or the
   probe, and you can start it by hand. In the Gentoo stage3 that guppy uses, it
   resolves each ebuild alone and then the whole set, and it builds what
   resolved. It publishes nothing.

   Run
   [51871970108](https://github.com/tuna-os/tunaOS/actions/runs/51871970108)
   (pull request #6279, head `f8a81b783`) succeeded. It is proven that every
   Pantheon ebuild then in the overlay resolves and builds, and so does the
   whole set. The Switchboard plugs came after that run. Run
   [51903548195](https://github.com/tuna-os/tunaOS/actions/runs/51903548195)
   (pull request #6292, head `5c45f9f5b`) succeeded with them.

   The USE flags that the ebuilds need from `::gentoo` are in
   `scripts/probe-gentoo-overlay.sh` (`PANTHEON_GENTOO_USE`) and in
   `emerge_package_use` of the pantheon profile. A test keeps the two equal.

   The workflow `.github/workflows/guppy-pantheon-image-probe.yml` measures the
   uncached `guppy:pantheon` image build. It runs by hand
   (`workflow_dispatch`) and on pull requests that change `gentoo-overlay/`,
   `Containerfile.gentoo`, `build_scripts/desktop/pantheon-*.sh` or the workflow.
   It builds `guppy:pantheon` with no layer cache
   (`SKIP_RECHUNK=1`, `--layers`, no `--cache-from` or `--cache-to`), runs
   `verify-desktop-experience.sh pantheon` and `verify-desktop-wallpaper.sh
   pantheon`, records the LightDM greeter configuration, and publishes nothing.

   Run
   [52568048210](https://github.com/tuna-os/tunaOS/actions/runs/52568048210)
   (pull request #6412, head `ad2c062fb`) succeeded on 2026-12-29. It is proven
   that the image builds and passes both desktop checks. The job ran from
   16:51:12Z to 19:22:56Z, about 2h32m, with no layer cache.

## guppy: build cache and promotion

### Build cache plan

How a guppy build caches today:

- **Registry layer cache.** `reusable-build-image.yml` gives buildah
  `--layers --cache-from <registry>/<project>-buildcache`. It adds `--cache-to`
  only on a run that is not a pull request and does not publish with a
  non-owner registry secret.
- **The desktop is one layer.** One `RUN` of `Containerfile.gentoo` does the
  whole desktop emerge. A build that stops inside it caches none of it. A change
  to any `build_scripts/**/*.sh` changes `BUILD_SCRIPTS_HASH`, and the layer is
  built again.
- **Binhost.** `::gentoo` dependencies can come from the Gentoo binhost, when a
  binary there matches the version and USE flags. The overlay packages are never
  there, so each build of the layer compiles all of them.
- **Time limit.** A guppy build stops after 330 minutes, and its job after 360.

Image probe run 52568048210 built `guppy:pantheon` on a hosted runner with no
cached desktop layer. The whole job, with the desktop checks, took about 2h32m
(2026-12-29).

The plan:

1. Add no new cache and no binhost. The measured time is under the 330-minute
   limit, and the registry layer cache already covers a rebuild with no changes.
2. To measure again, run `gh workflow run guppy-pantheon-image-probe.yml`. It
   also runs on pull requests that change `gentoo-overlay/`,
   `Containerfile.gentoo`, `build_scripts/desktop/pantheon-*.sh` or the
   workflow. A change to other inputs, such as `tunaos.toml` or
   `install-desktop.sh`, needs a manual run.
3. If a later build gets too close to the limit, publish signed binary packages
   of the overlay set to a TunaOS binhost, and name it in `binrepos` of the
   `emerge` section, as the `tuna` profile does. A publish needs the owner's OK.

### Before `guppy:pantheon` is promoted

`guppy:pantheon` is declared as an image-only cell (no ISO, qcow2 or LUKS test).
`promotion_hold` stays until a built candidate has been pushed and signed, and a
boot gate has logged in through LightDM.

- **Image build: proven.** Run 52568048210 built the `emerge` section and passed
  `verify-desktop-experience.sh pantheon` and
  `verify-desktop-wallpaper.sh pantheon`. The session setup
  (`pantheon-session-setup`: greeter refresh, user units, wallpaper, Super+T)
  is part of that build.
- **Greeter.** Which greeter LightDM starts at boot is unproven (**not run**).
- **Boot gate login.** **Not run** (unproven).
- **Running desktop.** **Not run** (unproven).
- **Live ISO.** The live session on guppy is **not run** (unproven).
- **Proof.** The GPU-runner strict test, the signed publish and the installer
  cell are **not run** (unproven).

## Reproduce

```sh
# Debian / Ubuntu archives (package names starting gala|wingpanel|switchboard|plank|io.elementary.|pantheon|elementary-)
curl -s http://deb.debian.org/debian/dists/trixie/main/binary-amd64/Packages.xz | xz -dc | grep -E '^Package: (gala|wingpanel|switchboard|plank|io\.elementary\.|pantheon|elementary-)'
# elementary PPA, per series (empty entries = not published)
curl -s "https://api.launchpad.net/devel/~elementary-os/+archive/ubuntu/stable?ws.op=getPublishedBinaries&binary_name=io.elementary.wingpanel&exact_match=true&status=Published&distro_arch_series=https://api.launchpad.net/devel/ubuntu/resolute/amd64"
# Fedora / EPEL / openSUSE: fetch repodata/repomd.xml, then the primary.xml.zst it names, and grep <name>
#   https://dl.fedoraproject.org/pub/fedora/linux/releases/44/Everything/x86_64/os/
#   https://dl.fedoraproject.org/pub/epel/10/Everything/x86_64/
#   https://download.opensuse.org/tumbleweed/repo/oss/
# Fedora retirement marker
curl -s https://src.fedoraproject.org/rpms/gala/raw/rawhide/f/dead.package
# Arch
curl -s "https://archlinux.org/packages/search/json/?name=gala"
curl -s https://archlinux.org/groups/x86_64/pantheon/
```
