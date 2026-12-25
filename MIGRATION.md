# Migration Guide — Moving to tunaOS

This guide helps you migrate to tunaOS from Windows or other Linux distributions.

## Adoption reports after an image update

Images with [RFC 012](docs/rfc/rfc012-private-adoption-metrics.md) enable one anonymous report per UTC week by default. The payload contains the image variant, flavor, architecture and age bucket. It has no device identifier. See the [public notice](https://tunaos.org/docs/adoption-metrics) for privacy limits and counts.

To opt out before the first boot of an updated image, set this persistent file on your installed system:

```bash
sudo install -d -m 0755 /etc/tunaos/countme
sudo touch /etc/tunaos/countme/disabled
```

After the update, `sudo tunaos-countme disable` also masks the timer and service. Use `sudo tunaos-countme status` to check the choice. Image updates and switches preserve the file, masks and weekly state. These controls affect reports from TunaOS. Metrics for upstream distributions have separate controls.

## Apple Silicon: `grouper:gnome-asahi` moves to Aurora Silicon

An update from an Asahi image of `grouper:gnome-asahi` to an Aurora one replaces the kernel, Mesa, the audio stack and the boot chain ([ADR 0020](docs/adr/0020-apple-silicon-kernel-and-mesa-stack.md)).

- No Mac has booted this image. The update is **unproven**.
- The update does not write a new `boot.bin`. The Mac keeps the Asahi one, with its old device trees. Whether the Aurora kernel boots with it is **unproven**.
- Flatpak apps bring their own Mesa, and the image does not add Aurora's Mesa to them. GPU acceleration in Flatpak apps is **unproven**.

Do not update a Mac that you depend on. If an updated Mac still starts, `sudo bootc rollback` and a restart return to the previous image.

## Overview

tunaOS is a collection of bootc-based Atomic desktop operating system images. It uses `bootc` for image-based updates and `rpm-ostree` for package layering (Yellowfin/Albacore variants) or native bootc tooling (Bonito/Skipjack).

⚠️ **Always back up your data before migrating.** Migration is a rebase operation — it changes your OS image. While reversible, data loss is possible if steps are incorrect.

---

## From Fedora Silverblue / Kinoite / Sericea

Fedora Atomic desktops use rpm-ostree natively. Migration to a tunaOS variant is a rebase operation. Yellowfin and Albacore are AlmaLinux-based; Skipjack is CentOS Stream 10; Bonito is Fedora 44 (see [ROADMAP.md](ROADMAP.md) for variant details).

### Step 1: Identify your target variant

| Current | Target tunaOS Variant | Base |
|---------|----------------------|------|
| Fedora Silverblue (GNOME) | Yellowfin GNOME | AlmaLinux Kitten 10 |
| Fedora Kinoite (KDE) | Yellowfin KDE | AlmaLinux Kitten 10 |
| Fedora Sericea (Sway) | Albacore COSMIC or Niri | AlmaLinux 10 |

### Step 2: Rebase

```bash
# Check current deployment
rpm-ostree status

# Rebase to tunaOS (example: Yellowfin GNOME)
sudo rpm-ostree rebase ostree-unverified-registry:ghcr.io/tuna-os/yellowfin:gnome

# Reboot into tunaOS
sudo systemctl reboot
```

### Step 3: Verify

```bash
# Confirm the new deployment
rpm-ostree status

# Check bootc status (if bootc-enabled variant)
bootc status
```

### Rollback

If something goes wrong:

```bash
# Rollback to previous deployment
sudo rpm-ostree rollback
sudo systemctl reboot
```

---

## From Universal Blue (Bluefin, Aurora, Bazzite)

Universal Blue images are Fedora-based. Migration to an EL-based tunaOS variant (Yellowfin/Albacore/Skipjack) is a rebase, but note:

- **Package layering differences**: Some layered packages may not be available in AlmaLinux repositories or may have different names.
- **Container tooling**: tunaOS uses `podman` and `docker` via the same container tools. `distrobox` is compatible.

### Migration Steps

```bash
# 1. List layered packages (save for reference)
rpm-ostree status | grep LayeredPackages

# 2. Rebase to tunaOS
sudo rpm-ostree rebase ostree-unverified-registry:ghcr.io/tuna-os/yellowfin:gnome

# 3. Reboot
sudo systemctl reboot

# 4. Re-apply layered packages as needed
# Note: package names may differ between Fedora and AlmaLinux
sudo rpm-ostree install <pkg1> <pkg2> ...
```

### From Bluefin (GNOME)

Bluefin users should target **Yellowfin GNOME** — the closest equivalent.

```bash
sudo rpm-ostree rebase ostree-unverified-registry:ghcr.io/tuna-os/yellowfin:gnome
```

### From Aurora (KDE)

Aurora users should target **Yellowfin KDE**.

```bash
sudo rpm-ostree rebase ostree-unverified-registry:ghcr.io/tuna-os/yellowfin:kde
```

### From Bazzite (gaming)

Bazzite users: note that tunaOS does not ship gaming-specific kernel tweaks or Steam pre-installed. You can layer these post-migration:

```bash
sudo rpm-ostree install steam-devices mangohud gamemode
```

---

## From Fedora Workstation (Traditional)

Fedora Workstation is a traditional (non-Atomic) distribution. Direct migration is not supported. Options:

1. **Fresh install**: Use a tunaOS ISO to install directly
2. **Container-based transition**: Export data, install tunaOS, restore from backup

Direct rebase from traditional Fedora to an Atomic image is not supported by rpm-ostree.

---

## From RHEL / CentOS / AlmaLinux (Traditional)

Traditional Enterprise Linux installations cannot be directly rebased to an Atomic image.

### Option 1: Fresh Install

Use a tunaOS ISO to perform a fresh installation.

### Option 2: Convert to bootc (Advanced)

If your system supports it, you can convert a traditional EL system to bootc. This is advanced and not recommended for production without testing.

```bash
# This is theoretical — verify with tunaOS documentation for current procedure
bootc switch ghcr.io/tuna-os/yellowfin:gnome
```

---

## From Other Atomic Desktops

### openSUSE MicroOS

MicroOS uses transactional-update, not rpm-ostree. Direct migration is not supported. Use a fresh install.

### Vanilla OS

Vanilla OS 2 (Orchid) uses ABRoot, not rpm-ostree. Direct migration is not supported.

### Endless OS

Endless OS uses OSTree but with a different deployment model. Migration is not tested or supported.

---

## From Windows (wootc)

If you are now running Windows (Windows 10 or 11), you can migrate to TunaOS directly using **[wootc](https://github.com/tuna-os/wootc)** without needing to burn a USB flash drive or repartition your drive in advance.

wootc is a Windows installer application for TunaOS:
- **No USB stick required**: Runs directly within Windows and prepares a bootable environment.
- **Safe alongside Windows**: Installs to a loop root disk (`root.disk`) on your existing drive while keeping Windows intact in the UEFI boot menu. A BitLocker-encrypted disk is not yet a supported path — that work is tracked as wootc#223 and is Q4 scope in [ROADMAP.md](ROADMAP.md) — so suspend BitLocker or back up your recovery key before you start.
- **Migration assistance**: Can import Wi-Fi networks, wallpaper, browser profiles, keyboard layouts, WSL configurations, and user documents.
- **Full TunaOS catalog**: Choose from GNOME, KDE Plasma, COSMIC, Niri, or XFCE editions across supported TunaOS bases.
- **Honest rollback / uninstall**: Uninstall cleanly from Windows Settings / Add or Remove Programs, leaving no residual partition state.

### Getting Started with wootc

1. Download the latest installer from the [wootc releases page](https://github.com/tuna-os/wootc/releases) (e.g. `tunaos-installer.exe`).
2. Run the installer in Windows with administrator privileges.
3. Select your desired TunaOS desktop environment and variant, configure username and password, and allocate disk space.
4. Reboot your system and select TunaOS from the boot menu to complete setup.

For detailed instructions, refer to the [wootc Getting Started Guide](https://github.com/tuna-os/wootc/blob/main/docs/getting-started.md).

---

## Post-Migration Checklist

After migrating to tunaOS, verify:

- [ ] Desktop environment starts correctly
- [ ] Network connectivity works
- [ ] Display / GPU drivers functional
- [ ] Audio working
- [ ] Flatpak applications run (Flathub is pre-configured)
- [ ] `bootc status` shows correct image
- [ ] Container workloads work (`podman run hello-world`)

### Enabling Flathub

tunaOS ships with Flathub pre-configured. If you need to re-add it:

```bash
flatpak remote-add --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
```

---

## Image changes that affect existing installs

### `bonito:gnome-asahi` moves to Aurora Silicon and Fedora 45 (Apple Silicon)

The image now takes its kernel, Mesa and boot files from
[Aurora Silicon](https://github.com/aurora-silicon), not from Asahi Linux
([ADR 0020](docs/adr/0020-apple-silicon-kernel-and-mesa-stack.md)). No Mac has
booted this image yet.

After `bootc upgrade`:

- The system is Fedora 45, not Fedora 44.
- **`boot.bin` on the EFI partition does not change.** The new kernel starts
  with the `m1n1`, U-Boot and device trees that the Mac already has. Whether it
  boots that way is unproven.
- `asahi-fwupdate` and `asahi-diagnose` are no longer in the image.
- `asahi-bootbin-sync.service` is no longer in the image. See the next section
  for what writes `boot.bin` now.
- If the Mac does not boot, pick the previous entry in the boot menu, then run
  `sudo bootc rollback`.

If you depend on this Mac, do not upgrade it. To stay on the Asahi image, stop
automatic updates before the change reaches you, or switch to a digest of the
current image with `sudo bootc switch ghcr.io/tuna-os/bonito@sha256:<digest>`.
`sudo bootc status` shows the digest that you run.

### Aurora Silicon images write `boot.bin` at boot (Apple Silicon)

This applies to every `-asahi` image of `bonito`, `grouper` and `stingray`.

**Do not move an installed Asahi system to an Aurora image.** The updater
leaves an Asahi `boot.bin` as it is, so an Aurora kernel would start with the
Asahi boot chain. Nothing shows that this works. If you did it, run
`sudo bootc rollback`.

On a Mac that the Aurora installer prepared, after `bootc upgrade`:

- The first boot runs the new kernel with the old device trees. The boot then
  writes the new `boot.bin`, and the next reboot uses it. The previous file is
  `m1n1/boot.bin.old` or `boot.bin.prev` on the EFI partition.
- If the update raises the device tree generation, `boot.bin` stays. The journal
  of `aurora-stage2-commit.service` says so. Remove the old deployment with
  `sudo ostree admin undeploy 1`, then reboot.
- `bootc rollback` keeps a newer aura and U-Boot.

### GNOME images no longer bundle shell extensions (all GNOME variants)

The GNOME images used to carry these extensions in `/usr/share`: AppIndicator,
Blur my Shell, Caffeine, Dash to Dock, Gradia, GSConnect, Logo Menu and Search
Light. They also carried the GNOME Classic session. None of these are in the
image now.

After `bootc upgrade`:

- The extensions you had turned on go away, and GNOME stops loading them.
  Your settings for them stay in dconf.
- You cannot log in to GNOME Classic. Log in to the standard GNOME session.
- To get an extension back, install it from Extension Manager
  (`com.mattjakeman.ExtensionManager`). New installs get it as a Flatpak.
  On an existing install, run
  `flatpak install flathub com.mattjakeman.ExtensionManager`.

### Every Niri image runs Dux Modular Shell (marlin, sailfin, icefish)

`marlin:niri`, `sailfin:niri` and `icefish:niri` used waybar, fuzzel and a separate notification daemon. They now run Dux Modular Shell (DMS, formerly DankMaterialShell), as the other Niri images do. DMS draws the bar, the launcher, the notifications, the lock screen and the wallpaper. The images no longer include waybar, fuzzel, swaync, swaylock, swayidle and swaybg.

The new `/etc/niri/config.kdl` applies after the update, unless you changed that file. `~/.config/niri/config.kdl` always comes first, and an update does not change it. If your copy starts waybar or swaybg, or has keys for fuzzel or swaylock, take the DMS lines from the new default:

```bash
diff -u ~/.config/niri/config.kdl /etc/niri/config.kdl
```

To keep your own bar, turn DMS off with `systemctl --user mask dms.service` and install the bar yourself.

### tunaOS removes `alarm` on Arch ARM (marlin, arm64)

The stock rootfs of Arch Linux ARM ships an `alarm` account at UID 1000, and
marlin's arm64 images carried it. These images no longer hold that account, so
a live ISO can place its own user at UID 1000.

After `bootc upgrade`:

- If you never edited `/etc/passwd`, the account goes away with the upgrade.
  Nothing else changes.
- If you added or edited a user, your `/etc/passwd` counts as local
  configuration and `alarm` stays. Run `userdel alarm` by hand to free the UID.
- Files under `/var/home/alarm` survive either way. Once the account goes, they
  show a bare UID and no name.

Nobody should log in as `alarm` on a tunaOS system. It is an artifact of the
base image, and `build-archlinuxarm-base.yml` keeps it for the base alone.

### marlin's arm64 images carry a kernel again (marlin, arm64)

Every marlin `linux-arm64` image published before this change holds no kernel.
Arch Linux ARM ships the kernel as `/boot/Image` alone, and the bootc layout
step cleared `/boot` without a copy in `/usr/lib/modules/<kver>/vmlinuz`, which
is where bootc reads it.

A `bootc upgrade` onto one of those images stages a deployment that cannot
boot. Only arm64 marlin is affected; x86_64 marlin and every other variant
always carried the kernel.

- **On a system that still boots:** upgrade to an image built after this
  change. No other action is needed.
- **On a system that stopped booting after an upgrade:** pick the previous
  entry in the boot menu, then run `sudo bootc rollback` to make it the
  default. Upgrade again once a newer image is available.

To confirm an image before you deploy it, check that the path exists:

```bash
sudo bootc image copy-to-storage
podman run --rm ghcr.io/tuna-os/marlin:gnome ls /usr/lib/modules/*/vmlinuz
```

---

## Known Limitations

1. **NVIDIA drivers**: nvidia variant recommended for NVIDIA hardware. See [ROADMAP.md](ROADMAP.md) for available variants and flavors.
2. **Secure Boot**: NVIDIA flavors need manual enrollment of the MOK key on first boot after migration; community bases don't support Secure Boot at all — see [docs/SECURE-BOOT.md](docs/SECURE-BOOT.md).
3. **Dual boot**: Not recommended or tested with tunaOS Atomic images.
4. **Fingerprint readers**: May need additional driver configuration.

---

## Getting Help

- **Issues**: [github.com/tuna-os/tunaOS/issues](https://github.com/tuna-os/tunaOS/issues)
- **Discussions**: [github.com/tuna-os/tunaOS/discussions](https://github.com/tuna-os/tunaOS/discussions)
- See [CONTRIBUTING.md](CONTRIBUTING.md) for development contributions.

---

*For variant-specific details, see [ROADMAP.md](ROADMAP.md) and the build/installation guides at [tunaos.org](https://tunaos.org).*
