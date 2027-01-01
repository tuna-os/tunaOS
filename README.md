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
- **One native installer for each desktop**: Every frontend talks to the same Varlink daemon, `fishermand`. CI builds one hybrid medium for each cell. You can write it to a USB drive with `dd`, or burn it as a CD image. See [the installer medium](installer-medium/README.md).
- **Encryption by default**: The installer sets up TPM2 unlock and a recovery key. Without a TPM, it asks for a passphrase. Where the base has SELinux, the installed system enforces it.
- **A consistent first boot and updates**: The same first-boot setup, `bootc switch` and `bootc rollback`.
- **Homebrew**: Baked into the image — all your CLI apps and fonts are a `brew` command away
- **Flathub and FlatPark by Default**: Both Flathub and FlatPark configured out of the box, with `rpak` as the preferred Flatpak CLI (not on Icefish, which has no `rpak`)
- **HWE and NVIDIA Options**: Hardware Enablement kernels and NVIDIA drivers + CUDA as image tags

What is not the same, and not finished: the kernel, the package set and the release cadence follow the base. Only a few cells have run the whole installer end to end. [What we can prove](docs/WHAT-WE-CAN-PROVE.md) names them.

## Choose your image

| Variant | Base OS | Registry Path | Desktops | Architectures |
| :--- | :--- | :--- | :--- | :--- |
| 🐠 **Yellowfin** | AlmaLinux Kitten 10 | `ghcr.io/tuna-os/yellowfin` | GNOME, KDE, COSMIC, Niri, Tuna (x86_64 only), XFCE | x86_64, x86_64/v2, arm64 |
| 🐟 **Albacore** | AlmaLinux 10 (RHEL 10) | `ghcr.io/tuna-os/albacore` | GNOME, KDE, COSMIC, Niri, Tuna (x86_64 only), XFCE | x86_64, x86_64/v2, arm64 |
| 🍣 **Skipjack** | CentOS Stream 10 | `ghcr.io/tuna-os/skipjack` | GNOME, KDE, COSMIC, Niri, Tuna (x86_64 only), XFCE | x86_64, arm64 |
| 🎣 **Bonito** | Fedora 44 | `ghcr.io/tuna-os/bonito` | GNOME, KDE, COSMIC, Niri, Tuna (x86_64 only), XFCE | x86_64, arm64 |
| 🐉 **Bonito Rawhide** | Fedora Rawhide | `ghcr.io/tuna-os/bonito:*-rawhide` | GNOME, KDE, COSMIC, Niri, Tuna (x86_64 only), XFCE | x86_64, arm64 |
| 🐦 **Hummingbird** | Fedora Hummingbird (experimental) | `ghcr.io/tuna-os/hummingbird` | Base, GNOME, COSMIC, Tuna | x86_64 (see note) |
| 🎏 **Wahoo** | Fedora ELN — EL11 preview (experimental, no codecs) | `ghcr.io/tuna-os/wahoo` | Base, GNOME, KDE, COSMIC, Tuna (x86_64 only) | x86_64, arm64 |
| 🔒 **Redfin** | Red Hat Enterprise Linux 10 | *Local-Build Only* | GNOME, KDE, COSMIC, Niri, XFCE | x86_64, arm64 |
| 🪸 **Grouper** | Ubuntu 26.04 | `ghcr.io/tuna-os/grouper` | GNOME, KDE, COSMIC, Pantheon, Tuna, XFCE | x86_64 |
| 🚀 **Marlin** | Arch Linux (Rolling) | `ghcr.io/tuna-os/marlin` | GNOME, KDE, COSMIC, Niri, Pantheon, Tuna, XFCE | x86_64 |
| 🐡 **Flounder** | Debian 13 (Trixie) | `ghcr.io/tuna-os/flounder` | KDE, Tuna, XFCE | x86_64 |
| ☢️ **Flounder Sid** | Debian Sid (Unstable) | `ghcr.io/tuna-os/flounder:*-sid` | GNOME, KDE, Tuna, XFCE | x86_64 |
| ⛵ **Sailfin** | openSUSE Tumbleweed | `ghcr.io/tuna-os/sailfin` | GNOME, KDE, COSMIC, Niri, Tuna, XFCE | x86_64 |
| 🌈 **Guppy** | Gentoo Linux | `ghcr.io/tuna-os/guppy` | GNOME, KDE, Pantheon, Tuna, XFCE | x86_64 |
| <img src="https://tunaos.org/img/buildstream/tromso/tromso-logo.svg" width="28" alt="" /> **Tromsø** | freedesktop-sdk (BuildStream), built in [tuna-os/tromso](https://github.com/tuna-os/tromso) | `ghcr.io/tuna-os/tromso` | KDE | x86_64 |
| <img src="https://tunaos.org/img/buildstream/brussels/brussels-logo.svg" width="28" alt="" /> **Brussels** | freedesktop-sdk (BuildStream), built in [tuna-os/brussels](https://github.com/tuna-os/brussels) | `ghcr.io/tuna-os/brussels` (alias: `ghcr.io/tuna-os/xfce-linux`) | XFCE | x86_64 |
| <img src="https://raw.githubusercontent.com/tuna-os/ohio/testing/files/tuna/branding/ohio-boot-logo.png" width="28" alt="" /> **Ohio** | GNOME OS (BuildStream, from Dakota), built in [tuna-os/ohio](https://github.com/tuna-os/ohio) | `ghcr.io/tuna-os/ohio` | Tuna | x86_64 |
| <img src="https://tunaos.org/img/buildstream/athens/athens-logo.svg" width="28" alt="" /> **Athens** | GNOME OS runtime (BuildStream), built in [tuna-os/athens](https://github.com/tuna-os/athens) | `ghcr.io/tuna-os/athens` | Pantheon | x86_64 |
| <img src="https://tunaos.org/img/icefish/icefish-logo.svg" width="28" alt="" /> **Icefish** | NixOS (Nix flake, composefs bootc; experimental), built in this repository from [`icefish/`](icefish/) | `ghcr.io/tuna-os/icefish` | GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna | x86_64 |
| **Snapper** | Ubuntu Core Desktop snaps (snapd, composefs bootc; experimental), built in this repository from [`snapper/`](snapper/) | `ghcr.io/tuna-os/snapper` | GNOME, KDE, XFCE, COSMIC, Niri, Tuna, Pantheon | x86_64 |

GNOME on the EL10 variants comes from the tunaOS GNOME 50 package tier.
GitHub Actions builds this tier without COPR, for x86_64 and aarch64. The
`gnome` images build for both. An arm64 boot, desktop and install are unproven.
The `gnome-hwe` images have only x86_64 support, and the `gnome-asahi` image is
off ([#5973](https://github.com/tuna-os/tunaos/issues/5973)).
Every GNOME image uses GNOME 50 or newer. The project does not promote older versions.

Hummingbird is x86_64 only. This includes its base. The aarch64 package
snapshot has no `xfsprogs`, and the base stage needs it. No hummingbird arm64
image builds today. The architecture is absent, not thinner. See
[docs/HUMMINGBIRD.md](docs/HUMMINGBIRD.md).

Tags are `<desktop>[-hardware]` — e.g. `yellowfin:gnome-hwe`,
`albacore:kde-nvidia`. A bare tag is the stable ring: it gets an image after
a soak of some days. Add `-testing` (`yellowfin:gnome-testing`) to get each
image on the day it passes CI. Full tag reference: [docs/IMAGE-TAGS.md](docs/IMAGE-TAGS.md).
Hardware requirements and ARM laptop status: [docs/HARDWARE.md](docs/HARDWARE.md).

> [!NOTE]
> **Redfin (RHEL 10)** is local-build only due to EULA restrictions. To build it locally, run `just build redfin <desktop>` (see [rhel-setup.md](docs/rhel-setup.md)).

## What we can prove

Every desktop has the same bar. It is the seven-stage installer test, from a USB image and from a CD image, and a person reads the screenshots. The stages are live boot, installer pages, install, recovery key and TPM unlock, first-boot setup, desktop plus `bootc status`, and switch plus rollback.

**TunaOS supports installing only the cells that have installer evidence.** A cell is an image and a desktop, for example `albacore:kde`. The [installer test grid](https://tunaos.org/docs/validation) names the cells that are proven, with the run for each. [Matrix status](docs/MATRIX-STATUS.md#image-installer) shows the newest run against the image published now. An image can be published and still not be a supported install. [What we can prove](docs/WHAT-WE-CAN-PROVE.md) holds the older runs and their gaps.

What we have not proven:

- A cell that the grid does not mark proven is not a supported install. This includes every `-nvidia` and `-hwe` image.
- Tromsø passes all seven stages with a TPM (run 51093343123). Brussels passed them in an earlier run (50446897017), and again on USB in run 53091830167, where CD failed stage 6: the login screen also offers Weston (tuna-os/brussels#481). Tromsø does not meet the security module gate: stage 6 recorded SELinux `Disabled` in run 52193493155 (#5126). The Tromsø screen reader gate is unproven: the KDE installer has no screen reader control (run 52559969686, #5127). Athens has a signed, boot-tested image on its `testing` tag (tuna-os/athens run 53024994130). It installs and unlocks (stages 1 to 4, run 53092442434), but its login screen hangs for two minutes (tuna-os/athens#77).
- The Ubuntu Core Desktop disk image is retired since 2026-12-22 and gets no more updates. [Snapper](docs/UBUNTU-CORE-DESKTOP.md) replaces it, as a new installation. The Ubuntu images are Snapper, Grouper (26.04 LTS) and Stingray (the current interim release).
- The scheduled installer run tests the promoted cells Monday to Saturday, and every cell of the website grid (`matrix.py --grid`) on Sunday. Only the Sunday run can publish, and only while the owner has it switched on ([Image installer](docs/IMAGE-INSTALLER.md#publish)).

## Live build matrix

The configured matrix now has 167 image cells. Fifteen of them are Tuna Desktop (formerly Roost) cells for amd64: `marlin:tuna`, `yellowfin:tuna`, `albacore:tuna`, `skipjack:tuna`, `wahoo:tuna`, `bonito:tuna`, `bonito:tuna-rawhide`, `hummingbird:tuna`, `grouper:tuna`, `stingray:tuna`, `guppy:tuna`, `flounder:tuna`, `flounder:tuna-sid`, `sailfin:tuna` and `wolffish:tuna`. The `tuna_rollout` record in `tunaos.toml` gives each other variant its reason to stay unsupported. The `guppy:gnome` cell is back (2026-10-07, #2450). Tuna Desktop adds no ISO or LUKS cells.

Builds of the five `wahoo` cells are enabled again since 2026-12-24, after a hold of one day ([#6064](https://github.com/tuna-os/tunaOS/issues/6064)). This does not prove a new image. `wahoo` stays experimental, with no working H.264/H.265 decoder.

Six cells are `stingray` (`base`, `gnome`, `kde`, `cosmic`, `xfce`, `tuna`), the dispatch-only variant for Ubuntu interim releases. The former `marlin:roost` tags get no more updates; existing installs must follow the [explicit switch and recovery procedure](experiences/tuna/README.md#switch-an-existing-roost-install). The status snapshot below is from before those additions and does not prove image publication or a successful boot.

`guppy:tuna` pins the signed native package, which starts only GDM. Its promotion hold ended on 2026-12-10. Three builds in a row passed the Desktop contract and a Gate GDM login on the signed candidate image.

<!-- build-status:start -->

_Each cell reports the newest conclusive main-branch run that asserted it, so a flavor-filtered rebuild does not blank the cells it never scheduled. This table omits cancelled runs. **Latest run** names the variant's newest conclusive run. A green cell has a successful promotion to the published tag. **Failed** means that a job ran and failed. **Not reached** means that no recent run asserted the cell, usually because an earlier stage stopped it._

| Variant | Green image cells | Latest run | Failing | Not reached |
| :--- | ---: | :--- | :--- | :--- |
| 🐠 `yellowfin` | **20/20** | [❌ 2027-01-01](https://github.com/tuna-os/tunaOS/actions/runs/53174298078) | — | — |
| 🐟 `albacore` | **20/20** | [❌ 2027-01-01](https://github.com/tuna-os/tunaOS/actions/runs/53122241293) | — | — |
| 🍣 `skipjack` | **18/18** | [✅ 2026-12-31](https://github.com/tuna-os/tunaOS/actions/runs/53020383584) | — | — |
| 🎏 `wahoo` | **5/5** | [✅ 2026-12-26](https://github.com/tuna-os/tunaOS/actions/runs/51914803816) | — | — |
| 🎣 `bonito` | **18/18** | [✅ 2027-01-01](https://github.com/tuna-os/tunaOS/actions/runs/53151747872) | — | — |
| 🐦 `hummingbird` | **4/4** | [✅ 2026-12-26](https://github.com/tuna-os/tunaOS/actions/runs/51883287095) | — | — |
| ⛵ `sailfin` | **7/7** | [✅ 2027-01-01](https://github.com/tuna-os/tunaOS/actions/runs/53175546103) | — | — |
| 🌈 `guppy` | **5/6** | [✅ 2027-01-01](https://github.com/tuna-os/tunaOS/actions/runs/53059422240) | — | pantheon |
| 🐉 `bonito-rawhide` | **13/15** | [✅ 2026-12-31](https://github.com/tuna-os/tunaOS/actions/runs/53015149838) | — | niri,niri-nvidia |
| 🪸 `grouper` | **8/9** | [❌ 2026-12-31](https://github.com/tuna-os/tunaOS/actions/runs/53012625957) | — | pantheon |
| 🐟 `stingray` | **6/6** | [✅ 2026-12-27](https://github.com/tuna-os/tunaOS/actions/runs/52077181675) | — | — |
| 🐺 `wolffish` | **7/7** | [✅ 2027-01-01](https://github.com/tuna-os/tunaOS/actions/runs/53115652960) | — | — |
| 🚀 `marlin` | **18/18** | [✅ 2027-01-01](https://github.com/tuna-os/tunaOS/actions/runs/53124598033) | — | — |
| 🐡 `flounder` | **6/6** | [✅ 2027-01-01](https://github.com/tuna-os/tunaOS/actions/runs/53134571089) | — | — |
| ☢️ `flounder-sid` | **8/8** | [✅ 2026-12-31](https://github.com/tuna-os/tunaOS/actions/runs/53021705736) | — | — |

**Sibling image family.** These TunaOS products have their own build systems and release pipelines: BuildStream in their own repositories, Nix for Icefish (which this repository builds from `icefish/`), or snaps for Snapper. They are part of this image matrix, but remain separate from the distro × desktop cell counts and their green criteria. Published OCI references show the latest conclusive build on the build branch of the project, main unless the row names another branch. A green build older than 2 days shows ⚠️ and its age. A row marked local-only has no published image: CI checks its graph only.

| Brand | Image or target | Project | Desktop | Availability | Latest build |
| :--- | :--- | :--- | :--- | :--- | :--- |
| <img width="28" alt="" src="https://tunaos.org/img/buildstream/tromso/tromso-logo.svg" /> | `ghcr.io/tuna-os/tromso` | [tromso](https://github.com/tuna-os/tromso) | KDE | Alpha · GHCR OCI reference | [❌ 2027-01-01](https://github.com/tuna-os/tromso/actions/runs/53106918745) |
| <img width="28" alt="" src="https://tunaos.org/img/buildstream/brussels/brussels-logo.svg" /> | `ghcr.io/tuna-os/brussels` | [brussels](https://github.com/tuna-os/brussels) | XFCE | Alpha · GHCR OCI reference | [✅ 2026-12-31](https://github.com/tuna-os/brussels/actions/runs/53042865838) |
| <img width="28" alt="" src="https://raw.githubusercontent.com/tuna-os/ohio/testing/files/tuna/branding/ohio-boot-logo.png" /> | `ghcr.io/tuna-os/ohio` | [ohio](https://github.com/tuna-os/ohio) | Tuna | Alpha · GHCR OCI reference | [✅ 2026-12-31](https://github.com/tuna-os/ohio/actions/runs/53019291821) on `testing` |
| <img width="28" alt="" src="https://tunaos.org/img/buildstream/athens/athens-logo.svg" /> | `ghcr.io/tuna-os/athens` | [athens](https://github.com/tuna-os/athens) | Pantheon | Experimental · GHCR OCI reference, testing tag only | [✅ 2026-12-31](https://github.com/tuna-os/athens/actions/runs/53024994130) on `bst` |
| <img width="28" alt="" src="https://tunaos.org/img/icefish/icefish-logo.svg" /> | `ghcr.io/tuna-os/icefish` | [icefish](icefish/) | GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna | Experimental · GHCR OCI reference, one tag per desktop; no ISO, no automatic rollback | [✅ 2027-01-01](https://github.com/tuna-os/tunaOS/actions/runs/53184453319) |
|  | `ghcr.io/tuna-os/snapper` | [snapper](snapper/) | GNOME, KDE, XFCE, COSMIC, Niri, Tuna, Pantheon | Experimental · GHCR OCI reference, one tag per desktop; downstream snapd patch; no ISO | [✅ 2027-01-01](https://github.com/tuna-os/tunaOS/actions/runs/53168015454) |

**Built 163/167 · composite green 160/167 (97% built)** — The remainder has **0 failures** and **4 never reached** (stale: 15); no job asserted the latter. We show the two values separately. A cell with no job has no test, but it can still work.

**Factory health: 160/167 cells green**

**Install-tested: 115/117 · Lifecycle-tested: 58/61 · Never tested: 22**

**Known regressions: 0 `blocking`, 129 advisory**

**Last full sweep: unknown (unknown)**

The score for composite green uses published cells, per [docs/MATRIX-STATUS.md](docs/MATRIX-STATUS.md). [`.github/green-criteria.yml`](.github/green-criteria.yml) provides the score. Today, these criteria prevent publication: `arch_honesty`, `boots`, `builds`, `desktop`, `no_silent_omissions`, `parity`, `rebuildable`. A cell must satisfy each criterion.

Skipped cells and cells with no test do not count as green. The full per-axis board is [docs/MATRIX-STATUS.md](docs/MATRIX-STATUS.md). This snapshot of CI shows one point in time. It does not promise a support tier.

<!-- build-status:end -->

## Get started

- **Make a USB installer:** [Escape Hatch](https://github.com/tuna-os/escape-hatch#download), the desktop app for Windows, macOS and Linux
- **Build an ISO in your browser:** [🛠️ iso.tunaos.org](https://iso.tunaos.org) ([guide](https://tunaos.org/docs/iso-builder))
- **Move from Windows (no USB drive needed):** [Escape Hatch](https://github.com/tuna-os/escape-hatch#download), "Move this computer to TunaOS"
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

## Sponsors

[AWS](https://aws.amazon.com/blogs/opensource/aws-promotional-credits-open-source-projects/) supports TunaOS builds with cloud credits through its Open Source Credits Program.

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
