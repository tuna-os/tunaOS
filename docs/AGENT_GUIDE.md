# TunaOS Agent Guide

The authoritative reference for AI agents and contributors who work on the TunaOS repository.

---

## What This Project Is

TunaOS is an **image factory**. It produces bootable OCI container images, and each one is a complete, immutable desktop Linux operating system. The output is `base OS × desktop × kernel × drivers = image`. A build matrix assembles it, and bootc delivers it.

See [`VISION.md`](VISION.md) for the project philosophy.

---

## Architecture (post-refactor July 2026)

### The Manifest System

**Desktop profiles** are `[desktops.<name>]` tables in `tunaos.toml`. A profile
holds the packages for each package manager, COPRs and PPAs, version locks and
`after_install` hooks. A per-distro profile such as `kde-arch` (pacman bases) or
`kde-debian` (Debian, not Ubuntu) replaces the generic `kde` profile on that base.

`python3 scripts/config.py generate` writes each profile to
`manifests/desktops/<name>.yaml`. Git ignores these files.
Edit `tunaos.toml`, not the YAML.

The generic installer `build_scripts/desktop/install-desktop.sh` reads the generated manifest and installs the desktop. One script, all desktops, all OS families.

### Key Scripts

| Script | Purpose |
|--------|---------|
| `scripts/resolve-flavor.sh` | Routes flavor → Containerfile, target, parent, flags |
| `scripts/resolve-image.sh` | Resolves image refs (base, common, brew, akmods) |
| `scripts/build-image-inner.sh` | The build engine (env-var driven, replaces old Justfile monolith) |
| `build_scripts/desktop/install-desktop.sh` | Generic manifest-driven DE installer |
| `build_scripts/lib.sh` | Shared library (OS detection, pkg abstraction, retry logic) |

### Containerfiles

| File | Purpose |
|------|---------|
| `Containerfile.el10` | EL10 (dnf) build — base stage + all DE stages (yellowfin, albacore, skipjack, bonito, bonito-rawhide) |
| `Containerfile.ubuntu` | Ubuntu bootcification (grouper, stingray, gurnard) |
| `Containerfile.debian` | Debian bootcification (flounder, flounder-sid) |
| `Containerfile.arch` | Arch Linux bootcification (marlin) |
| `Containerfile.gentoo` | Gentoo (source-based) bootcification (guppy) |
| `Containerfile.wolfi` | Wolfi bootcification (wolffish); boot stack from tunaos-packages `wolfi/` |
| `Containerfile.opensuse` | openSUSE bootcification (sailfin) |
| `Containerfile.overlay` | HWE/nvidia/cachyos layer (parameterized by `OVERLAY_TYPE`) |
| `Containerfile.custom` | User overlay build workflow (RFC #646) |
| `Containerfile.final` | Rechunk relabeling (pass 3) |

### Flavor Resolution

All flavors route through `scripts/resolve-flavor.sh`:

```bash
$ ./scripts/resolve-flavor.sh yellowfin gnome-hwe
CONTAINERFILE="Containerfile.overlay"
DESKTOP_FLAVOR="desktop"
ENABLE_HWE="1"
ENABLE_NVIDIA="0"
OVERLAY_TYPE="hwe"
PARENT_FLAVOR="gnome"
```

### Build Stages (CI DAG)

```
Stage 1: base
Stage 2: gnome, kde, niri, cosmic, xfce, base-hwe, base-nvidia  (parallel)
Stage 3: gnome-hwe, kde-hwe, gnome-nvidia, kde-nvidia, etc.     (parallel)
Stage 4: gnome-nvidia-hwe                                        (depends on stage 3)
```

Defined in `tunaos.toml`. The workflow is `build-variant.yml` → `reusable-build-image.yml`.

---

## Variants

| Variant | Fish | Base | Pkg Mgr | Status |
|---------|------|------|---------|--------|
| `yellowfin` | 🐠 | AlmaLinux Kitten 10 | dnf | Mature |
| `albacore` | 🐟 | AlmaLinux 10 | dnf | Mature |
| `skipjack` | 🍣 | CentOS Stream 10 | dnf | Beta |
| `bonito` | 🎣 | Fedora 44 | dnf | Beta |
| `wahoo` | 🎏 | Fedora ELN (EL11 preview, rolling) | dnf | Experimental |
| `bonito-rawhide` | 🐉 | Fedora Rawhide (rolling) | dnf | Beta |
| `hummingbird` | 🐦 | Fedora Hummingbird (hardened rolling Rawhide) | dnf | Experimental |
| `sailfin` | ⛵ | openSUSE Tumbleweed (rolling) | zypper | Beta |
| `guppy` | 🌈 | Gentoo Linux (source-based) | portage | Beta |
| `wolffish` | 🐺 | Wolfi (Chainguard, rolling, glibc) | apk | Experimental, dispatch-only; base, gnome and tuna (#5345) |
| `gurnard` | 🤖 | Ubuntu 24.04 Noble | apt | Experimental |
| `grouper` | 🪸 | Ubuntu 26.04 | apt | Beta |
| `stingray` | 🐟 | Ubuntu interim (non-LTS, `ubuntu:rolling`) | apt | Experimental, dispatch-only |
| `marlin` | 🚀 | Arch Linux (rolling), CachyOS kernel overlay | pacman | Beta |
| `flounder` | 🐡 | Debian 13 Trixie (stable) | apt | Beta |
| `flounder-sid` | ☢️ | Debian Sid (unstable, rolling) | apt | Beta |
| `redfin` | 🔒 | RHEL 10 | dnf | Local-build only |

Wahoo, Hummingbird, Gurnard and Wolffish are experimental entries. A configured
build does not promise every flavor, and it does not promise a publication. Redfin
is not in `.github/build-config.yml`: its EULA and the credentials that Red Hat
needs make it local-build only. See [`rhel-setup.md`](rhel-setup.md).

---

## Setup

```bash
brew install podman
git clone https://github.com/tuna-os/tunaOS.git && cd tunaOS
python3 scripts/lint_tools.py install --bin-dir "$HOME/.local/bin"
export PATH="$HOME/.local/bin:$PATH"
just setup
just fix && just check   # validate everything
just --list              # see all commands
```

## Building

```bash
just build yellowfin gnome     # single flavor (~25 min warm cache)
just build yellowfin all       # all flavors for a variant
just build yellowfin kde linux/amd64  # specific platform
```

## Pre-Commit (mandatory)

```bash
just fix && just check
```

See [`LINTING.md`](LINTING.md) for the pinned source, checksum and gate policy.

## Testing

Test the absence of a command with an isolated PATH and an absolute shell path. The host can already have that command.

```bash
just test          # bats + pytest
just test-bats     # shell script tests only
just verify-disk image.qcow2   # QEMU boot gate
```

### Testing an ISO: dev media vs published media

`scripts/iso-e2e.sh` has two families of mode and they do not cover the same
artifacts.

| mode | reaches the guest via | works on |
|---|---|---|
| `--luks`, `--ssh-only`, `--kickstart`, `--app-launch` | SSH | **dev ISOs only** |
| `--published` | QEMU monitor (`sendkey` + `screendump` + OCR) | **any ISO, including published** |
| `--qualification plain\|encrypted --manifest FILE` | QEMU monitor + serial console; no guest network device | **offline qualification candidates** |

Production images ship sshd disabled (`40-services.sh` turns it off unless
`ENABLE_SSHD=1`), so every SSH-based mode fails on media a user can download
— `--luks` dies at `ERROR: SSH not available`. For years that meant the LUKS
gate, the smoke checks and the installer GUI checks only ever ran against dev
ISOs. A published ISO could regress in any of those ways, and nobody saw it.

Use `--published` to check an artifact as shipped. `download.tunaos.org` has no
ISOs: build one from the GHCR image with the same engine iso.tunaos.org uses
(tacklebox `cmd/purebuild`):

```bash
purebuild --image tuna-os/<variant>:<flavor> --platform linux/amd64 --out <file>.iso
sudo -E ./scripts/iso-e2e.sh ./<file>.iso --published --output out --memory 4096
```

Two things it deliberately does not do, both learned the hard way:

- It judges readiness by **pixels, not the serial marker**. Production media
  need not ship `tunaos-live-ready.service`. A wait for a marker that never
  arrives burns the whole `--timeout` and reads as a hang.
- It does not treat *any* non-blank frame as ready. A GRUB menu is non-blank,
  so the harness once declared success at the bootloader and drove `sendkey`
  into a machine that was still booting. A black screen between GRUB and the
  compositor holds no bootloader text, so the first fix for that declared
  success at a black screen. Readiness now needs non-blank **and**
  not-bootloader, bounded by `TUNAOS_PUBLISHED_BOOT_SETTLE`.

The harness names the image from the ISO FILENAME (`<variant>-<flavor>-…`).
Keep that shape when you rename a download. Otherwise the harness probes
`ghcr.io/tuna-os/published:marlin` and fails for a reason that has nothing to
do with the ISO.

Strict qualification is intentionally separate from `--published`. Run both
profiles into fresh output directories:

```bash
sudo -E ./scripts/iso-e2e.sh ./yellowfin-gnome.iso \
  --qualification plain --manifest experience-manifest.json \
  --output out/plain --memory 8192 --cpus 4
sudo -E ./scripts/iso-e2e.sh ./yellowfin-gnome.iso \
  --qualification encrypted --manifest experience-manifest.json \
  --output out/encrypted --memory 8192 --cpus 4
python3 scripts/verify-experience-manifest.py experience-manifest.json \
  --result out/plain/qualification-result.json \
  --result out/encrypted/qualification-result.json \
  --write-receipt out/qualification-receipt.json
```

The mode refuses `FISHERMAN_OVERRIDE` and `TBOX_E2E_IMAGE`.
It gives the live guest one new target disk and no NIC or vsock.
It checks all six screens in order and needs the manifest's
`hardware_scope` to match the selected QEMU accelerator.
It also checks the encryption state on the stopped disk.
An encrypted profile must store its deployment root inside the unlocked LUKS volume.
An unrelated encrypted partition does not meet this rule.

The installed boot has no ISO attached. Its serial contract marker must report
the manifest's exact `source_image_digest`. Each result is bound to the
validated ISO digest and the SHA-256 digest of the manifest used in that run. Receipt artifacts contain JSON, logs, and screenshots only. Never
upload the input ISO, `*.qcow2`, or UEFI variable files.

---

## Adding a New Desktop

Package, COPR or PPA changes to an existing desktop are `tunaos.toml` edits only
([ROLL_YOUR_OWN.md](ROLL_YOUR_OWN.md#copr-repos-ppas-and-version-locks)).

1. Add a `[desktops.<name>]` profile to `tunaos.toml`; run `python3 scripts/config.py generate`
2. Add a stage in `Containerfile` (copy the pattern from existing DE stages)
3. Add the flavor to `tunaos.toml` for each variant

No new shell script needed. `install-desktop.sh` handles it.

## Adding a New Variant

1. Find/build a bootc-compatible base image
2. Add detection to `build_scripts/lib.sh` (IS_* flag, PKG_MGR)
3. Add the variant to `tunaos.toml`
4. Add the package-manager family tables to each `[desktops.*]` profile in `tunaos.toml`
5. (Optional) Create a `Containerfile.<variant>` if the variant needs bootc conversion

---

## Key Config Files

| File | What it controls |
|------|-----------------|
| `tunaos.toml` | The build matrix (variants × flavors × platforms × stages) |
| `PACKAGE-SOURCING.md` | Package sourcing policy (tiering, Tideforge-first, allowlist, #1319) |
| `image-versions.yaml` | Pinned image digests and download versions/checksums, including the verified live-ISO installer bundle |
| `registry-map.yaml` | Registry mirror overrides |
| `renovate.json` | Automated dependency updates (automerge all) |

---

## Community & Outreach Initiatives (#687)

Issue [#687](https://github.com/tuna-os/tunaOS/issues/687) tracks the outreach and community growth initiatives:

- **Prerequisites & Gating**: Community outreach is gated on working ISO downloads (#561), which is confirmed operational.
- **Automated / Repository Actions**:
  - Discussions release announcements & triage response.
  - Triage and tagging of `good-first-issue` items across sub-repositories (`gtk-office-suite`, `Tavern`).
  - Documentation and technical blog posts (e.g. Modern Enterprise Desktop & bootc on AlmaLinux).
- **External / Human Initiatives**: CFPs (All Things Open, KubeCon, Flock to Fedora), external blog/social posts, and community platform hosting need an authorized team member's external account and identity.

---

## User-Proven ISO Installs Roadmap (#763)

Canonical rollout plan for verifying end-to-end user ISO installation experience across matrix cells:

1. **Phase 1 — Monthly Backend LUKS Coverage**: Monthly 57-cell LUKS matrix sweep (#761), proving `crypto_LUKS` disk formatting, passphrase unlock, and installed boot contract.
2. **Phase 2 — Production-Quality GUI Install Driver**: OCR & framebuffer transition driver (`installer-walkthrough.py` / #577) replacing fixed sleeps.
3. **Phase 3 — One Known-Good End-to-End GUI Pilot**: Yellowfin GNOME frontend installation gate through visible GUI to installed contract.
4. **Phase 4 — Frontend Expansion**: Progressive extension across GNOME, KDE, COSMIC, Niri, and XFCE frontends.
5. **Phase 5 — ISO Builder Parity**: Unified verification contract for both CI-built and browser-built (ISO Builder #673) media via required experience manifests.

---

## Apple Silicon (Asahi Linux) Support (#781)

Umbrella initiative for making TunaOS bootable on M1/M2 Apple Silicon Macs via the Asahi stack:

- **Naming Convention**: `asahi` is a **tag suffix** (`bonito:gnome-asahi`), never a separate variant/image name.
- **Verification Harness (#776 / #910)**: Daily 35-point golden-manifest boot-chain sweep. Bonito (Fedora) and Grouper (Ubuntu) are verified 36/36 green. Remaining variants are undergoing kernel and boot-chain alignment (#777, #911, #912, #914; see [OBS Project Plan for EL10](./ASAHI-EL10-OBS-PROJECT.md)).
- **Installer Track (`bootc-installer-asahi`)**:
  - D0: Real-image payload packaging & validation.
  - D1: Fisherman first-boot agent integration.
  - D2: `asahi-installer` JSON mode interface.
  - D3: macOS SwiftUI frontend application.
  - D4: recoveryOS UX, LUKS, and Wi-Fi configuration.
- **Constraints**: M1/M2 hardware targets only; no live-ISO path on Apple Silicon; no Apple firmware redistribution; GitHub arm64 runners use TCG emulation.
