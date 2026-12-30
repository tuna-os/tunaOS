# ADR 0020: Apple Silicon kernel and Mesa stack

- Status: accepted. The owner decided on 2026-12-24 that Aurora replaces Asahi.
- Date: 2026-12-24
- Issue: [#6090](https://github.com/tuna-os/tunaos/issues/6090)
- Related: [ASAHI-EL10-OBS-PROJECT.md](../ASAHI-EL10-OBS-PROJECT.md),
  [ASAHI-HARDWARE-TIERS.md](../ASAHI-HARDWARE-TIERS.md),
  [FEDORA-BASE-POLICY.md](../FEDORA-BASE-POLICY.md),
  [PACKAGE-SOURCING.md](../../PACKAGE-SOURCING.md),
  [#4259](https://github.com/tuna-os/tunaos/issues/4259)

## Context

The issue asks tunaOS to adopt the kernel and drivers of
[Aurora Silicon](https://github.com/aurora-silicon), to support more Macs.
`build_scripts/overlay/asahi.sh` and `build_scripts/ubuntu-kernel.sh` install
packages from Asahi Linux and its packagers today.

`tunaos.toml` defines `gnome-asahi` for five variants. `bonito` and `grouper`
build it. `yellowfin`, `albacore` and `skipjack` have it off, because their
GNOME 50 package tier has no aarch64 index. A different kernel does not change
that.

No tunaOS image has a proven boot on a real Mac, with either stack.

### Package sources, measured 2026-12-24

| Source | Used for | Kernel (build date) | Mesa |
|---|---|---|---|
| [COPR `@asahi/kernel`][copr-kernel], [`@asahi/mesa`][copr-mesa], Fedora 44 | `bonito` | 7.3.9 (2026-12-18) | 26.0.6 (2026-05-08) |
| [Hyperscale `packages-asahi`][hyperscale], EL10 | EL10 variants | 6.16.4 (2025-08-31) | none in this repository |
| [OBS `home:mrkcee`][mrkcee], openSUSE Factory | `sailfin` overlay branch, no flavor | 7.3.10 (2026-12-21) | none in this repository |
| [Aurora, Fedora 45 testing][aurora-f45] | nothing | 7.3.0-94 (2026-12-24) | 27.0.0-21 (2026-12-23) |
| [Aurora, Fedora 44 testing][aurora-f44], frozen | nothing | 7.3.0-87 (2026-12-22) | 27.0.0-13 (2026-12-20) |
| [Aurora, Ubuntu 26.04 testing][aurora-ubuntu] | nothing | 7.3.0-38 | 27.0.0 development snapshot |

The two Asahi COPRs also serve Fedora 45, with the same versions as Fedora 44.
The Ubuntu Asahi PPA that `grouper` uses was not measured. The OBS project
proposed for EL10 in ASAHI-EL10-OBS-PROJECT.md does not exist: its URL is a 404.

These numbers go stale. To read a kernel version again, get
`repodata/repomd.xml` from the source, then the `primary` file that it names.

### Hardware coverage

| Macs | [Asahi][asahi-docs] | [Aurora validation board][aurora-hv] |
|---|---|---|
| M1 | GPU in `linux-asahi`; installer: yes | Boot works on 4 of 11 models. GPU works on 4, partial on 1 |
| M2 | GPU in `linux-asahi`; installer: yes, except the Mac Pro (WIP) | Boot works on 2 of 12 models. GPU works on 1, partial on 1 |
| M3 | Installer: yes, except the 2025 Mac Studio. Display, WiFi and laptop keyboards and speakers in `linux-asahi`. GPU is WIP on M3, TBA on Pro, Max and Ultra | Boot works on 5 of 12 models. GPU works on 3, partial on 1 M3 Pro model (`j514s`), broken on 1 M3 Max model (`j516c`) |
| M4 | GPU and full display support TBA; installer: no | Boot works on 7 of 12 models. GPU works on 6, partial on 1 |
| M5 | GPU TBA; installer: no | Boot works on 7 of 14 models, partial on 1. GPU works on 7 |
| M6 | GPU TBA; installer: no | Boot works on 1 of 3 models. GPU works on 1 |

Models that the Aurora column does not count have no result on the board. It is
Aurora's own report, and tunaOS has not repeated any of it. It has no kernel pin
yet (`kernel: "TBD"`), so it counts no result as current.

On M3, Asahi already installs on every model but the Mac Studio. The main gap
there is the GPU. So Aurora's gain is the GPU on some M3 models, and M4 and later
as a whole. On M1 and M2, which are the Macs that tunaOS targets, Asahi already
has the GPU.

### What makes a swap hard

1. **The kernel and Mesa are one unit.** Aurora's
   [GPU driver][aurora-driver] names itself `aurora` to userspace.
   [Upstream Mesa][mesa-loader] has a descriptor for `asahi` only. Aurora's
   [Mesa][aurora-mesa] accepts both names. Thus Aurora's kernel needs Aurora's
   Mesa. Flatpak apps bring their own Mesa, so they need
   [`aurora-flatpak-gl`][fedora-aurora] too.
2. **The Fedora packages do not install on EL10.** `mesa-aurora-dri-drivers`
   needs `GLIBC_2.43`, and EL10 has glibc 2.39. Aurora has no EL10 or openSUSE
   repository. EL10 would need rebuilds that tunaOS maintains.
3. **The boot chain changes too.** `kernel-aurora-core` requires `aura`, which
   conflicts with `m1n1`, and Aurora's `update-m1n1` replacement. That package
   has its own services to try and commit a new `boot.bin`. tunaOS ships
   `asahi-bootbin-sync.service` for the same file. Two owners of `boot.bin` are
   a risk to the boot of the Mac.
4. **The repository replaces desktop packages.** It has `priority=1` and carries
   forks of `mutter`, `gnome-shell`, `pipewire`, `NetworkManager` and others.
5. **The verifier rejects it.** `scripts/verify-asahi-image.sh` wants `asahi` in
   the kernel version, `asahi.ko`, and `apple-dart.ko` and `macsmc.ko` as
   modules. Aurora ships `aurora.ko` and builds the last two into the kernel. It
   also has no `asahi-fwextract` and no `15-update-m1n1.install`.
6. **Aurora has frozen Fedora 44, the base of `bonito`.** Its
   [Fedora 45 page][aurora-freeze] says that nothing builds or publishes
   Fedora 44 any more. The last signed repository stays online, but it gets no
   more fixes, and that includes security fixes. The
   [channel record][aurora-channels] agrees: the last Fedora 44 deployment was on
   2026-12-22, and Fedora 45 was deployed on 2026-12-24. Aurora dropped
   Fedora 44 while `bonito` still uses it, and the same can happen with Fedora 45.
7. **There is no stable channel.** Aurora serves only `testing`. Its
   [README][fedora-aurora] says that a Stable feed, "when there is one, starts
   with Fedora 45", so Fedora 44 will not get one. Fedora 45 `testing` moves fast:
   the [releases page][aurora-releases] has 24 snapshots for 2026-12-23. RPMs and
   metadata are signed, and each snapshot is a GitHub release, so a pin is
   possible.

Some facts help. Aurora's kernel has 16K pages and
`CONFIG_EROFS_FS_BACKED_BY_FILE=y`, which our composefs images need. Its package
has 141 Apple device trees at the path that our scripts read, and `aura` and
`uboot-aurora` install their payloads at the Asahi paths also.

## Options

1. **Replace Asahi with Aurora everywhere.** This gives the widest hardware list.
   It has no packages for EL10 or openSUSE, and it moves M1 and M2 from a stack
   with a release history to a testing feed.
2. **Stay with Asahi only.** This costs nothing. M3 has no GPU, and M4 and later
   have no GPU and no installer, until Asahi adds them.
3. **Keep Asahi as the default and try Aurora on one variant.** This costs one
   more path in the overlay. It gives evidence before a commitment.

## Decision

On 2026-12-24 the owner decided: Aurora replaces Asahi, and Aurora must work on
every tunaOS image that supports Apple Silicon. This replaces the earlier choice
of option 3 (keep Asahi as the default). The facts above still apply. They are
now the work to do, not reasons to wait.

A variant moves to Aurora when its Aurora image builds and passes the verifier.
Until then it keeps its current stack, so that its nightly build does not stop.

| Variant | Base | Aurora packages (2026-12-24) | Work |
|---|---|---|---|
| `bonito` | Fedora 44 | Fedora 45 (Fedora 44 is frozen) | Build the `gnome-asahi` image on Fedora 45, or move `bonito` to it |
| `grouper` | Ubuntu 26.04 | Ubuntu 26.04 | Done in `ubuntu-kernel.sh`, built by `aurora-grouper.yml`. Not booted on a Mac |
| `stingray` | Ubuntu 26.10 | none for 26.10; the 26.04 packages install | Same path as `grouper`, see below. Not booted on a Mac |
| `yellowfin`, `albacore`, `skipjack` | EL10 | none | Rebuild the Aurora packages for EL10. GNOME on aarch64 is also missing |

Aurora also publishes for Arch Linux ARM and Debian. It has nothing for
openSUSE, Gentoo or Wolfi. No published flavor builds these families; [Other
bases](#other-bases) records what each needs.

The first step is the Fedora 45 overlay in `.github/workflows/aurora-trial.yml`.
It publishes nothing. The second is the `bonito:gnome-asahi` recipe on a Fedora
45 base.

### The bonito recipe

`tunaos.toml` gives each `-asahi` flavor of `bonito` its own `base_image`
(`fedora-bootc:45`) and `asahi_stack = "aurora"`. The published `bonito`
desktops are Fedora 44, so `just build` first builds the desktop on the Fedora 45
base under a local tag, then runs the overlay on it. That parent is never
published. x86 and every other `bonito` flavor stay on Fedora 44.

### Every desktop with an arm64 image

On 2026-12-25 the owner asked for Aurora on every desktop. `bonito` publishes
`gnome`, `cosmic`, `kde`, `niri` and `xfce` for arm64, so each has a
`<desktop>-asahi` flavor. The recipe is the same: only the parent differs.
The `recipe` job of `aurora-trial.yml` has one leg per desktop. Each leg runs the
verifier and that desktop's contract.

`grouper` publishes `gnome`, `kde` and `xfce` for arm64, and `stingray` the same
three. Each has a `<desktop>-asahi` flavor, built in full by
`Containerfile.ubuntu`, and `aurora-grouper.yml` has one leg for each.
`cosmic` and `niri` have no arm64 image on either base.

Aurora builds nothing for Ubuntu 26.10, which `stingray` is today. On 2026-12-25
an apt simulation on the 26.10 arm64 archive resolved the whole transaction of
`install-aurora-apt.sh` with release `testing-20261224.162`: each pinned Aurora
version was higher than Ubuntu's, or the only one. That rests on Ubuntu keeping
libraries that the 26.04 build names, such as `libonnxruntime1.23`. `stingray` is
a rolling base, so an Ubuntu upload can break its `-asahi` builds, and the fix is
then Aurora's to make.

This has costs. One job builds two images, and there are five such jobs.
`bonito:<desktop>-asahi` is one Fedora release ahead of `bonito:<desktop>`, so a
problem of a desktop on Fedora 45 reaches these images first. An installed
`gnome-asahi` Mac moves from Fedora 44 to 45 with its next upgrade.
Remove `base_image` when `bonito` moves to Fedora 45.

The `recipe` job of `aurora-trial.yml` runs these builds without publishing them.
The GNOME leg passed on 2026-12-24 (run 51591631576): the verifier gave 40 passed, 0
failed, 3 warnings, and the GNOME desktop contract passed.

The Aurora image has no `asahi-fwupdate` and no `asahi-diagnose`, which the
Asahi image has. `aurora-firmware-refresh` provides the first. It is not in the
list of allowed packages.

`update-aura`'s `%posttrans` leaves `/var/lib/update-aura/repair-pending` in an
image build. The install script removes it, so a fresh install does not run
`kernel-install add` on an ostree system.

The merge of the recipe makes the next scheduled Bonito build publish the Aurora
image. The list under "When to publish an Aurora image" is not met then, so a
maintainer must accept that before the merge.

One more group of forks is required on a desktop base. Read from the metadata on
2026-12-25: Fedora 45 updates have `pipewire` `1.6.12-1.fc45`, Aurora has
`1.6.12-1.fc45.aurora2`, and each subpackage requires `pipewire-libs` at its
exact version-release. Aurora's `pipewire-libs` is required (above), so each
PipeWire subpackage that the desktop installed must come from Aurora too.
`install-aurora-stack.sh` adds the installed `pipewire*` names to `includepkgs`.
It adds no package that the image did not have, apart from the four in its list.

### Other bases

Measured on 2026-12-25, from Aurora's package indexes and repositories, and by
installing the packages on each base image in an emulated arm64 container.
Aurora's distributions are [Fedora][fedora-aurora], [Arch Linux
ARM][alarm-aurora], [Debian testing][debian-aurora], NixOS, Ubuntu and Omarchy.

| Variant | Aurora source | State | Blocker, and the work |
|---|---|---|---|
| `marlin` (Arch) | `alarm-aurora` packages | `ASAHI_STACK=aurora` | Aurora builds its initramfs with mkinitcpio. `install-aurora-arch.sh` adds the dracut modules from Aurora's Fedora and Debian repositories. |
| `flounder-sid` | `debian-aurora` packages | `ASAHI_STACK=aurora` | Aurora builds on Debian testing. sid has libonnxruntime 1.32, and Aurora's PipeWire needs 1.23, so two libraries come from a testing snapshot. `flounder-sid` declares amd64 only, so it has no arm64 desktop to overlay: CI tests the bare sid base. Work: an arm64 `flounder-sid` desktop. |
| `bonito-rawhide` | the Fedora 45 packages | `ASAHI_STACK=aurora` | Aurora builds nothing for rawhide. The Fedora 45 packages install today; a rawhide soname change can stop that. It already has for one package: Aurora's PipeWire libcamera plugin needs `libcamera.so.0.7` and rawhide (Fedora 46) has 0.8, so the image has no libcamera camera support. |
| `wahoo` (ELN) | the Fedora 45 packages | `ASAHI_STACK=aurora` | As rawhide. ELN has no `tiny-dfr`, so the Touch Bar shows nothing. Aurora's PipeWire libcamera plugin needs `libcamera.so.0.7` and ELN has 0.8, so the image has no libcamera camera support. There is no Asahi path on ELN. |
| `flounder` (trixie) | none that installs | blocked | `mesa-vulkan-drivers` needs `libc6 >= 2.43` (trixie has 2.41), `libllvm21`, `libdisplay-info3` and a newer libdrm. Work: rebuild Mesa and those libraries for trixie, or leave trixie on Asahi. |
| `hummingbird` | the Fedora 45 packages do not solve | blocked | Its repositories have no `grubby` or `dtc` (`update-aura`, `kernel-aurora-core`), and no libdrm, Wayland, libglvnd or Vulkan loader for Mesa. The variant is also amd64 only. Work: an arm64 image, then those packages from Hummingbird or rebuilt. |
| `sailfin` (openSUSE Tumbleweed) | none | blocked | No openSUSE repository or recipe in the Aurora organization. The Fedora RPMs were not tried: they name Fedora packages such as `grubby`. Work: port the kernel, `aura`, `uboot-aurora`, `update-aura` and its tools, the firmware loader, Mesa, and the audio stack to openSUSE, for example on OBS. The EL10 import of the fedora-aurora specs in tunaos-packages is the model. It keeps the `home:mrkcee` Asahi path until then. |
| `guppy` (Gentoo) | none | blocked | No ebuilds. It has no Asahi path either: it needs an arm64 image and a binhost first, then ebuilds for the list above. |
| `wolffish` (Wolfi) | none | blocked | Wolfi ships no kernel; ours comes from `tunaos-packages/wolfi`, built for x86_64 by default, and the variant is amd64 only. Work: aarch64 recipes for the base, then for the list above. |

`.github/workflows/aurora-trial-families.yml` builds and verifies the `marlin`,
`bonito-rawhide` and `wahoo` desktop images, and an image of the bare Debian sid
base. Nothing is published,
and no boot on a Mac is proven. Each image gets the [boot.bin
updater](#bootbin-on-bootc). On Arch it uses `alarm-aurora`'s adapter, and takes
a kernel as Aurora's when its `pkgbase` is `linux-aurora`, because the release
says `ARCH`.

The Arch and Debian pins name releases of `alarm-aurora` and `debian-aurora`.
If Aurora deletes a pinned release, the build fails.

### Prerequisite: the boot sync service

`asahi-bootbin-sync`, at the ref that `install-bootbin-sync.sh` pins, runs
`update-m1n1 "$ESP/m1n1"`. That argument is a directory, but
[`update-m1n1`][update-m1n1] expects the path of the output file. A run of the
script at our pinned `asahi-scripts` ref, in a scratch directory, gave:

```
sha512sum: .../esp/m1n1: Is a directory
cp: -r not specified; omitting directory '.../esp/m1n1'
rc=1
```

`boot.bin` did not change. With `$ESP/m1n1/boot.bin` as the argument, the script
exits 0 and updates the file. The Fedora and EL10 packages of the script were not
run. It affects the Asahi stack today. Aurora images do not ship this service.

The failure path also copies `boot.bin.bak` over `boot.bin` in place, on every
boot. A power cut during that copy can leave a short file. A fix of the argument
alone would turn on a writer that has no version checks and never ran on a Mac.
Decide in
[bootc-installer-asahi](https://github.com/tuna-os/bootc-installer-asahi)
between a repair and removal.

### boot.bin on bootc

`update-aura` expects package hooks and one installed system. `bootc` runs no
hook on the machine and keeps the other deployments outside `/usr`. ostree also
writes a deployment number where `update-aura` reads a kernel release, so
`update-aura` alone refuses every run there.

`install-aurora-bootbin.sh` points the package's own `update-aura` at a small
front (`aurora_bootbin.py`). The front subclasses Aurora's updater, so Aurora's
checks, trial boot and atomic write stay as they are. On a bootc system the
front:

- reads every deployment, staged and rollback too;
- takes the kernel device trees from the booted deployment;
- keeps `boot.bin` when the deployments differ in DT ABI generation;
- keeps it when a deployment has a kernel that is not Aurora's, or lacks a
  kernel or device trees;
- never creates a `boot.bin`, and never replaces one that aura did not build;
- writes nothing under `/boot`.

**Where the deployments are** (bootc v1.17.7 source):

| | ostree backend | composefs backend |
|---|---|---|
| Detected by | `/run/ostree-booted` | `composefs=` or `composefs.digest=` on the command line |
| Deployments | `/sysroot/ostree/deploy/*/deploy/*` | `/sysroot/state/deploy/<sha512>`, each with `<sha512>.origin` |
| Booted | the `ostree=` argument | the mount source of `/`, which the command line must also name |
| Files of a deployment | the directory | the EROFS image `/sysroot/composefs/images/<sha512>` over `/sysroot/composefs/objects` |

On composefs the front mounts each image read-only for the run, the way the
initramfs does, and unmounts it at the end. It asks overlayfs for
`verity=require` unless the command line has `?`. It refuses when a state
directory is incomplete or has no image, when the staged deployment has no
directory, when `/` is not a composefs mount, and after a soft reboot.

**Trigger: each boot, after `aurora-stage2-commit`.** Only a deployment that
booted writes the boot chain, with its own updater, aura and U-Boot. A write at
shutdown would use a deployment that never ran, and a failure there is hard to
see. The cost: after `bootc upgrade`, the first boot of the new kernel uses the
old device trees. The new ones work from the next reboot, or from the second
where Stage 1 makes a trial boot.

**One `boot.bin` for two deployments.** Aurora's contract is the DT ABI
generation (`dtb-abi`): trees of one generation serve all kernels of that
generation. This is Aurora's statement, and tunaOS has not tested it. When an
upgrade raises the generation, the front keeps the old file until the older
deployment is gone (on ostree, `sudo ostree admin undeploy 1`, then a reboot; on
composefs, after the next upgrade replaces it). The new
kernel runs on the old trees until then, and Aurora does not promise that.

A trial commit checks this again: a deployment can be staged after the trial was
armed. The front then refuses the commit and keeps the previous file.

**What "booted" means.** The unit runs after `multi-user.target`. bootc counts
no boot tries on either backend, so that is the only signal of a good boot.

**Rollback.** The booted, older deployment writes the file again. If it holds an
older aura or U-Boot, Aurora's downgrade check keeps the newer file.

**Existing Asahi installs are refused.** Their `boot.bin` has no aura version,
so the front leaves it. They keep the Asahi m1n1, device trees and U-Boot, with
an Aurora kernel, and nothing shows that this boots. Do not move an installed
Asahi system to an Aurora image. Our installer
(`bootc-installer-asahi`) installs Asahi m1n1, so it cannot prepare a Mac for
these images yet.

**Ubuntu.** The front covers the Ubuntu `update-aura` package too, and the
tests run it. The `grouper` installer (`install-aurora-apt.sh`) calls
`install-aurora-bootbin.sh` after `apt-get install`.

**BuildStream images.** `ohio`, `brussels` and `tromso` install with
`bootc install to-disk --composefs-backend --bootloader systemd`. They do not
carry this front yet. `ohio` composes Stage 2 with its own
`aurora-update-boot`, which has none of these checks. To use this front an image
needs Aurora's `update-aura` files, `python3`, `findmnt`, `lsblk`, the device
trees in `/usr/lib/modules/<release>/dtb/`, and `aurora` in the kernel release.

Proven by `aurora-trial.yml` (job `updater`): the real updater of both packages,
against a scratch root and ESP, with both layouts. The mounts are faked there.

Proven once by hand on 2026-12-25, not in CI: a `bootc install to-disk
--composefs-backend --bootloader systemd` of a `fedora-bootc:43` test image
(bootc 1.17.1, ext4 with fs-verity) in an x86_64 VM, with a test device tree, a
test aura, the Fedora `update-aura` files and `dtc` from the host. The front
wrote `boot.bin` with a staged second deployment present, followed the booted
deployment after `bootc switch` and a reboot, kept the file when a state
directory was incomplete, and left no mount. After the switch Aurora's U-Boot
check kept the newer file, as the test U-Boot has no version banner;
`--allow-downgrade` wrote the old trees.

Unproven, and only a Mac can prove it: that the written file boots, the trial
boot in aura, the ESP mount, and the aarch64 boot chain. bootc's systemd-boot
install mounts the ESP at `/boot`, and Aurora's script mounts it a second time.
The ostree layout of a real install is also unproven.

The request to Aurora to read ostree itself is drafted in
[aurora-ostree-boot-bin.md](../upstream-drafts/aurora-ostree-boot-bin.md).
It has not been sent.

### Bootloader

The owner prefers systemd-boot. The Aura installer asks bootc for it, and bootc
installs it only with the composefs backend.

Measured on 2026-12-25 in the layers of the published images:
`grouper:gnome-asahi` has systemd-boot and composefs on. `bonito:gnome-asahi`
has a bootupd GRUB and shim payload, composefs off, and no systemd-boot.

The Fedora path of `overlay/asahi.sh` now runs `asahi/use-systemd-boot.sh`: it
adds `systemd-boot-unsigned`, removes the GRUB and shim payload, and turns
composefs on. The EL10 path does not change, and EL10 still has GRUB.

Not run: an installation and a boot of the new `bonito` image. A system that is
installed with GRUB keeps its GRUB, and bootupd has no more payload to update it.

### When to publish an Aurora image

All of these must be true:

- A trial image passes its verifier profile.
- It boots to a GNOME session with GPU acceleration on a real Mac, with a run id,
  under the rules in ASAHI-HARDWARE-TIERS.md.
- An upgrade and a rollback both boot, with the `boot.bin` that belongs to each.
- Our installer can prepare that Mac model.
- `bonito` is on a Fedora release that Aurora still publishes. Today that is
  Fedora 45 only.
- Aurora serves a Stable channel for that release, or a maintainer accepts the
  risk of `testing`. On Fedora 44 the first part cannot come true.

Then a maintainer decides if Aurora gets its own flavor for M3 and later. Stop
the trial if Asahi ships GPU support for M3 first, or if Aurora stops its
Fedora 45 repository before a newer one replaces it.

## Consequences

- No published image or package source changes with this text.
- The default stack changes variant by variant, when the Aurora image builds.
- M1 and M2 move from a stack with a release history to a `testing` feed.
- EL10 needs Aurora rebuilds that tunaOS maintains.
- Do not advertise M3 or later until an image boots on such a Mac.

[copr-kernel]: https://download.copr.fedorainfracloud.org/results/@asahi/kernel/fedora-44-aarch64/
[copr-mesa]: https://download.copr.fedorainfracloud.org/results/@asahi/mesa/fedora-44-aarch64/
[hyperscale]: https://mirror.stream.centos.org/SIGs/10-stream/hyperscale/aarch64/packages-asahi/
[mrkcee]: https://download.opensuse.org/repositories/home:/mrkcee/openSUSE_Factory_ARM/
[alarm-aurora]: https://github.com/aurora-silicon/alarm-aurora/tree/00206777b34c0f01a89a4387a1f2ff361f2238cd
[debian-aurora]: https://github.com/aurora-silicon/debian-aurora/tree/562e89ba90ebc12a91170ef137f6e2805895ff99
[aurora-f44]: https://aurorasilicon.org/fedora-aurora/44/testing/aarch64/repodata/repomd.xml
[aurora-f45]: https://aurorasilicon.org/fedora-aurora/45/testing/aarch64/repodata/repomd.xml
[aurora-freeze]: https://github.com/aurora-silicon/fedora-aurora/blob/391da3c6b50b782e6723b56c4a472ec1c9d6a976/docs/fedora45-testing.md
[aurora-channels]: https://aurorasilicon.org/fedora-aurora/channels.json
[aurora-releases]: https://github.com/aurora-silicon/fedora-aurora/releases
[aurora-ubuntu]: https://aurorasilicon.org/ubuntu-aurora/testing/dists/aurora/InRelease
[asahi-docs]: https://github.com/AsahiLinux/docs/tree/91f1406b16b0cd0d2ff9c08d9f3cabc041b33e47/docs/platform/feature-support
[aurora-hv]: https://github.com/aurora-silicon/hardware-validation/tree/610bfaf9d45bc678c8beaa98d2ae5e3b7801b083
[aurora-driver]: https://github.com/aurora-silicon/linux/blob/ecd83d78d58a70bf88fe002b3defbcd6675d9f55/drivers/gpu/drm/asahi/driver.rs#L102-L108
[aurora-mesa]: https://github.com/aurora-silicon/mesa/blob/6e98bc6c8765cdc25fcf0a51d140827123203449/src/gallium/auxiliary/target-helpers/drm_helper.h
[mesa-loader]: https://gitlab.freedesktop.org/mesa/mesa/-/blob/e45853481c82da41afa81bc69d3c4e22e53b3937/src/gallium/auxiliary/target-helpers/drm_helper.h#L344-362
[fedora-aurora]: https://github.com/aurora-silicon/fedora-aurora/tree/391da3c6b50b782e6723b56c4a472ec1c9d6a976
[update-m1n1]: https://github.com/AsahiLinux/asahi-scripts/blob/b6f72e6c03550a6dab391cd7bc1bcb854fc5bacb/update-m1n1
