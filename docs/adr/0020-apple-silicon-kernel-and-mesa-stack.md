# ADR 0020: Apple Silicon kernel and Mesa stack

- Status: accepted, for the trial only (maintainer direction in
  [#6090](https://github.com/tuna-os/tunaos/issues/6090)). Asahi stays the default.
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

Option 3. Asahi stays the default for each `gnome-asahi` flavor. Aurora is a
candidate for M3 and later, not a replacement.

The trial has two slices, and neither is published:

1. **The overlay alone.** `.github/workflows/aurora-trial.yml` runs
   `build_scripts/overlay/asahi.sh` directly on `quay.io/fedora/fedora-bootc:45`,
   without a desktop, once with each stack. `ASAHI_STACK=aurora` selects Aurora.
2. **The `bonito:gnome-asahi` recipe on a Fedora 45 base**, in its own PR, after
   the first slice passes.

The recipe fits because it builds today
and Aurora serves Fedora packages. The Fedora 44 base does not fit: a trial there
would pin a kernel, Mesa and boot chain that get no more fixes, and its results
would not apply to the packages that Aurora ships now.

`bonito` itself stays on Fedora 44. FEDORA-BASE-POLICY.md decides when it moves,
and this trial does not start that move. The second slice:

- Uses `quay.io/fedora/fedora-bootc:45`, which has an arm64 image, for
  `bonito:gnome` and the overlay on top of it. This base change is for the trial
  build only and does not merge.
- Builds the recipe with the Asahi packages for Fedora 45 first. tunaOS has not
  built it on that base, and this separates Fedora 45 failures from Aurora
  failures. If this build needs more than small fixes, stop, and do the trial
  after `bonito` moves to Fedora 45. Do not go back to Aurora's Fedora 44 packages.

Both slices use the same switch, package source and verifier. The first slice:

- Adds an opt-in switch to the Fedora branch of `asahi.sh`. The default stays
  Asahi. It adds no flavor and pushes no tag.
- Installs Aurora's kernel, Mesa and boot chain together. An allowlist
  (`includepkgs`) keeps out the forks that the dependencies do not need.
- Pins one Fedora 45 snapshot (`testing-f45-*`), and checks the RPM key against
  the fingerprint `D6C974933C41AACE00AE3C4591B639B8C6A77AC1`.
- Gives `boot.bin` one owner.
- Teaches `verify-asahi-image.sh` Aurora's names as a separate profile. The Asahi
  checks stay as strict as they are.
- Adds the source to PACKAGE-SOURCING.md.

To go back, remove the switch and drop the trial base. No user has the image.

### What the first slice found in the packages

Read from the metadata and the packages of `testing-f45-20261224.2`:

- **One fork is required.** `kernel-aurora-core` requires `aurora-audio`, which
  requires `speakerguardd-v2`. That requires `pipewire-speaker-graph`, which only
  Aurora's `pipewire-libs` provides. The dependencies need no other fork of a
  Fedora package.
- **`boot.bin` after an image upgrade is open.** `update-aura` is the only owner
  in the trial image. In an image build it leaves Stage 2 to "the image builder".
  Its boot service only confirms a trial that a package transaction staged. A
  `bootc upgrade` runs no package transaction, so nothing shows that `boot.bin`
  follows it. Settle this before a trial on hardware, also because
  `aurora-kernel-install-repair.service` can run `kernel-install` at boot.
- **`/boot/dtb` must not be a directory.** `update-aura` refuses it. The Asahi
  path creates one, so the Aurora path removes it.

### The second slice

The `recipe` job of `aurora-trial.yml` builds `bonito:gnome-asahi` on the Fedora
45 base, once with each stack. Its first run is the pull request that adds it.
The result is **not run** until that run finishes. A boot on a Mac, a GNOME
session and GPU acceleration are **unproven**.

One more group of forks is required on a desktop base. Read from the metadata on
2026-12-25: Fedora 45 updates have `pipewire` `1.6.12-1.fc45`, Aurora has
`1.6.12-1.fc45.aurora2`, and each subpackage requires `pipewire-libs` at its
exact version-release. Aurora's `pipewire-libs` is required (above), so each
PipeWire subpackage that the desktop installed must come from Aurora too.
`install-aurora-stack.sh` adds the installed `pipewire*` names to `includepkgs`.
It adds no package that the image did not have, apart from the four in its list.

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
run. Fix this in
[bootc-installer-asahi](https://github.com/tuna-os/bootc-installer-asahi) and
move the pin before a trial on hardware. It affects the Asahi stack today.

### When to offer Aurora to users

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

- No published image and no flavor changes with this ADR. Aurora is a package
  source for the trial only.
- An image for users waits for the move of `bonito` to Fedora 45, also when the
  trial passes.
- The supported Macs stay as they are. Do not advertise M3 or later.
- EL10 stays on Hyperscale. Its kernel is 16 months old, and Aurora does not
  solve that. The gaps stay in #4259.

[copr-kernel]: https://download.copr.fedorainfracloud.org/results/@asahi/kernel/fedora-44-aarch64/
[copr-mesa]: https://download.copr.fedorainfracloud.org/results/@asahi/mesa/fedora-44-aarch64/
[hyperscale]: https://mirror.stream.centos.org/SIGs/10-stream/hyperscale/aarch64/packages-asahi/
[mrkcee]: https://download.opensuse.org/repositories/home:/mrkcee/openSUSE_Factory_ARM/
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
