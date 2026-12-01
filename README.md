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
installed that exact image on a blank disk in a VM, booted it, and reached
the desktop session.

## How it differs from NixOS

- The image is **sealed**. `nixos-rebuild` and the Nix daemon are off. You
  update with `bootc upgrade` (uupd runs it on a timer), and switch images
  with `bootc switch`.
- The root is a transient overlay of the image. **Only `/var` persists**.
  `/etc` is rebuilt on every boot, and changes there are lost.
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

From a Linux machine with podman, onto a disk you want to **erase**:

```sh
sudo podman run --rm --privileged --pid=host \
  -v /dev:/dev -v /var/lib/containers:/var/lib/containers \
  --security-opt label=type:unconfined_t \
  ghcr.io/tuna-os/icefish:gnome \
  bootc install to-disk --composefs-backend --filesystem ext4 \
    --bootloader systemd --wipe /dev/sdX
```

Then create a user. There is no first-boot setup yet; use the TTY as root
(no password is set, so set one first from the install host or add users in
your own flake).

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
