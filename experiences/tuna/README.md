# Tuna Desktop on TunaOS

Tuna Desktop was called Roost until tuna-os/tuna-desktop#536 renamed it (naming table in tuna-os/tuna-desktop#505). The supported image reference is `ghcr.io/tuna-os/marlin:tuna`. The owner decided to stop publishing the former `marlin:roost` tags immediately. Existing old tags remain at their last build; installs following them need the explicit switch below to receive updates.

tunaOS#2990 and tuna-os/tuna-desktop#69 track admission. The rollout admits 15 amd64 Tuna images, with no ISO or LUKS matrix expansion. Each admitted image is built and boot-gated in CI.

The key is byte-identical to tuna-os/tunaos-packages `public.gpg` at commit `f560ade103d6369794c177e50cfd0e77863dc0c7`, SHA256 `4de5dfede473d4d56d79719a23e7b0925336719adfc142ea638735118039a82e`, primary fingerprint `4E5CC9F8B3B521793D95266E629BE6EA45188366`. Package signatures are required. The image takes Tuna Desktop only from `tunaos/tuna-desktop`; for other packages, the Arch repositories keep precedence. `marlin:tuna` installs exactly the published v1.0.0-beta.5 release (`tunaos/tuna-desktop=1.0.0beta.5-1` in `manifests/desktops/tuna-arch.yaml` and `manifests/desktops/tuna.yaml`); a later release is an explicit bump of that pin.

After the package install, the `tuna-geoclue-agent-policy` hook runs `TUNA_IMAGE_BUILD=1 /usr/libexec/tuna-geoclue-agent-policy`, as upstream's `packaging/marlin/Containerfile` does. The helper ships in the package from v1.0.0-beta.3. GeoClue's agent whitelist replaces the packaged list and does not append to it, so the helper writes `/etc/geoclue/conf.d/00-tuna-desktop-agent.conf` from the packaged `geoclue.conf` list plus `tuna-shell`, and records `/usr/share/tuna-desktop/geoclue-agent-policy.json`. It refuses administrator-modified inputs and grants no application location access.

Every Tuna image runs the hook. The helper reads the digest of the packaged `geoclue.conf` from the native pacman, RPM or dpkg database, so each base installs its GeoClue service package. On Debian, nothing else installs `geoclue-2.0`, so the apt section names it.

	All Tuna flavors log in through canonical `gdm.service` (tunaOS#3438). Debian and Ubuntu retain `gdm3` as the package and executable name. GDM lists the shipped `tuna.desktop` session itself, so no Tuna flavor installs greetd, gtkgreet, cage, `/etc/greetd/environments` or a `Tuna` launcher. `marlin:tuna` (tunaOS#6176) and `wolffish:tuna` (tunaOS#6260) are the exceptions: the `tuna-greeter` hook makes GDM start the Tuna login screen (`tuna-compositor --greeter`), which has no variant accent. On GDM 48 or older that hook keeps GNOME Shell's greeter. On the other bases, an instance-scoped systemd user drop-in (`org.gnome.Shell@gdm.service`, the greeter shell instance) layers the variant's `TUNAOS_ACCENT` over GNOME Shell's packaged dark, light and high-contrast stylesheets through a GLib resource overlay; regular user sessions run the wayland/x11 instances without the overlay and the upstream resource stays untouched. `tuna.desktop` starts `tuna-session`, and `tuna-lock` handles unlock through PAM. `XDG_CURRENT_DESKTOP` remains `Tuna:GNOME`, so xdg-desktop-portal reads `tuna-portals.conf`.

New accounts start Tuna on all supported GDM versions. GDM 47 to 50 use
`Session=tuna` in both account templates. GDM 51 and later use empty `Session=`
when the daemon supports `FallbackSession`.

Then `[daemon] FallbackSession=tuna` selects Tuna. GDM reads one config file
that its binary names: `/etc/gdm3/daemon.conf` on Debian,
`/etc/gdm3/custom.conf` on Ubuntu and `/etc/gdm/custom.conf` on Fedora. The
helper writes there. GDM can save a first choice through AccountsService. The
helper never changes a choice that a user saved. GDM has no `DefaultSession`
key.

The installer makes no account. On the first boot, GDM finds no user and
starts GNOME Initial Setup, which makes the account. All Tuna bases install
it with a real locale for its language page, but Gentoo does not. Gentoo
needs a keyword policy for the overlay ebuild first (tunaOS#4426).


Upgrades from the `roost` flavor: the `tuna-desktop` package `provides` `roost` and ships a hidden `roost.desktop` (`NoDisplay=true`, `Exec=tuna-session`) so a display manager that remembers the "roost" session still starts Tuna Desktop, and a `roost-lock` PAM service for a session started before the upgrade. The `roost-*` binary links shipped with v1.0.0-beta.1 only and were dropped in v1.0.0-beta.2 (tuna-os/tuna-desktop#775). Nothing in the image installs or requires a package named `roost`.

The desktop contract checks the versions of the session programs (including `tuna-wallpaper-svg`): with `tuna-shell-host` up to beta.4, and with both `runa-tuna` and `tuna-settings` where the package has Runa, which it can from beta.5. It also checks that no `roost-*` binary link remains, both session entries, both PAM services, the user session target, the GDM login screen with autologin disabled, calendar server, IBus, portal backends, keyring, WirePlumber and greeter. Tuna Desktop is GDM-only. The package dropped the greetd greeter `tuna-greeter` in release `1.0.0~beta.2-2` (tuna-os/tunaos-packages#950). From beta.4, `tuna-greeter` is GDM's own login screen, and the package installs it inactive (tuna-os/tunaos-packages#1187). `marlin:tuna` pins beta.5, and the pinned Wolfi repository serves beta4 to `wolffish:tuna`, so both have this greeter. The bases that pin beta.3 have no `tuna-greeter`. EL10 pins beta.5 and does not run the `tuna-greeter` hook, so it keeps GNOME Shell's login screen with `tuna-gdm-theme`; whether the EL10 beta.5 package installs `tuna-greeter` inactive is not measured here. The contract accepts only the second one and checks `tuna-greeter` and `tuna-x11-frames` with it. It requires GDM to start it on `marlin:tuna` and `wolffish:tuna`, and fails if another base starts it. Image and runtime contract results are still required before publication; source checks do not establish boot readiness.

## Other variants

tuna-os/tuna-desktop ADR 0008 ships Tuna Desktop on every TunaOS variant, or records it as unsupported with a reason. `tuna_rollout` in `tunaos.toml` is that record; `tests/test_tuna_admission.py` keeps it complete and in step with the flavor cells.

The installer status of each Tuna cell is in [What we can prove](../../docs/WHAT-WE-CAN-PROVE.md#the-tuna-flavor-on-each-variant). On 2026-11-29, four cells pass all seven stages. Others fail at a named stage, or have no run.

- EL10 (`yellowfin:tuna`, `albacore:tuna`, `skipjack:tuna`) installs `tuna-desktop-1.0.0~beta.5-1.el10` and its dependencies from the factory's el10 index (`repo.tunaos.org/repo/10/x86_64` on amd64, `repo.tunaos.org/rpm/el10/aarch64` on arm64; arm64 boot and session are unproven). GDM and the other desktop packages come from EL10.
- Fedora 44 (`bonito:tuna`) installs `tuna-desktop-1.0.0~beta.3-1.fc44` from the factory's fedora index (`repo.tunaos.org/xfce/44-x86_64`); GDM and the rest are Fedora's.
- Fedora ELN (`wahoo:tuna`) installs `tuna-desktop-1.0.0~beta.3-1.eln159` from the factory's eln index (`repo.tunaos.org/rpm/eln/x86_64`); GDM and the rest are ELN's.
- Fedora Rawhide (`bonito:tuna-rawhide`) installs `tuna-desktop-1.0.0~beta.3-1.fc46` from the factory's Rawhide index (`repo.tunaos.org/rpm/rawhide/x86_64`) through the manifest's `rawhide` section; GDM and the rest are Fedora's.
- Fedora Hummingbird (`hummingbird:tuna`) installs `tuna-desktop-1.0.0~beta.3-1.bfin1` from the build-chain index (`repo.tunaos.org/hummingbird/20251124-x86_64`, priority 5, `gpgcheck=1`). Hummingbird ships no desktop. GDM, the GNOME session, TuneD and its `rpm-ostree` come from the pinned utah-packages repository (priority 4). The cell uses the `tuna-hummingbird` stage of `Containerfile.el10`, which mounts that repository. The list also names firmware, Mesa drivers and an English locale, because the base has none. No Hummingbird repository has `liberation-fonts`. Unlike the other Hummingbird desktops, the Tuna transaction is strict: a missing package fails the build.
- Ubuntu 26.04 (`grouper:tuna`) and the Ubuntu interim release (`stingray:tuna`, 26.10 today) install `tuna-desktop=1.0.0~beta.3-1`. Debian 13 trixie (`flounder:tuna`) and Debian sid (`flounder:tuna-sid`) install the same version. Each variant gets the package from the signed Tideforge index for its base: `repo.tunaos.org/tideforge/ubuntu/`, `repo.tunaos.org/tideforge/ubuntu-rolling/`, `repo.tunaos.org/tideforge/debian-trixie/` or `repo.tunaos.org/tideforge/debian-sid/`. apt verifies each index with its `tideforge.gpg` (`signed-by`). The `gdm3` package of the distribution supplies the login screen. trixie has gtk4-layer-shell 1.0, which is too old for tuna-desktop. Thus the trixie build has a private copy, and the image does not install `libgtk4-layer-shell0` from Debian.
- Ubuntu 24.04 noble (`gurnard:tuna`) installs `tuna-desktop=1.0.0~beta.3-1` from `repo.tunaos.org/tideforge/ubuntu-noble/` (`signed-by` its `tideforge.gpg`). It uses the `noble` section of the manifest. install-desktop.sh selects that section from the `ubuntu:noble` base reference, as it selects `rawhide`. Noble never shipped gtk4-layer-shell, so the factory's `libgtk4-layer-shell0` 1.3.0 arrives as tuna-desktop's dependency from the same index. Noble's archive has no `ptyxis`, so the section installs Ubuntu 24.04's `gnome-terminal` instead.
- openSUSE Tumbleweed (`sailfin:tuna`) installs `tuna-desktop-1.0.0~beta.3-1` from the factory's opensuse-tumbleweed index (`repo.tunaos.org/rpm/opensuse-tumbleweed/x86_64`, `pkg_gpgcheck` against `https://repo.tunaos.org/public.gpg`). GDM and the other packages come from Tumbleweed. `dbus-1-tools` supplies `dbus-update-activation-environment` and power profiles come from `power-profiles-daemon`, as on sailfin's GNOME flavor.
- Gentoo stage3 (`guppy:tuna`) pins the published `gui-wm/tuna-desktop-1.0.0_beta3::tunaos` from the native gpkg binhost with signatures (`repo.tunaos.org/gentoo/binpkgs/amd64`). `getuto` establishes Portage's trust root; the image imports the TunaOS fingerprint `4E5CC9F8B3B521793D95266E629BE6EA45188366` and signs it locally, then enables `binpkg-request-signature`. Gentoo supplies GDM and the remaining session dependencies. Orca needs `brltty[python]`, enabled before dependency resolution; its missing USE flag stopped run `40890981201`, job `123564561189`. `gnome-remote-desktop[rdp]` needs `freerdp[server]`, also enabled before the desktop emerge; its missing USE flag stopped run `43631984997`, job `132560526221`.

The factory's [run `43632236349`](https://github.com/tuna-os/tunaos-packages/actions/runs/43632236349) published the signed beta.3 package for Gentoo, which `guppy:tuna` installs. The served `tuna-desktop-1.0.0_beta3-1.gpkg.tar` (`SHA256: 5b4366130d19d96b56da30cba6e343bd533d6302c8141b5f730afa85e4749fd7`) is built from desktop tag `v1.0.0-beta.3`. It contains the six binaries that the desktop contract checks, and no `/usr/bin/tuna-greeter`.

A published package is not image qualification. Guppy's Tuna cell stayed under `promotion_hold = true` until its image had three proofs: the strict desktop contract, an immutable index, and a boot and login. Builds 47126973115, 47349521563 and 48134171686 gave all three. Each passed the Desktop contract and signed its `-candidate` index. The Gate booted that index and logged in through GDM. The hold ended on 2026-12-10.

The Gentoo beta.3 package comes from desktop tag `v1.0.0-beta.3`, not the current desktop source.

The detector for Tuna PR images includes Guppy in its list of admitted variants. Run `41215956243` created no Guppy image job, because that list lacked Guppy although `tunaos.toml` enabled the flavor. That run is not Gentoo image evidence. Regression tests for admission check both shared inputs and `Containerfile.gentoo` against the full admitted set.

The dnf factory repositories keep `gpgcheck=1` against `https://repo.tunaos.org/public.gpg` and sit at priority 100, behind the distribution repositories, so they only supply what the base lacks. The openSUSE one has no priority, so where Tumbleweed ships the same package the newer build wins. These cells are amd64 only. They use the `tuna` stage of `Containerfile.el10`, `Containerfile.opensuse`, `Containerfile.ubuntu`, `Containerfile.debian` or `Containerfile.gentoo` and the same GDM session, portal selection and desktop contract. The contract reads package ownership from the native pacman, RPM, dpkg or Portage database.

On Fedora and EL, GDM is supplied by the distribution. Power profiles come from `tuned-ppd`, as on those bases' GNOME flavors. `dbus-tools` supplies `dbus-update-activation-environment`, which beta.1 needs to start `graphical-session.target` and the portals (tuna-os/tuna-desktop#691 removes that need).

On the apt bases, the manifest selects canonical `gdm.service`; the package and executable remain named `gdm3`. The package supplies GDM's PAM and `display-manager.service` configuration; power profiles come from `power-profiles-daemon`.

## Switch an existing Roost install

After the Tuna image passes its published image qualification, save your work,
back up important data, and record the current deployment with `sudo bootc status`.
Then stage the new deployment and reboot:

```sh
sudo bootc switch --enforce-container-sigpolicy ghcr.io/tuna-os/marlin:tuna
sudo systemctl reboot
```

After reboot, `sudo bootc status` must show the Tuna image as booted. Select
`Tuna Desktop` at the greeter, verify login and lock/unlock, and check your home
files against the backup. A bootc switch replaces the image deployment; home
data remains in `/var/home`. Keep the previous deployment until these checks
pass. If the new deployment fails, select the previous deployment from the boot
menu or stage it with `sudo bootc rollback` and reboot.

This is the migration procedure to qualify; the source tests check its path
and compatibility contracts. A published-image migration run must still prove
login and data preservation before the team declares v1.
