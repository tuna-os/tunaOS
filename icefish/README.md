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

Images are x86_64 only. Before CI publishes a tag, it installs that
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
XFCE wallpaper and the GDM logo are proven by Build Icefish run 51851236960:
`xfce-session.png` shows the brand wallpaper, `published-xfce.png` shows it
behind LightDM, and `published-gnome.png` and `published-tuna.png` show the
TunaOS logo on GDM, with no NixOS logo in any of them.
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
- Apps come from Flatpak (desktop flavors register both `flathub` and
  `flatpark`; `base` registers only `flathub`), containers (podman, distrobox)
  and Homebrew (`programs.nix-ld` provides the FHS loader).
- The first boot with a network installs the default apps of a desktop flavor
  from `[flatpak_preinstall]` in [`tunaos.toml`](../tunaos.toml), which the
  other images read too (`base` installs none). From `flathub`, every desktop
  flavor gets Firefox (`org.mozilla.firefox`) and the Bazaar app store
  (`io.github.kolunmi.Bazaar`), and `gnome` also gets Extension Manager
  (`com.mattjakeman.ExtensionManager`). From `flatpark`, every desktop flavor
  gets Letters (`org.tunaos.letters`), Tables (`org.tunaos.tables`), and Decks
  (`org.tunaos.decks`); `gnome`, `kde`, `cosmic`, `niri`, and `tuna` get
  Compass (`org.tunaos.compass`); and `tuna` declares Agents
  (`org.tunaos.Agents`), though Icefish ships no host `omp` so Agents has
  nothing to run there. It takes a few minutes, so the apps can appear after
  your first login.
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

An installed Icefish checks the signature of its updates. Its `policy.json`
requires the key in [`keys/tuna-os.pub`](keys/tuna-os.pub) for
`ghcr.io/tuna-os/icefish`, so `bootc upgrade` and `podman pull` refuse an image
without it. Other images and registries are accepted as before
([#5491](https://github.com/tuna-os/tunaOS/issues/5491)).

- A machine installed from an older image starts to check after its next
  update. That one update is not checked.
- Images published before the release key (2026-12-25) have no key signature.
  A machine that checks refuses to `bootc switch` to them.
- The `podman pull` and `bootc install` of a first install do not check the
  signature. Check it yourself with the command below.

CI first pushes the dated tag `:<flavor>-<date>`. It adds the keyless
signature and the key signature to that digest, and verifies the key signature
against the public key. Only then does it move `:<flavor>` to the digest
([`ci/publish.sh`](ci/publish.sh)). If a signature fails, `:<flavor>` stays on
the previous image. The dated tag of that run can be unsigned.

A fork gets no signature rule until it adds `keys/<image owner>.pub` and the
`COSIGN_PRIVATE_KEY` and `COSIGN_PASSWORD` secrets. Publish signed images
before you add the public key.

The check `base-update-signature`
([`icefish/tests/update-signature.nix`](tests/update-signature.nix)) installs an image
without the policy and upgrades to one that has it. It expects a signed update
to be accepted and an unsigned one to be refused. It uses a key made for the
test.

To check an image by hand, use the keyless signature. It names the workflow
that built the image:

```sh
cosign verify ghcr.io/tuna-os/icefish:gnome \
  --certificate-identity-regexp 'https://github.com/tuna-os/tunaOS/.github/workflows/build-icefish.yml@refs/heads/main' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

Images signed before the move have the identity
`https://github.com/tuna-os/icefish/.github/workflows/build.yml@refs/heads/main`.

## Update size

What an installed system downloads to update, measured on 2026-12-26 from the
published images (#5241):

| Update | Image | Layered (published) | One layer per store path (model) |
|---|---|---|---|
| base 20261224 to 20261225 | 2010 MB | 286 MB | 92 MB |
| base 20261219 to 20261225 | 2010 MB | 286 MB | 92 MB |
| base 20261201 to 20261225 | 2010 MB | 286 MB | 97 MB |
| gnome 20261224 to 20261225 | 3696 MB | 734 MB | 120 MB |
| gnome 20261219 to 20261225 | 3696 MB | 734 MB | 120 MB |

Measure two tags again with
`python3 icefish/ci/update_delta.py <old-tag> <new-tag>`, for example
`base-20261224 base-20261225`. Use only dates that are over (UTC). Each publish
on the same day moves the dated tag to the new image, so figures taken from it
can change.

- The last column is not a nix2container build. It gzips each new or changed
  store path alone and adds the files outside the store (UKI, root files).
- A rebuild can change the bytes of a path and keep its name. That path is then
  downloaded again. From gnome 20261224 to 20261225, `bootc-1.17.5` and
  `X11-fonts` did this, about 13 MB of the 120 MB. A binary cache that hands a
  build the earlier output avoids it (#5241).
- It is a best case. An image has more than a thousand store paths, which is
  more layers than container tools accept, so a real build must group some.
- None of these updates brings a new glibc, so none includes a nixpkgs bump.
  These figures do not show the cost of one.

## CI binary cache

`build-icefish.yml` uses a free GitHub Actions-cache-backed `file://` Nix
substituter on its `packages`, `build`, and `update-signature` jobs (`eval`
only evaluates/formats and does not cache). This is a stopgap; the dedicated
binary cache in
[#5241](https://github.com/tuna-os/tunaOS/issues/5241) (Attic or Cachix) is
not deployed yet.

- **Restore and substituter.** Each job restores `$RUNNER_TEMP/nix-cache` before
  installing Nix, initializes `nix-cache-info` (`Priority: 30`) when missing,
  and configures `extra-substituters = file://$RUNNER_TEMP/nix-cache?trusted=true`
  plus `post-build-hook = icefish/ci/nix-cache-hook.sh`. Keys are scoped per job
  and flavor/package by the flake's inputs (`flake.lock`, `flake.nix`,
  `tunaos.toml`, `icefish/pkgs/**`, `icefish/patches/**`, `icefish/modules/**`,
  `icefish/tests/**`, `icefish/keys/**`, `installer-medium/**`, and the
  `build_scripts/` and `system_files/` inputs read by `flake.nix`), with
  per-job `restore-keys` only (no cross-job fallback).
- **Hook execution as `root`.** `nix-daemon` invokes
  [`ci/nix-cache-hook.sh`](ci/nix-cache-hook.sh) as `root` with a minimal
  environment (`RUNNER_TEMP` stripped and Nix omitted from `PATH`), so the hook
  adds Nix profile directories to `PATH`, discovers the `file://` directory from
  `nix.conf`, copies newly built paths with `nix copy --no-recursive --to ...?compression=zstd`
  (so dependencies that reference image outputs do not pull closures into the
  cache), runs `chmod -R a+rX` so the runner user can archive them, and exits `0`
  on cache errors.
- **Skip and size bounds.** The hook skips image, disk and archive outputs
  (`*-oci`, `*-nixos-bootc-image-*`, `*.tar`, `*.tar.*`, `*.tarball`, `*.tgz`,
  `*.tbz2`, `*.txz`, `*.tzst`, `*.iso`, `*.qcow2`, `*.raw`, `*.img`) and any
  output containing a file over 128 MiB. Only `refs/heads/main` prunes and saves
  caches (pull requests restore `main`'s entries without uploading PR-scoped
  caches). Before saving on
  `refs/heads/main` after a cache miss,
  [`ci/nix_cache_prune.py`](ci/nix_cache_prune.py) skips the upload unless new
  `.narinfo` entries were added and evicts oldest pre-existing entries (plus
  orphan `nar/` files) to cap each cached matrix-leg entry at 128 MiB
  (`DEFAULT_MAX_BYTES`). After `packages`, `build`, and `update-signature`
  finish on `refs/heads/main`, the `cleanup-nix-cache` job (`actions: write`)
  runs `nix_cache_prune.py gc-remote` to keep only the newest generation per
  matrix leg (`DEFAULT_KEEP_GENERATIONS = 1`) and delete older `icefish-nix-*`
  entries on `refs/heads/main`, keeping steady-state usage bounded within the
  repository's 10 GiB cache limit.

## Layout

| Path | Contents |
|---|---|
| [`../flake.nix`](../flake.nix) | The flake. It reads the flavors and the installer pins from [`tunaos.toml`](../tunaos.toml). |
| `modules/` | The NixOS modules: the TunaOS contract and one module for each desktop. |
| `pkgs/` | remora, uupd, tuna-desktop, fishermand, gnome-setup and the installer medium payload. |
| `tests/` | The two VM tests of each flavor, the boot loop and the update signature test. |
| `patches/` | The patch to nixos-bootc. |
| `ci/` | Workflow helpers: niri GPU test, publishing, update-delta measurement, and the Nix binary cache hook/pruner. |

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
