<div align="center">
<picture>
  <source srcset="https://fonts.gstatic.com/s/e/notoemoji/latest/1f41f/512.webp" type="image/webp">
  <img src="https://fonts.gstatic.com/s/e/notoemoji/latest/1f41f/512.gif" alt="🐟" width="128" height="128">
</picture>

## TunaOS
### *An act of AI hubris: how little can the Linux distribution under your desktop matter?*

*One consistent desktop, installer and update path, whatever distribution is technically underneath*

---

[![License](https://img.shields.io/github/license/tuna-os/tunaOS?style=for-the-badge)](https://github.com/tuna-os/tunaOS/blob/main/LICENSE)
[![GitHub Stars](https://img.shields.io/github/stars/tuna-os/tunaOS?style=for-the-badge)](https://github.com/tuna-os/tunaOS)
[![Issues](https://img.shields.io/github/issues/tuna-os/tunaOS?style=for-the-badge)](https://github.com/tuna-os/tunaOS/issues)
[![External adoption evidence](https://img.shields.io/badge/adoption-0_external_adopters-6c757d?style=for-the-badge)](ADOPTERS.md)
[![Discussions](https://img.shields.io/badge/Discussions-ask_a_question-2ea44f?style=for-the-badge&logo=github&logoColor=white)](https://github.com/tuna-os/tunaOS/discussions)

</div>

> **Good first issues:** Start with the [org-wide good first issues](https://github.com/issues?q=org%3Atuna-os+is%3Aissue+is%3Aopen+archived%3Afalse+label%3A%22good+first+issue%22). See [the ecosystem guide](docs/CONTRIBUTING-ADVANCED.md) for a map of repositories, mentorship, Q&A, and office hours.

## About TunaOS

TunaOS is an experiment, and we know how it sounds. It asks one question. **How little can the Linux distribution matter when you use an OS?**

We think the honest answer is "less than you expect, but not zero". It is an act of AI hubris to try.

The goal is one consistent experience, whatever distribution is technically underneath. You get the same desktop choices, the same installer, the same first-boot setup and the same update and rollback commands ([bootc](https://github.com/bootc-dev/bootc)). Fedora, AlmaLinux, CentOS Stream, Ubuntu, Debian, Arch, openSUSE and Gentoo still decide the kernel, the packages and the release rhythm. TunaOS tries to make everything else the same.

**Who builds it.** AI agents write most of the code, the CI and these docs. A person sets the goals, approves what we publish, and reads the screenshots. Agents make mistakes. Checks catch some of them, and we write down what the checks found.

**Evidence over claims.** A green mark needs a run id. [What we can prove](docs/WHAT-WE-CAN-PROVE.md) lists what has a run behind it. It also lists what has none.

[Visit tunaos.org](https://tunaos.org/) or read the [User Guide](docs/USER-GUIDE.md).

[Make your first contribution](docs/CONTRIBUTOR-FIRST-PR.md) ·
[Meet the contributors](CONTRIBUTORS.md) ·
[Contributor roadmap](docs/CONTRIBUTOR-ROADMAP.md)

What we try to make the same on every base:

- **Desktops**: GNOME, Tuna (the TunaOS-branded GNOME), KDE Plasma, COSMIC, niri, XFCE and Pantheon. Each base builds the ones that the table below lists.
- **One native installer for each desktop**: Every frontend talks to the same Varlink daemon, `fishermand`. CI builds one hybrid medium for each cell, boots those exact bytes, and publishes them signed on ghcr.io. You can write it to a USB drive with `dd`, or burn it as a CD image. It is the default install path ([ADR 0018](docs/adr/0018-image-installer-suite-and-fisherman-retirement.md#decision-update-2026-12-17)). See [the installer medium](installer-medium/README.md).
- **Encryption by default**: The installer sets up TPM2 unlock and a recovery key. Without a TPM, it asks for a passphrase. Where the base has SELinux, the installed system enforces it.
- **A consistent first boot and updates**: The same first-boot setup, `bootc switch` and `bootc rollback`.
- **Homebrew**: Baked into the image — all your CLI apps and fonts are a `brew` command away
- **Flathub by Default**: Full Flathub access out of the box — get any Flatpak available on the net
- **HWE and NVIDIA Options**: Hardware Enablement kernels and NVIDIA drivers + CUDA as image tags

What is not the same, and not finished: the kernel, the package set and the release cadence follow the base. Only a few cells have run the whole installer end to end. [What we can prove](docs/WHAT-WE-CAN-PROVE.md) names them.

## Choose your image

| Variant | Base OS | Registry Path | Desktops | Architectures |
| :--- | :--- | :--- | :--- | :--- |
| 🐠 **Yellowfin** | AlmaLinux Kitten 10 | `ghcr.io/tuna-os/yellowfin` | GNOME (x86_64 only, see note), KDE, COSMIC, Niri, Tuna (x86_64 only), XFCE | x86_64, x86_64/v2, arm64 |
| 🐟 **Albacore** | AlmaLinux 10 (RHEL 10) | `ghcr.io/tuna-os/albacore` | GNOME (x86_64 only, see note), KDE, COSMIC, Niri, Tuna (x86_64 only), XFCE | x86_64, x86_64/v2, arm64 |
| 🍣 **Skipjack** | CentOS Stream 10 | `ghcr.io/tuna-os/skipjack` | GNOME (x86_64 only, see note), KDE, COSMIC, Niri, Tuna (x86_64 only), XFCE | x86_64, arm64 |
| 🎣 **Bonito** | Fedora 44 | `ghcr.io/tuna-os/bonito` | GNOME, KDE, COSMIC, Niri, Tuna (x86_64 only), XFCE | x86_64, arm64 |
| 🐉 **Bonito Rawhide** | Fedora Rawhide | `ghcr.io/tuna-os/bonito:*-rawhide` | GNOME, KDE, COSMIC, Niri, Tuna (x86_64 only), XFCE | x86_64, arm64 |
| 🐦 **Hummingbird** | Fedora Hummingbird (experimental) | `ghcr.io/tuna-os/hummingbird` | Base, GNOME, COSMIC, Tuna | x86_64 (see note) |
| 🎏 **Wahoo** | Fedora ELN — EL11 preview (experimental, no codecs) | `ghcr.io/tuna-os/wahoo` | Base, GNOME, KDE, COSMIC, Tuna (x86_64 only) | x86_64, arm64 |
| 🔒 **Redfin** | Red Hat Enterprise Linux 10 | *Local-Build Only* | GNOME, KDE, COSMIC, Niri, XFCE | x86_64, arm64 |
| 🪸 **Grouper** | Ubuntu 26.04 | `ghcr.io/tuna-os/grouper` | GNOME, KDE, COSMIC, Tuna, XFCE | x86_64 |
| 🚀 **Marlin** | Arch Linux (Rolling) | `ghcr.io/tuna-os/marlin` | GNOME, KDE, COSMIC, Niri, Pantheon, Tuna, XFCE | x86_64 |
| 🐡 **Flounder** | Debian 13 (Trixie) | `ghcr.io/tuna-os/flounder` | KDE, Tuna, XFCE | x86_64 |
| ☢️ **Flounder Sid** | Debian Sid (Unstable) | `ghcr.io/tuna-os/flounder:*-sid` | GNOME, KDE, Tuna, XFCE | x86_64 |
| ⛵ **Sailfin** | openSUSE Tumbleweed | `ghcr.io/tuna-os/sailfin` | GNOME, KDE, COSMIC, Niri, Tuna, XFCE | x86_64 |
| 🌈 **Guppy** | Gentoo Linux | `ghcr.io/tuna-os/guppy` | GNOME, KDE, Tuna, XFCE | x86_64 |
| <img src="https://tunaos.org/img/buildstream/tromso/tromso-logo.svg" width="28" alt="" /> **Tromsø** | freedesktop-sdk (BuildStream), built in [tuna-os/tromso](https://github.com/tuna-os/tromso) | `ghcr.io/tuna-os/tromso` | KDE | x86_64 |
| <img src="https://tunaos.org/img/buildstream/brussels/brussels-logo.svg" width="28" alt="" /> **Brussels** | freedesktop-sdk (BuildStream), built in [tuna-os/brussels](https://github.com/tuna-os/brussels) | `ghcr.io/tuna-os/brussels` (alias: `ghcr.io/tuna-os/xfce-linux`) | XFCE | x86_64 |
| <img src="https://raw.githubusercontent.com/tuna-os/ohio/testing/files/tuna/branding/ohio-boot-logo.png" width="28" alt="" /> **Ohio** | GNOME OS (BuildStream, from Dakota), built in [tuna-os/ohio](https://github.com/tuna-os/ohio) | `ghcr.io/tuna-os/ohio` | Tuna | x86_64 |
| <img src="https://tunaos.org/img/buildstream/athens/athens-logo.svg" width="28" alt="" /> **Athens** | GNOME OS runtime (BuildStream), built in [tuna-os/athens](https://github.com/tuna-os/athens) | Not published: local-only `oci/athens.bst` | Pantheon | None (no image) |
| <img src="https://tunaos.org/img/icefish/icefish-logo.svg" width="28" alt="" /> **Icefish** | NixOS (Nix flake, composefs bootc; experimental), built in this repository from [`icefish/`](icefish/) | `ghcr.io/tuna-os/icefish` | GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna | x86_64 |
| <img src="https://tunaos.org/img/snapper/snapper-logo.svg" width="28" alt="" /> **Snapper** | Ubuntu Core Desktop snaps (snapd, composefs bootc; experimental), built in this repository from [`snapper/`](snapper/) | `ghcr.io/tuna-os/snapper` | GNOME, KDE, XFCE, COSMIC, Niri, Tuna, Pantheon | x86_64 |

GNOME on the EL10 variants comes from the tunaOS GNOME 50 package tier.
GitHub Actions builds this tier without COPR. The tier supports only x86_64
today, so the `gnome` and `gnome-hwe` images have only x86_64 support.
The `gnome-asahi` image is off until the tier adds aarch64
([tunaos-packages#673](https://github.com/tuna-os/tunaos-packages/issues/673)).
Every GNOME image uses GNOME 50 or newer. The project does not promote older versions.

Hummingbird is x86_64 only. This includes its base. The aarch64 package
snapshot has no `xfsprogs`, and the base stage needs it. No hummingbird arm64
image builds today. The architecture is absent, not thinner. See
[docs/HUMMINGBIRD.md](docs/HUMMINGBIRD.md).

Tags are `<desktop>[-hardware]` — e.g. `yellowfin:gnome-hwe`,
`albacore:kde-nvidia`. Full tag reference: [docs/IMAGE-TAGS.md](docs/IMAGE-TAGS.md).
Hardware requirements and ARM laptop status: [docs/HARDWARE.md](docs/HARDWARE.md).

> [!NOTE]
> **Redfin (RHEL 10)** is local-build only due to EULA restrictions. To build it locally, run `just build redfin <desktop>` (see [rhel-setup.md](docs/rhel-setup.md)).

## What we can prove

Every desktop has the same bar. It is the seven-stage installer test, from a USB image and from a CD image, and a person reads the screenshots. The stages are live boot, installer pages, install, recovery key and TPM unlock, first-boot setup, desktop plus `bootc status`, and switch plus rollback.

On 2026-11-29, these cells had a run with all seven stages on USB and CD: `albacore:gnome`, `albacore:kde`, `albacore:tuna`, `skipjack:tuna`, `bonito:tuna`, `grouper:tuna`, `gurnard:pantheon`, `bonito:xfce`, `bonito:cosmic` and `bonito:niri`. Most of those runs used a temporary test branch, not `main`. [What we can prove](docs/WHAT-WE-CAN-PROVE.md) names the run id, the branch and the gaps of each cell.

What we have not proven:

- Every cell that the list above does not name has no complete run.
- Brussels reaches stage 6 with a TPM. Stage 7 needs two image digests and has one. Tromsø has no run. Athens has no image.
- Ubuntu Core Desktop has a CI build and a boot gate. A dispatch publishes the gated image as a signed OCI artifact. The installer does not install it. No test has run its first-boot wizard, `snap refresh` or rollback.
- The nightly installer run tests every cell of the website grid and a rotating half of the hardware cells (`matrix.py --nightly`). It publishes the medium of each cell that passes all seven stages. `main` still builds `fishermand` from the old `tuna-os/fisherman` pin.

## Live build matrix

The configured matrix now has 161 image cells. Fifteen of them are Tuna Desktop (formerly Roost) cells for amd64: `marlin:tuna`, `yellowfin:tuna`, `albacore:tuna`, `skipjack:tuna`, `wahoo:tuna`, `bonito:tuna`, `bonito:tuna-rawhide`, `hummingbird:tuna`, `grouper:tuna`, `stingray:tuna`, `guppy:tuna`, `flounder:tuna`, `flounder:tuna-sid`, `sailfin:tuna` and `wolffish:tuna`. The `tuna_rollout` record in `tunaos.toml` gives each other variant its reason to stay unsupported. The `guppy:gnome` cell is back (2026-10-07, #2450). Tuna Desktop adds no ISO or LUKS cells.

Five cells are `stingray` (`base`, `gnome`, `kde`, `xfce`, `tuna`), the dispatch-only variant for Ubuntu interim releases. The former `marlin:roost` tags get no more updates; existing installs must follow the [explicit switch and recovery procedure](experiences/tuna/README.md#switch-an-existing-roost-install). The status snapshot below is from before those additions and does not prove image publication or a successful boot.

`guppy:tuna` pins the signed native package, which starts only GDM. Its promotion hold ended on 2026-12-10. Three builds in a row passed the Desktop contract and a Gate GDM login on the signed candidate image.

<!-- build-status:start -->

_Each cell reports the newest conclusive main-branch run that asserted it, so a flavor-filtered rebuild does not blank the cells it never scheduled. This table omits cancelled runs. **Latest run** names the variant's newest conclusive run. A green cell has a successful promotion to the published tag. **Failed** means that a job ran and failed. **Not reached** means that no recent run asserted the cell, usually because an earlier stage stopped it._

| Variant | Green image cells | Latest run | Failing | Not reached |
| :--- | ---: | :--- | :--- | :--- |
| 🐠 `yellowfin` | **19/19** | [❌ 2026-10-22](https://github.com/tuna-os/tunaOS/actions/runs/39724851741) | — | — |
| 🐟 `albacore` | **19/19** | [✅ 2026-10-22](https://github.com/tuna-os/tunaOS/actions/runs/39742606903) | — | — |
| 🍣 `skipjack` | **17/17** | [❌ 2026-10-22](https://github.com/tuna-os/tunaOS/actions/runs/39796515417) | — | — |
| 🎏 `wahoo` | **4/5** | [❌ 2026-10-16](https://github.com/tuna-os/tunaOS/actions/runs/38906627617) | tuna | — |
| 🎣 `bonito` | **17/17** | [✅ 2026-10-21](https://github.com/tuna-os/tunaOS/actions/runs/39630438457) | — | — |
| 🐦 `hummingbird` | **1/3** | [❌ 2026-10-15](https://github.com/tuna-os/tunaOS/actions/runs/38660870261) | gnome | cosmic |
| ⛵ `sailfin` | **7/7** | [✅ 2026-10-22](https://github.com/tuna-os/tunaOS/actions/runs/39865052345) | — | — |
| 🌈 `guppy` | **3/4** | [❌ 2026-10-23](https://github.com/tuna-os/tunaOS/actions/runs/39948234797) | — | gnome |
| 🐉 `bonito-rawhide` | **14/15** | [❌ 2026-10-22](https://github.com/tuna-os/tunaOS/actions/runs/39838360929) | — | gnome |
| 🤖 `gurnard` | **2/2** | [✅ 2026-10-23](https://github.com/tuna-os/tunaOS/actions/runs/39931676521) | — | — |
| 🪸 `grouper` | **8/8** | [✅ 2026-10-22](https://github.com/tuna-os/tunaOS/actions/runs/39849977660) | — | — |
| 🚀 `marlin` | **17/17** | [❌ 2026-10-22](https://github.com/tuna-os/tunaOS/actions/runs/39827814045) | — | — |
| 🐡 `flounder` | **6/6** | [✅ 2026-10-23](https://github.com/tuna-os/tunaOS/actions/runs/39875388237) | — | — |
| ☢️ `flounder-sid` | **5/8** | [❌ 2026-10-23](https://github.com/tuna-os/tunaOS/actions/runs/39884547800) | — | gnome-nvidia,kde-nvidia,xfce-nvidia |


**Sibling image family.** These TunaOS products use independent projects and release pipelines: BuildStream, Nix for Icefish, or snaps for Snapper. They are part of this image matrix, but remain separate from the distro × desktop cell counts and their green criteria. Published OCI references show the latest conclusive build on the build branch of the project, main unless the row names another branch. A green build older than 2 days shows ⚠️ and its age. Athens is experimental and local-only: CI checks its graph, but there is no published image build.

| Brand | Image or target | Project | Desktop | Availability | Latest build |
| :--- | :--- | :--- | :--- | :--- | :--- |
| <img width="28" alt="" src="https://tunaos.org/img/buildstream/tromso/tromso-logo.svg" /> | `ghcr.io/tuna-os/tromso` | [tromso](https://github.com/tuna-os/tromso) | KDE | Alpha · GHCR OCI reference | [✅ 2026-11-30](https://github.com/tuna-os/tromso/actions/runs/46425989670) |
| <img width="28" alt="" src="https://tunaos.org/img/buildstream/brussels/brussels-logo.svg" /> | `ghcr.io/tuna-os/brussels` | [brussels](https://github.com/tuna-os/brussels) | XFCE | Alpha · GHCR OCI reference | [✅ 2026-12-01](https://github.com/tuna-os/brussels/actions/runs/46641629516) |
| <img width="28" alt="" src="https://raw.githubusercontent.com/tuna-os/ohio/testing/files/tuna/branding/ohio-boot-logo.png" /> | `ghcr.io/tuna-os/ohio` | [ohio](https://github.com/tuna-os/ohio) | Tuna | Alpha · GHCR OCI reference | [✅ 2026-12-05](https://github.com/tuna-os/ohio/actions/runs/47564132536) on `testing` |
| <img width="28" alt="" src="https://tunaos.org/img/buildstream/athens/athens-logo.svg" /> | `oci/athens.bst` (local-only) | [athens](https://github.com/tuna-os/athens) | Pantheon | Experimental · local-only; no public image | — (graph checks only; no image build) |
| <img width="28" alt="" src="https://tunaos.org/img/icefish/icefish-logo.svg" /> | `ghcr.io/tuna-os/icefish` | [icefish](https://github.com/tuna-os/icefish) | GNOME, KDE, COSMIC, Niri, XFCE | Experimental · GHCR OCI reference, one tag per desktop; no ISO, no automatic rollback | ⬜ not fetched |
| <img width="28" alt="" src="https://tunaos.org/img/snapper/snapper-logo.svg" /> | `ghcr.io/tuna-os/snapper` | [snapper](snapper/) | GNOME, KDE, XFCE, COSMIC, Niri, Tuna, Pantheon | Experimental · GHCR OCI reference, one tag per desktop; downstream snapd patch; no ISO | [✅ 2026-12-03](https://github.com/tuna-os/tunaOS/actions/runs/47019556878) |

**Disk-image variants.** These raw disk images come from other projects. TunaOS lists them and reports the latest conclusive build of the project on its release branch. They are not OCI images, the TunaOS installer does not install them, and they stay outside the cell counts.

| Variant | Release | Project | Desktop | Availability | Latest build |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `ubuntu-core-desktop` | `gnome-latest`, `kde-latest` | [canonical/ubuntu-core-desktop](https://github.com/canonical/ubuntu-core-desktop) | GNOME, KDE | Developer preview · upstream disk image; TunaOS CI builds and boot-gates it on dispatch and publishes the gated image as a signed OCI artifact; the installer does not install it | GNOME [✅ 2026-12-02](https://github.com/canonical/ubuntu-core-desktop/actions/runs/46815244687) · KDE [✅ 2026-12-02](https://github.com/canonical/ubuntu-core-desktop/actions/runs/46815248331) |

**Built 139/147 · composite green 120/147 (94% built)** — The remainder has **2 failures** and **6 never reached** (stale: 5); no job asserted the latter. We show the two values separately. A cell with no job has no test, but it can still work.

**Factory health: 124/147 cells green**

**Install-tested: 110/110 · Lifecycle-tested: 41/52 · Never tested: 33**

**Known regressions: 11 `blocking`, 86 advisory**

**Last full sweep: 46 days ago (2026-09-01)**
The score for composite green uses published cells, per [docs/MATRIX-STATUS.md](docs/MATRIX-STATUS.md). [`.github/green-criteria.yml`](.github/green-criteria.yml) provides the score. Today, these criteria prevent publication: `boots`, `builds`, `desktop`, `no_silent_omissions`, `parity`. A cell must satisfy each criterion.

Skipped cells and cells with no test do not count as green. The full per-axis board is [docs/MATRIX-STATUS.md](docs/MATRIX-STATUS.md). This snapshot of CI shows one point in time. It does not promise a support tier.

<!-- build-status:end -->

## Get started

- **Install from the installer medium (default):** write the signed medium of your cell to a USB drive. It is `ghcr.io/tuna-os/installer:<variant>-<flavor>`, for example `ghcr.io/tuna-os/installer:albacore-gnome`. Use `tacklebox write-medium`, or `oras pull` plus `zstd -dc | dd`. [docs/INSTALL.md](docs/INSTALL.md#install-from-the-installer-medium-default) has the steps.
- **Install from an ISO (fallback):** [📦 tunaos.org/download](https://tunaos.org/download). The ISO and its recipe installer stay available for two `:stable` promotions after 2026-12-17, then retire ([ADR 0018](docs/adr/0018-image-installer-suite-and-fisherman-retirement.md#decision-update-2026-12-17)). Use it when your cell has no published medium.
- **Install from Windows (no USB drive needed):** [🪟 wootc installer](https://github.com/tuna-os/wootc) (download from [releases](https://github.com/tuna-os/wootc/releases) / read the [Migration Guide](MIGRATION.md#from-windows-wootc))
- **Build your own ISO in the browser:** [🛠️ tunaos.org/iso-builder](https://tunaos.org/iso-builder)
- **Switch an existing bootc system:**

  ```bash
  sudo bootc switch ghcr.io/tuna-os/yellowfin:gnome
  ```

For local media builds, signature and SBOM checks, registry authentication,
and pull help, read [docs/INSTALL.md](docs/INSTALL.md).

<!-- hive-contribute-plea: donated-compute appeal, keep in sync across repos -->
## Contribute compute — no code needed

**[Donate time with your AI CLI](https://hub.tunaos.org/#contribute).**

Your machine runs one task at a time using your signed-in AI coding CLI.
The relay alternates between eligible **School** (OS) and **Reef** (apps)
hives after each task. If one hive has no work, the other can continue.

The guide covers prerequisites, verified `just` setup, credentials, provider
costs, and how to stop with Ctrl+C. Your subscription quota or API charges apply.
Never post account credentials or API keys in issues or pull requests.

## Contributing

**[Contribute through Hive](https://hub.tunaos.org/#contribute)** to donate time with your AI CLI.

Contributions welcome! See [`CONTRIBUTING.md`](CONTRIBUTING.md) for development
environment setup, the build workflow and pre-commit checklist, pull request
guidelines, and an architecture overview.

## Community and support

- **Contribute through Hive:** [Donate time with your AI CLI](https://hub.tunaos.org/#contribute)
- 🐛 **Report Issues:** [GitHub Issues](https://github.com/tuna-os/tunaOS/issues)
- [m] **Chat**: [#tunaos:reilly.asia](https://matrix.to/#/%23tunaos:reilly.asia)
- 💬 **Questions and ideas:** [GitHub Discussions](https://github.com/tuna-os/tunaOS/discussions)

Related communities: [Universal Blue Discord](https://discord.gg/WEu6BdFEtp) ·
[AlmaLinux Atomic SIG](https://chat.almalinux.org/almalinux/channels/sigatomic)

## Documentation

Start here:

- [User Guide](docs/USER-GUIDE.md) — image choice, installation, updates, rollback, apps, and encryption
- [Developer Guide](docs/DEVELOPER-GUIDE.md) — the complete pipeline with architecture diagrams
- [Installation](docs/INSTALL.md) — media builds, verification, and registry access
- [Hardware Support](docs/HARDWARE.md) — requirements and ARM laptop status
- [Matrix Status](docs/MATRIX-STATUS.md) — quality status for each variant×desktop cell
- [Roadmap](ROADMAP.md) — project direction and feature status
- [Vision](docs/VISION.md) — project philosophy

To customize a fork, start at
[Customize a fork](docs/README.md#customize-a-fork-start-here).

### Rebranding a fork

To give a fork its own name, edit `tunaos.toml`. You do not edit a script.
Change these keys:

| Key | What it sets |
|---|---|
| `[project] name` | The product name in images, the installer, the boot splash and the ISO Builder |
| `[project] id` | The `LOGO` icon name, the installer image name and the ISO file names |
| `[project] cpe_vendor` | The vendor part of `CPE_NAME` |
| `[project] website`, `docs_url` | Image labels, release notes and the ISO Builder links |
| `[project] countme_endpoint` | Your usage-report service; `""` sends no reports |
| `[defaults.branding] homepage`, `documentation`, `support`, `bug_report` | The `os-release` links and the installer links |
| `[defaults.branding] plymouth` | The boot splash of each variant that has no `plymouth` of its own |

Then run `python3 scripts/config.py generate-all` and commit the result.
`tests/test_fork_rebrand.py` makes these changes and finds no stock name, id
or URL in the output. You also supply the drawn art: the wallpapers and the
boot splash folder. [Roll your own](docs/ROLL_YOUR_OWN.md#changing-branding-wallpapers-defaults)
gives the details.
The full index of every guide, policy, and project plan is at
[docs/README.md](docs/README.md).

---

<div align="center">
<img width="400" height="400" alt="Tuna_OS_Logo" src="https://github.com/user-attachments/assets/0c0de438-25ae-429d-b7a5-fe32ea85547f" />

*Directed by James in his free time, with a lot of AI agents doing the typing*


*Powered by [Bootc](https://github.com/bootc-dev/bootc)*


<a href="https://github.com/bootc-dev/bootc">
<img width="100" height="130" alt="Bootc_Logo" src="https://raw.githubusercontent.com/containers/common/main/logos/bootc-logo-full-vert.png" />
</a>

*Inspired by [Bluefin](https://projectbluefin.io) and the [Universal Blue](https://universal-blue.org/) Community*

*Licensed under [Apache 2.0](https://github.com/tuna-os/tunaOS/blob/main/LICENSE)*

</div>
