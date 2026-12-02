# ❄️ Icefish

**TunaOS on NixOS.** Icefish builds each TunaOS desktop from a Nix flake as a
sealed [bootc](https://bootc.dev) image on bootc's
[composefs backend](https://bootc.dev/bootc/bootc-composefs.html), using
[nixos-bootc](https://github.com/yeetypete/nixos-bootc).

> [!WARNING]
> **Experimental.** The composefs backend has no automatic rollback (boot
> counting) yet, and there is no installer ISO. Use Icefish in a VM or on a
> machine you can reinstall. Tracking: [tuna-os/tunaOS#5246](https://github.com/tuna-os/tunaOS/issues/5246).

| Image | Desktop |
|---|---|
| `ghcr.io/tuna-os/icefish:base` | none |
| `ghcr.io/tuna-os/icefish:gnome` | GNOME (GDM) |
| `ghcr.io/tuna-os/icefish:kde` | KDE Plasma 6 (SDDM, Wayland) |
| `ghcr.io/tuna-os/icefish:cosmic` | COSMIC (cosmic-greeter) |
| `ghcr.io/tuna-os/icefish:niri` | niri (greetd + regreet) |
| `ghcr.io/tuna-os/icefish:xfce` | XFCE, Wayland session (LightDM) |

Images are x86_64 only. Each tag is pushed and signed only after CI has
installed that exact image on a blank disk in a VM, booted it, reached the
desktop session, and cold-booted it again to check that `/home`, `/etc`,
users and the machine ID persist.

**niri:** the session starts in the VM test, but niri does not draw without a
GPU render node (it skips software renderers), so its desktop is unproven in
CI. The other four desktops are shown below, from the VM test.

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
- Apps come from Flatpak (Flathub is configured), containers (podman,
  distrobox) and Homebrew (`programs.nix-ld` provides the FHS loader).
- To change the system, change this flake and build your own image.

## How it differs from the other TunaOS bases

Other bases are built in [tuna-os/tunaOS](https://github.com/tuna-os/tunaOS)
from Containerfiles and shared build scripts. Icefish shares none of that
pipeline: the system is in `/nix/store`, not FHS `/usr`, and there is no
package manager in the image. The TunaOS contract (branding,
`image-info.json`, remora, uupd, Flatpak) is in
[`modules/icefish-base.nix`](modules/icefish-base.nix), and the pins for remora
and uupd match tunaOS's.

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

```sh
nix build .#gnome-image                              # OCI layout in ./result
nix build -L .#checks.x86_64-linux.gnome-install-boot  # install + boot VM test (needs KVM)
skopeo copy oci:result:latest containers-storage:localhost/icefish:gnome
```

## Verify

```sh
cosign verify ghcr.io/tuna-os/icefish:gnome \
  --certificate-identity-regexp 'https://github.com/tuna-os/icefish/.github/workflows/build.yml@refs/heads/main' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

## License

MIT. Built on [nixos-bootc](https://github.com/yeetypete/nixos-bootc) (MIT).
`vendor/verify-desktop-experience.sh` is from tuna-os/tunaOS.
