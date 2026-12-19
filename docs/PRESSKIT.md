# TunaOS Press Kit

> Status: **draft** — maintainer review before first use.
> Issues that track this work: [#1534](https://github.com/tuna-os/tunaOS/issues/1534) (tech press),
> [#1535](https://github.com/tuna-os/tunaOS/issues/1535) (Linux YouTubers),
> [#1646](https://github.com/tuna-os/tunaOS/issues/1646) (this kit).
> Prepared: 2026-08-14. Facts re-verified 2026-08-14 against
> [ROADMAP.md](https://github.com/tuna-os/tunaOS/blob/main/ROADMAP.md) (the
> canonical status table for each variant) per the maintainer's press-claim guard.

This is the one-pager for anyone who writes, films, or records about
TunaOS — Linux tech press (It's FOSS, OMG! Linux, Linux Magazine, Phoronix),
Linux YouTubers (DistroTube, The Linux Experiment, Chris Titus Tech), and
podcasters.

## One-liner

**TunaOS** is a family of atomic, image-based (bootc) Linux desktops that
bring **current desktops to Enterprise Linux lifecycles**. It puts GNOME 51
on AlmaLinux/CentOS Stream before the EL point release. It also has KDE,
COSMIC, Niri, XFCE, and Pantheon flavors across eleven base distributions.

## The pitch

Linux servers run on decade-long lifecycles. Linux desktops move on
six-month cadences. TunaOS closes that gap. Every variant is a
container-native **bootc** image with atomic updates, verified (keyless-
signed) upgrades, and rollback. Each variant also keeps up with current
desktop releases on enterprise bases. It is a fork of Bluefin (Universal Blue) with a
manifest-driven, multi-distro build pipeline.

## Headline stories (pick one)

1. **GNOME 51 on EL10 — before the EL point release** (Sept 12, 2026).
   TunaOS packages the full GNOME 51 stack (mutter, gtk4, libadwaita,
   nautilus, gdm, orca) for AlmaLinux/CentOS Stream. TunaOS builds them with
   its own RPM build chain. Enterprise desktops therefore get GNOME on the
   upstream schedule, and do not wait for the next EL point release.
2. **ARM is next**: `bonito:gnome-x13s` is a preview image for the ThinkPad
   X13s (Snapdragon 8cx Gen 3, not Snapdragon X Elite).
   Nobody has booted it on the laptop yet
   ([#3368](https://github.com/tuna-os/tunaOS/issues/3368)).
   An **experimental** Apple Silicon (M1/M2) installer
   (bootc-installer-asahi) ships kernel + glue today. The boot payloads are
   still not ready ([#777](https://github.com/tuna-os/tunaos/issues/777)), so
   Apple Silicon is an engineering preview, not a shipped product.
3. **Keyless supply chain**: Sigstore and cosign sign every RPM and DEB,
   with no long-lived keys. TunaOS verifies the signatures against Rekor and
   includes SBOMs. The result is a real chain of trust for desktops.
4. **Pantheon on Arch (Marlin)**: the elementary-OS desktop as an atomic
   bootc image on Arch Linux. Gurnard, the Ubuntu 24.04 variant, is retired.
5. **bootc-migrate**: migrate between Bluefin/Dakota and TunaOS without a
   reinstall — container-native rebase, one transaction.
6. **11 variants, one model**: from Arch and Gentoo to Debian, openSUSE,
   and EL — the same atomic model for updates everywhere.

## Variant matrix (canonical, as of 2026-08-14)

Status terms follow [VARIANT-LIFECYCLE.md](../VARIANT-LIFECYCLE.md). **Mature**
means GA, and **Beta** means tunaos.org/download publishes the variant for
tests. **Experimental** means the variant builds, but is before the
admission gate. This table tracks
the canonical table in [ROADMAP.md](../ROADMAP.md).

| Variant | Base | Status |
|---|---|---|
| Yellowfin | AlmaLinux Kitten 10 | Mature |
| Albacore | AlmaLinux 10 | Mature |
| Skipjack | CentOS Stream 10 | Beta |
| Bonito / Bonito Rawhide | Fedora 44 / Rawhide | Beta |
| Sailfin | openSUSE Tumbleweed (rolling) | Beta |
| Guppy | Gentoo Linux (source-based) | Beta |
| Grouper | Ubuntu 26.04 | Beta |
| Marlin | Arch Linux (rolling), CachyOS overlay | Beta |
| Flounder / Flounder Sid | Debian 13 Trixie / Sid | Beta |
| Hummingbird | Fedora Hummingbird (container-native) | Experimental |
| Gurnard | Ubuntu 24.04 Noble | Retired 2026-12-04: Pantheon moved to marlin (#4731); tags frozen |

Desktop **flavors** available across bases (not separate variants): GNOME,
KDE Plasma, and COSMIC (Rust, from System76, built via Tideforge). The list
also has Niri (scrollable tiling), XFCE (Wayland via xfwl4), and Pantheon
(on Marlin).

**Architecture**: container images are multi-arch (amd64 + arm64). **ISOs
are amd64-only today** — [#1592](https://github.com/tuna-os/tunaos/issues/1592)
tracks the publication of aarch64 ISOs, which have not shipped yet, so press
copy must not promise aarch64 ISOs.

**Related projects** (separate repos in the tuna-os org, not TunaOS
variants): [Tromsø](https://github.com/tuna-os/tromso) (KDE) and
[Brussels](https://github.com/tuna-os/brussels) (lightweight XFCE
image, BuildStream-built).

## Fast facts

- **~55 GitHub stars** (flat; growth is the Q4 focus, target ≥100) — 37
  active repos in the org (per ROADMAP, 2026-08-12)
- **Daily CI builds**: multi-arch images published to GHCR; verified boot
  reports on every release; ISO boot gates
- **DistroWatch**: listing draft in-repo, submission in progress
- **Keyless signatures** on the native RPM/DEB repos (R2-hosted), which
  replace the legacy COPR backports
- **Single-maintainer project today** — the project actively looks for its
  first external contributors. There is a pool of 8 good-first-issue tasks
  ahead of Hacktoberfest 2026
- **Based on**: Bluefin/Universal Blue (upstream), bootc (CNCF Sandbox),
  AlmaLinux, Fedora, CentOS Stream

## Key links

| Asset | URL |
|---|---|
| Website / downloads | https://tunaos.org |
| Blog | https://tunaos.org/blog |
| GitHub org | https://github.com/tuna-os |
| Main repo | https://github.com/tuna-os/tunaOS |
| Adopters | https://github.com/tuna-os/tunaOS/blob/main/ADOPTERS.md |
| Branding (SVGs) | https://github.com/tuna-os/branding |
| Community chat | https://matrix.to/#/%23tunaos:reilly.asia |
| Contributor guide | https://github.com/tuna-os/tunaOS/blob/main/CONTRIBUTING.md |

## Contact

- **Primary**: Matrix `#tunaos:reilly.asia` (public, maintainer-active)
- **Issues/PRs**: GitHub (tuna-os org) — fastest for technical questions
- **Mastodon**: `@tunaos@fosstodon.org` (registration in progress, #1634)

## Boilerplate blurb

> TunaOS is a family of atomic, image-based Linux desktops that pair
> current desktop environments with Enterprise Linux lifecycles. Built on
> bootc container-native technology, every TunaOS variant ships atomic
> updates, keyless-signed verified upgrades, and rollback. Flavors include
> GNOME, KDE Plasma, COSMIC, Niri, XFCE, and Pantheon across AlmaLinux,
> Fedora, CentOS Stream, Ubuntu, Debian, Arch, Gentoo, openSUSE, and more.
> TunaOS is a fork of Bluefin (Universal Blue), published by the tuna-os
> community. Learn more at tunaos.org.

## Interview / demo talking points

- Show a `bootc upgrade` + rollback in 2 minutes (any variant)
- Show that GNOME 51 runs on AlmaLinux 10 (the EL10 backport story)
- Show how to verify a keyless signature (cosign verify against Rekor)
- Show the ARM story: the experimental installer for Apple Silicon and the
  X13s preview (not tested on hardware)

## For YouTubers

- **DistroTube**: immutable-desktop landscape / how TunaOS fits (08-08 blog
  post is the map)
- **The Linux Experiment**: GNOME 51 on EL10 + the ARM story
- **Chris Titus Tech**: bootc-migrate (Bluefin → Dakota) + keyless signatures
- Screen/ISO assets: SVGs from `tuna-os/branding`; screenshots in blog posts
  (license: repo-specific, CC0 unless noted — check each asset)

---
*Prepared by the outreach agent (ACMM L6 — full mode) for tuna-os/tunaOS.
Fact-checked against ROADMAP.md canonical variant table on 2026-08-14 —
variant names/statuses and the amd64-only-ISO constraint match the
maintainer's press-claim guard.*
