# ❄️ Icefish

**TunaOS on NixOS.** Icefish builds each TunaOS desktop from a Nix flake as a
sealed [bootc](https://bootc.dev) image on bootc's
[composefs backend](https://bootc.dev/bootc/bootc-composefs.html), using
[nixos-bootc](https://github.com/yeetypete/nixos-bootc).

> [!WARNING]
> **Experimental.** The composefs backend has no automatic rollback (no boot
> counter) yet, and its installer medium cell is not promoted
> ([installer path](../docs/NIXOS-INSTALLER-PATH.md)). Use Icefish in a VM or on a
> machine you can reinstall. The issue for this work is [tuna-os/tunaOS#5246](https://github.com/tuna-os/tunaOS/issues/5246).

Icefish was the repository tuna-os/icefish. It is now this directory of
tunaOS, with its history. The flake is [`flake.nix`](../flake.nix) at the
root of this repository, and the workflow is
[`build-icefish.yml`](../.github/workflows/build-icefish.yml).

| Image | Desktop | MAC |
|---|---|---|
| `ghcr.io/tuna-os/icefish:base` | none | none |
| `ghcr.io/tuna-os/icefish:gnome` | GNOME (GDM) | AppArmor (enforce profiles for the installer daemon and frontend; install-boot gate proven, run 51032076295) |
| `ghcr.io/tuna-os/icefish:kde` | KDE Plasma 6 (SDDM, Wayland) | none |
| `ghcr.io/tuna-os/icefish:cosmic` | COSMIC (cosmic-greeter) | none |
| `ghcr.io/tuna-os/icefish:niri` | niri (greetd + regreet) | none |
| `ghcr.io/tuna-os/icefish:xfce` | XFCE, Wayland session (LightDM) | none |
| `ghcr.io/tuna-os/icefish:pantheon` | Pantheon, Wayland session (LightDM + io.elementary.greeter) | none |
| `ghcr.io/tuna-os/icefish:tuna` | Tuna Desktop (GDM) | none |

The `gnome` job of [Build Icefish run 51032076295](https://github.com/tuna-os/tunaOS/actions/runs/51032076295)
(`main`, 2026-12-22) passed the AppArmor enforce-mode gate. The gate proves:

- AppArmor is enabled and has profiles loaded.
- `fishermand` and `gnome-setup` run under their profiles in enforce mode.
- Partition, format, mount and copy operations on a loop disk work under the
  `fishermand` profile.
- The kernel logs no `DENIED` event for either profile.

Two items are not run: a full install through the frontend under the profiles,
and the `mac` field of a stage 6 `image-installer.yml` run.

Images are x86_64 only. Before CI pushes and signs a tag, it installs that
exact image on a blank disk in a VM and boots it. Then it gets to the desktop
session and boots the disk again from cold. `/home`, `/etc`, the users and
the machine ID must persist.

**niri:** the session starts in the VM test. But niri does not draw without
a GPU render node, because it skips software renderers. CI pushes niri only
after a job on a runner with a render node sees niri draw. Four of the other
desktops are below, from the VM test.
The shell is Dux Modular Shell (DMS, formerly DankMaterialShell), as on the
other niri images.

**Pantheon** has the experience of `marlin:pantheon`: the `pantheon-wayland`
session, LightDM with io.elementary.greeter, and the image's wallpaper in the
session and on the greeter. The accent is the elementary stylesheet of the
record's `gnome_accent` (blue is blueberry).

**Tuna** is Tuna Desktop 1.0.0-beta.3, the release that `tunaos.toml` pins
for the RPM, DEB and Gentoo bases (Arch has beta.4). No distribution packages it for Nix, so
[`pkgs/tuna-desktop.nix`](pkgs/tuna-desktop.nix) builds it. That file names
its source (the tunaos-packages recipe and its commit) and what it changes
for NixOS. Tuna is the only session that GDM offers.

**Wallpaper.** KDE, COSMIC, niri, XFCE and Pantheon show the wallpaper of
tunaOS's [`system_files`](../system_files/usr/share/backgrounds/tunaos) in the
session and on the greeter. COSMIC and Pantheon compile their greeter's
background into the program, so the image builds those two greeters again. XFCE
compiles its default desktop background into xfdesktop, so the image builds
xfdesktop again. The GDM login screen (GNOME, Tuna) shows the TunaOS logo. The
XFCE change and the GDM logo are unproven until a Build Icefish run shows them.
The KDE, COSMIC and XFCE screenshots below are from before these changes.

| GNOME | KDE Plasma |
|---|---|
| ![GNOME](docs/screenshots/gnome.png) | ![KDE](docs/screenshots/kde.png) |
| **COSMIC** | **XFCE (Wayland)** |
| ![COSMIC](docs/screenshots/cosmic.png) | ![XFCE](docs/screenshots/xfce.png) |

## How it differs from NixOS

- The image is **sealed**. `nixos-rebuild` and the Nix daemon are off. You
  update with `bootc upgrade` (uupd runs it on a timer), and switch images
  with `bootc switch`.
- The root is a transient overlay of the image. `/etc` and `/var` persist,
  as on the other tunaOS bases: `/etc` is per deployment and bootc carries
  your changes to the next image. `/home`, `/root`, `/opt`, `/srv` and `/mnt`
  live in `/var`.
- Apps come from Flatpak (the image adds Flathub and, on the desktop
  flavors, FlatPark), containers (podman,
  distrobox) and Homebrew (`programs.nix-ld` provides the FHS loader).
- The first boot with a network installs the default apps of a desktop flavor,
  Firefox and the Bazaar app store among them. The list is
  `[flatpak_preinstall]` in [`tunaos.toml`](../tunaos.toml), which the other
  images read too. It takes a few minutes, so the apps can appear after your
  first login.
- To change the system, change the flake and build your own image.
- The version is the date and short hash of the tunaOS commit, for example
  `20261222.6147b77`. `bootc status` shows it with the date of that commit,
  and `/etc/os-release` has it as `IMAGE_VERSION`. The full hash is the
  image label `org.opencontainers.image.revision`. The build takes these from
  the source, not from the clock, so the same commit gives the same image.

## How it differs from the other TunaOS bases

This repository builds the other bases from Containerfiles and shared build
scripts. Icefish shares none of that pipeline: the system is in `/nix/store`,
not FHS `/usr`, and there is no package manager in the image. The TunaOS
contract (the brand, `image-info.json`, remora, uupd, Flatpak) is in
[`modules/icefish-base.nix`](modules/icefish-base.nix), and the pins for remora
and uupd match tunaOS's.

Icefish does not have `rpak` yet. The runtime
desktop contract reports `rpak unsupported` on it and does not fail for that.

## Install

From a Linux machine with rootful podman, onto a disk you want to **erase**.
The image has no `/usr/bin`: bootc and its tools are in the NixOS system
closure that the image's `Cmd` names, so the command looks that up first.

```sh
IMG=ghcr.io/tuna-os/icefish:gnome
sudo podman pull "$IMG"
SYS=$(sudo podman image inspect "$IMG" --format '{{index .Config.Cmd 0}}' | xargs dirname)
sudo podman run --rm --privileged --pid=host \
  -e HOME=/root \
  -e PATH="$SYS/sw/bin:$SYS/sw/sbin:/usr/local/bin:/usr/bin:/usr/sbin:/bin:/sbin" \
  -v /dev:/dev -v /var/lib/containers:/var/lib/containers \
  -v /etc/containers:/etc/containers:ro \
  --security-opt label=type:unconfined_t \
  "$IMG" "$SYS/sw/bin/bootc" install to-disk --composefs-backend \
    --filesystem ext4 --bootloader systemd --wipe /dev/sdX
```

Why each part is there:
- `HOME`: the image ships no `/etc/passwd`, so the container cannot look it up.
- `PATH`: bootc runs `cp` and other tools by name. The image's own profile
  comes first. The host directories follow because bootc re-executes parts
  of the install in the host's mount namespace, where `/nix/store` does not
  exist.
- `$SYS/sw/bin/bootc` by absolute path: the same re-exec needs it.
- To install to a file instead of a disk, add `-v /var/tmp:/var/tmp` and use
  `--generic-image --via-loopback /var/tmp/icefish.img` in place of
  `--wipe /dev/sdX`.

On first boot, before the login screen starts, every image asks on the
console (tty1) for a user name and password. That account is an
administrator (group `wheel`). The login screen then starts. The prompt does
not appear when the image already has a user (UID 1000 or higher), for
example one you declare in your own flake.

## Build

Run these commands from the root of the tunaOS repository, where
`flake.nix` is.

```sh
nix build .#gnome-image                              # OCI layout in ./result
nix build -L .#checks.x86_64-linux.gnome-install-boot  # install + boot VM test (needs KVM)
skopeo copy oci:result:latest containers-storage:localhost/icefish:gnome
```

## Verify

**An installed Icefish does not yet check the signature of its updates.** Its
`policy.json` accepts any image, so `bootc upgrade` takes whatever the registry
serves. `image-ref: ostree-image-signed:` in `/etc/ublue-os/image-info.json`
names a transport. It is not proof of a check. The manual `cosign verify` below
is the only check today
([#5491](https://github.com/tuna-os/tunaOS/issues/5491)).

The option `icefish.updatePolicy.publicKeyFile` makes the system require a
key-based signature on its own image. It is off until the release key exists
and the published images carry that signature. Do not set it before then: it
stops updates.

CI adds that key-based signature, next to the keyless one, only when the
`COSIGN_PRIVATE_KEY` and `COSIGN_PASSWORD` secrets are present
([`ci/sign-key.sh`](ci/sign-key.sh)). Installed machines still check nothing.
Enforcement waits for the key and a published `.sig` signature.

An upgrade test exists ([`icefish/tests/update-signature.nix`](tests/update-signature.nix),
check `base-update-signature`). With a key made for the test, it installs an
image without the policy and upgrades to one that has it. Under that policy it
expects a signed update to be accepted and an unsigned one to be refused. Treat
it as unproven until it has passed in CI.

```sh
cosign verify ghcr.io/tuna-os/icefish:gnome \
  --certificate-identity-regexp 'https://github.com/tuna-os/tunaOS/.github/workflows/build-icefish.yml@refs/heads/main' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

Images signed before the move have the identity
`https://github.com/tuna-os/icefish/.github/workflows/build.yml@refs/heads/main`.

## Layout

| Path | Contents |
|---|---|
| [`../flake.nix`](../flake.nix) | The flake. It reads the flavors and the installer pins from [`tunaos.toml`](../tunaos.toml). |
| `modules/` | The NixOS modules: the TunaOS contract and one module for each desktop. |
| `pkgs/` | remora, uupd, tuna-desktop, fishermand, gnome-setup and the installer medium payload. |
| `tests/` | The two VM tests of each flavor, the boot loop and the update signature test. |
| `patches/` | The patch to nixos-bootc. |
| `ci/` | The niri GPU job of the workflow. |

The flavors are `base` and the `desktops` of the `[[sibling_images]]` record
with `id = "icefish"` in `tunaos.toml`, in lowercase. To add a desktop, add
its module in `modules/desktops/` and its entry in `known` in `flake.nix`,
then add the desktop to that record.

## License

The files in this directory are under the MIT license ([`LICENSE`](LICENSE)).
Built on [nixos-bootc](https://github.com/yeetypete/nixos-bootc) (MIT).
The image installs the three shared checkers for the contract —
[`verify-desktop-experience.sh`](../build_scripts/checks/verify-desktop-experience.sh),
[`verify-branding.sh`](../build_scripts/checks/verify-branding.sh) and
[`verify-base-contract.sh`](../build_scripts/checks/verify-base-contract.sh) —
from the tunaOS tree (`icefish.desktopContract`, `icefish.brandingContract`
and `icefish.baseContract`, set in `flake.nix`). The VM test runs all three,
measured and not asserted. This directory does not keep a copy of them.
