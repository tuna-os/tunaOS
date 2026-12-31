# tunaOS Roadmap

**Last updated**: 2026-12-30 (Q4 outcomes assessed and Q1 2027 priorities proposed — #6491) | **Maintainer**: tuna-os (hanthor)

---

## Mission

Bring a modern, cloud-native experience to the Enterprise Linux Desktop. tunaOS provides OCI-based, image-mode Fedora/AlmaLinux desktops with out-of-the-box developer tooling, GPU support, and immutable infrastructure patterns.

---

## Delivery priority: one-config reference journey

The near-term outcome is a repeatable branded Yellowfin/RPM and Grouper/APT
installation from one fork-owned config. See the [delivery plan](docs/FORK-DELIVERY.md)
and [tracking epic #3474](https://github.com/tuna-os/tunaOS/issues/3474) for the
six priorities, dependencies and acceptance gates. Finish the two reference
journeys before expanding scope. Generated exact-image evidence owns test
status; a planned outcome or a green draft PR is not a shipped result.

---

## Current Status (December 2026)

### Active Variants

| Variant | Base | Desktops | Status |
|---------|------|----------|--------|
| Yellowfin | AlmaLinux Kitten 10 | GNOME, KDE, COSMIC, Niri, XFCE | Beta |
| Albacore | AlmaLinux 10 | GNOME, KDE, COSMIC, Niri, XFCE | Beta |
| Skipjack | CentOS Stream 10 | GNOME, KDE, COSMIC, Niri, XFCE | Beta |
| Bonito / Bonito Rawhide | Fedora 44 / Rawhide | GNOME, KDE, COSMIC, Niri, XFCE | Beta |
| Sailfin | openSUSE Tumbleweed (rolling) | GNOME, KDE, COSMIC, Niri, XFCE | Beta |
| Guppy | Gentoo Linux (source-based) | GNOME, KDE, XFCE; Pantheon held from promotion | Beta |
| Grouper | Ubuntu 26.04 | GNOME, KDE, COSMIC, XFCE | Beta (RFC 010) |
| Stingray | Ubuntu interim (non-LTS, rolling) | Base, GNOME, KDE, COSMIC, XFCE | Experimental, dispatch-only (see #3252) |
| Marlin | Arch Linux (rolling), CachyOS overlay | GNOME, KDE, COSMIC, Niri, Pantheon, XFCE | Beta |
| Flounder / Flounder Sid | Debian 13 Trixie / Sid | KDE, XFCE (Sid also GNOME) | Beta |
| Hummingbird | Fedora Hummingbird (container-native bootc) | Base, GNOME, COSMIC | Experimental (see #1341) |
| Gurnard | Ubuntu 24.04 Noble | Base, Pantheon | Retired 2026-12-04: Pantheon moved to marlin (#4731); tags frozen |
| Wahoo | Fedora ELN (EL11 preview, rolling) | Base, GNOME, KDE, COSMIC | Experimental; builds enabled again since 2026-12-24 — base/GNOME/KDE **Gate-green and published** 08-27; COSMIC builds but Promote is held behind a Gate blocked by an AWS GPU vCPU quota of 0. No working H.264/H.265 on this base (fedora-eln/eln#214, desktops #2048) |
| Wolffish | Wolfi (rolling) | Base, GNOME, KDE, COSMIC, Niri, XFCE | Experimental, nightly since 2026-12-23 (see #5345) |

**Status terms** follow [VARIANT-LIFECYCLE.md](VARIANT-LIFECYCLE.md): `Mature`
means GA, `Beta` means published for testing on tunaos.org/download. This
table is the canonical per-variant status; tunaos.org wiki and blog copy must
track it. Notably **Bonito is Beta** (GA tracked in [#272](https://github.com/tuna-os/tunaos/issues/272)) — it is neither "Production" nor "Experimental".

`Mature` is an all-cells claim: every advertised desktop, edition, and
supported architecture for that variant must have the evidence ledger required
by [VARIANT-LIFECYCLE.md](VARIANT-LIFECYCLE.md). A passing GNOME/default cell
does not promote the other cells. Promotion or a deliberate narrower support
claim must link the per-cell boot-gate, LUKS-E2E, desktop-contract, and
user-install evidence in its PR.

> **Experimental**: Hummingbird, Wahoo, Stingray and Wolffish. The admission
> record in [VARIANT-LIFECYCLE.md](VARIANT-LIFECYCLE.md) holds the owner, tracker
> and capacity decision for each. Hardware and kernel profiles (e.g.
> `bonito:gnome-t2`, Apple Silicon Asahi, HWE) are in scope under the same gate
> (#1270), and rebuild-based variants must satisfy the rebuild-config
> completeness precondition (#1763).

<!-- BEGIN GENERATED — scripts/gen-platform-coverage.py -->

### Platform Coverage Matrix

`scripts/gen-platform-coverage.py` makes this matrix from [`tunaos.toml`](./tunaos.toml). It records the desktop/platform combinations the image factory commits to build; it does not infer support from registry tags.

- **S — Supported:** an active cell for a standard OCI image (`build_image: true`). Runtime evidence and current failures remain visible in [MATRIX-STATUS.md](docs/MATRIX-STATUS.md).
- **E — Experimental:** an active Apple Silicon/Asahi cell. The boot chain has static verification, but the installer and real-hardware gates have not graduated it.
- **U — Unsupported:** no active image cell and no release or maintenance commitment.

| Variant | x86_64 | aarch64 | Apple Silicon (M1/M2, Asahi) |
|---|---|---|---|
| **yellowfin** | **S:** GNOME, KDE, COSMIC, Niri, XFCE, Tuna; <br>**U:** Pantheon | **S:** KDE, Niri; <br>**U:** GNOME, COSMIC, XFCE, Pantheon, Tuna | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **albacore** | **S:** GNOME, KDE, COSMIC, Niri, XFCE, Tuna; <br>**U:** Pantheon | **S:** KDE, Niri; <br>**U:** GNOME, COSMIC, XFCE, Pantheon, Tuna | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **skipjack** | **S:** GNOME, KDE, COSMIC, Niri, XFCE, Tuna; <br>**U:** Pantheon | **S:** KDE, Niri; <br>**U:** GNOME, COSMIC, XFCE, Pantheon, Tuna | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **wahoo** | **S:** GNOME, KDE, COSMIC, Tuna; <br>**U:** Niri, XFCE, Pantheon | **S:** GNOME, KDE, COSMIC; <br>**U:** Niri, XFCE, Pantheon, Tuna | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **bonito** | **S:** GNOME, KDE, COSMIC, Niri, XFCE, Tuna; <br>**U:** Pantheon | **S:** GNOME, KDE, COSMIC, Niri, XFCE; <br>**U:** Pantheon, Tuna | **E:** GNOME; <br>**U:** KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **hummingbird** | **S:** GNOME, COSMIC, Tuna; <br>**U:** KDE, Niri, XFCE, Pantheon | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **sailfin** | **S:** GNOME, KDE, COSMIC, Niri, XFCE, Tuna; <br>**U:** Pantheon | **S:** GNOME, KDE, COSMIC, Niri, XFCE; <br>**U:** Pantheon, Tuna | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **guppy** | **S:** GNOME, KDE, XFCE, Pantheon, Tuna; <br>**U:** COSMIC, Niri | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **bonito-rawhide** | **S:** GNOME, KDE, COSMIC, Niri, XFCE, Tuna; <br>**U:** Pantheon | **S:** GNOME, KDE, COSMIC, Niri, XFCE; <br>**U:** Pantheon, Tuna | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **grouper** | **S:** GNOME, KDE, COSMIC, XFCE, Tuna; <br>**U:** Niri, Pantheon | **S:** GNOME, KDE, XFCE; <br>**U:** COSMIC, Niri, Pantheon, Tuna | **E:** GNOME; <br>**U:** KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **stingray** | **S:** GNOME, KDE, COSMIC, XFCE, Tuna; <br>**U:** Niri, Pantheon | **S:** GNOME, KDE, XFCE; <br>**U:** COSMIC, Niri, Pantheon, Tuna | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **wolffish** | **S:** GNOME, KDE, COSMIC, Niri, XFCE, Tuna; <br>**U:** Pantheon | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **marlin** | **S:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna | **S:** GNOME, KDE, COSMIC, Niri, XFCE, Tuna; <br>**U:** Pantheon | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **flounder** | **S:** KDE, XFCE, Tuna; <br>**U:** GNOME, COSMIC, Niri, Pantheon | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |
| **flounder-sid** | **S:** GNOME, KDE, XFCE, Tuna; <br>**U:** COSMIC, Niri, Pantheon | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna | **U:** GNOME, KDE, COSMIC, Niri, XFCE, Pantheon, Tuna |

#### Platform parity commitment

Standard aarch64 support is a per-variant commitment, not a claim that every desktop works on every base. The flavor-equality mandate applies to cells marked **S**; it does not turn a missing package stack into a supported cell.

Apple Silicon has **2 active experimental desktop cell(s)**, all derived from enabled `*-asahi` flavors. GNOME is the only Apple Silicon target for a desktop now. KDE, COSMIC, Niri, XFCE, Pantheon, and Tuna are **U — Unsupported** on Apple Silicon, with no parity date or release commitment. Gates control expansion. First, GNOME must pass a gate for boot and session on a real Mac, and the installer must ship. Then each additional desktop needs its own enabled `-asahi` flavor and the same static and hardware evidence.

The scheduled Asahi sweep can continue to inspect old tags after a build cell is disabled. A tag or sweep entry is historical test inventory, not support. See [the hardware tiers for Asahi CI](docs/ASAHI-HARDWARE-TIERS.md) for the missing hardware evidence.

<!-- END GENERATED — scripts/gen-platform-coverage.py -->

### Proposed flavors

| Flavor | Owner | Stage | Acceptance / tracker |
|--------|-------|-------|----------------------|
| Azure Linux 4.0, headless `base` only (amd64 first; arm64 follows once `to-disk` and the aarch64 repo are shown to work) | @hanthor | Proposal, experimental tier, dispatch-only; maintainer decision on #4086 (2026-10-30). Capacity: 1 image cell; 0 ISO; LUKS cell only if `luks_e2e` is on, which needs a sign-off on the tracker before any workflow lands | Base pinned by digest, builds from the PR head, passes `bootc container lint`, boots under Corral and reaches `TUNAOS_BASE_CONTRACT_OK`. No desktop until a sanctioned package source carries `gnome-shell`/`gdm`/`nautilus`. [docs/AZURELINUX.md](docs/AZURELINUX.md); tracker [#4086](https://github.com/tuna-os/tunaos/issues/4086), children #4376 (docs) |
| Marlin Tuna Desktop, formerly Roost (amd64, rolling) | @hanthor | Proposal, best effort; capacity confirmed and signed served `tuna-desktop` package install verified 2026-10-09 (tunaos-packages run 37881967008); experimental image build enabled; flavor renamed `roost` → `tuna` after [tuna-desktop#536](https://github.com/tuna-os/tuna-desktop/pull/536); the old `marlin:roost` tag remains frozen at its last published image and is no longer updated | Signed Tideforge `tuna-desktop` package, GDM session picker, desktop contract and VM boot, then GHCR publication and bootc switch; [#2990](https://github.com/tuna-os/tunaOS/issues/2990), [upstream #69](https://github.com/tuna-os/tuna-desktop/issues/69). One image/boot cell; no new ISO or LUKS cells. |

### Build Health

Read current status from the generated pages, not from this file:
[MATRIX-STATUS.md](docs/MATRIX-STATUS.md) for each cell and
[build-health.json](docs/build-health.json) for the public feed.

Measured 2026-12-30, from the matrix refresh of that day:

- **Images**: 151 of 164 published cells are composite-green. Composite green
  does not include the installer test.
- **Installer**: 15 of the 72 cells with an installer test are proven at their
  published image. 60 passed in their newest run, on that image or an older one.
- **Releases**: the five desktop streams last published together on 2026-12-29.
  Nothing was published from 2026-10-24 to 2026-12-01. See the Q4 outcome below.
- **Downloads**: TunaOS publishes no ISO since 2026-12-06. Users build install
  media in the browser or in Escape Hatch, from the images on GHCR
  ([R2 exit](docs/r2-exit.md)).

The August 2026 CI outage (#1570) and ISO recovery (#543) are history; the Q3
table keeps their outcomes.

### Community

- Pre-Q4 Baseline (2026-08): 56 stars, 3 forks (API), 0 GitHub Release downloads, 0 external production adopters (ADOPTERS.md)
- CONTRIBUTING.md, SECURITY.md, CODE_OF_CONDUCT.md published (June 2026)
- Discussions enabled
- Multi-agent development active (architect, guide, sec-check, quality, CI, outreach)
- 34+ community outreach issues filed; product-readiness gate (#563) resolved
- Q4 close (2026-12-30): 71 stars, 9 forks (API), 0 external production adopters and 0 external evaluation entries ([ADOPTERS.md](ADOPTERS.md))
- Adoption metrics (#1174): the [first public snapshot](docs/adoption-metrics/snapshots/2026-10-22.md) is in the repository. The November and December runs passed, but their output exists only as workflow artifacts. The [runbook](docs/adoption-metrics/README.md) names the inputs that the owner must supply.
<!-- BEGIN GENERATED — scripts/gen-roadmap-coverage.py -->

- 🟡 **Per-repo ROADMAP coverage — 37 of 49 active repos (76%)**, measured 2026-11-13 by [`scripts/gen-roadmap-coverage.py`](./scripts/gen-roadmap-coverage.py).
  Scope is every non-archived, non-private repo in the `tuna-os` org. A repo counts as
  planned when `ROADMAP.md` is at the root of its **default branch**. Archived repos are out
  of scope because nobody can add a plan to a read-only repo.

  **Planned (37)**: `.github`, `bluefin-cli`, `blueshell`, `bootc-installer`, `bootc-migrate`, `bootsahi`, `branding`, `brussels`, `bst-ci`, `changelog-action`, `compass`, `corral`, `docs`, `dualcut`, `fisherman`, `flatpak-index`, `gnome-hive-monitor`, `gtk-office-suite`, `hive`, `homebrew-tap`, `iced`, `iso-builder`, `mandelbrot`, `mariner`, `postcard`, `protota`, `quickcast`, `remora`, `scoop-bucket`, `spindle`, `tacklebox`, `Tavern`, `tromso`, `tuna-desktop`, `tunaOS`, `tunaos-packages`, `wootc`.

  Counted on a non-`main` default branch: `blueshell` on `ptyxis-port`, `bootc-installer` on `dev`, `changelog-action` on `master`, `fisherman` on `dev`, `hive` on `v4`, `iced` on `master`, `mariner` on `master` — these are the repos' own default branches, not strandings.

  **Unplanned (12)**: `athens`, `ccleft`, `flatpark`, `hive-operator`, `libcosmic`, `lifafa`, `PaperWM`, `proton-unofficial-sdk`, `rdocx`, `rust-atomicwrites`, `tuna-mail`, `tuta-unofficial-sdk`. Tracked by #2820.

<!-- END GENERATED -->
- ⚪ **"First external contributor" claim retracted (#1317, corrected 2026-08-13)**: the shimonenator commits (EL10/OBS design fixing #777, image-factory completion gate) are **not** a human contribution — maintainer confirmed the account is misattributed by GitHub because the Google Antigravity agent is listed as commit author; `git log` shows `commit.author.name: antigravity` on every one of that account's commits. **Superseded 2026-08-14**: the **first external human contributions landed and merged the same day** — docs #234 (QEMU/KVM guide, dchaudhari7177) and docs #239 (Gurnard Pantheon fix, Elonon901001), both verified human GitHub accounts (created 2022, real-name profiles). These are docs-repo contributions, not core-code: bus-factor risk (#1095) for core repos is unchanged, but the onboarding loop (seed → PR → merge) is now demonstrably end-to-end, which materially strengthens the Hacktoberfest seeding case (#1537).

- 🟡 **Flavor equality mandate (08-11)**: maintainer directive #1315 — all supported flavors are equal tiers; GNOME-first framing and cadence to be retired (#1316)

---


### Per-repo roadmaps

Every active repo in the `tuna-os` org is expected to carry its own `ROADMAP.md`
at the repo root on its default branch. This file plans tunaOS the image; it is
not a place for package, installer, or ecosystem repos to state their milestones.
New repos scaffolded from the `.github` project-starter template start with one
([tuna-os/.github#13](https://github.com/tuna-os/.github/pull/13)).

Before launching a shipped product or distribution channel (Flatpak/Flathub,
binary release, or package-manager entry), its repository must have a root
`ROADMAP.md` on its default branch. This includes desktop tools, shared
infrastructure, and package-manager integrations. The release PR must link the
roadmap and its launch-blocking issues; a roadmap's presence alone does not
establish product readiness. See the [contributor release check](CONTRIBUTING.md#roadmap-before-launch).

Keep branding's project goals and consumer release contract in the
[branding roadmap](https://github.com/tuna-os/branding/blob/main/ROADMAP.md).

For the three repositories named in [#2927](https://github.com/tuna-os/tunaos/issues/2927),
use their local plans and tracking issues rather than duplicating milestones here:

- [mariner roadmap](https://github.com/tuna-os/mariner/blob/master/ROADMAP.md)
  and [planning tracker #123](https://github.com/tuna-os/mariner/issues/123).
- [hive roadmap](https://github.com/tuna-os/hive/blob/v4/ROADMAP.md)
  and [planning tracker #106](https://github.com/tuna-os/hive/issues/106).
  App permission changes remain owner-only work ([#1557](https://github.com/tuna-os/tunaos/issues/1557)).
- [scoop-bucket roadmap](https://github.com/tuna-os/scoop-bucket/blob/main/ROADMAP.md)
  and [planning tracker #64](https://github.com/tuna-os/scoop-bucket/issues/64).

Coverage is **measured, not asserted**. The block in [Community](#community) is
regenerated by [`scripts/gen-roadmap-coverage.py`](./scripts/gen-roadmap-coverage.py)
— run it rather than editing the numbers by hand, and see its docstring for the
two rules that decide the count (which repos are in scope, and where the file has
to live). Do not gate pull requests on `--check`: coverage moves when *another*
repo gains a roadmap, so a byte-exact gate fails unrelated PRs. `--check-structure`
catches the thing a PR can actually break — a hand-edit inside the generated block.

See [SECURITY.md](./SECURITY.md) for vulnerability reporting.

---
*Generated by strategist agent at ACMM L6. Updated 2026-08-11 for flavor equality mandate (#1315) + first external contributor (#1317). Signed-off-by: hanthor-hive-agent[bot] <290068839+hanthor-hive-agent[bot]@users.noreply.github.com>*

## Q2 2026 (April–June) — "Stabilize" ✅ COMPLETE

**Theme**: Fix CI, land strategic documentation, ship Redfin alpha.

**Result**: 11/12 goals completed. ISO publishing regressed (#543). Redfin alpha carried to Q3.

| Goal | Status | Issue |
|------|--------|-------|
| CI build reliability ≥80% | ✅ Done | #226, #314, #448 |
| ISO E2E tests passing | ✅ Done | #227 (ISOs building) |
| ISO publishing restored | ✅ Done | #229 (⚠️ regressed: see #543) |
| CONTRIBUTING.md published | ✅ Done | #268 (PR #319) |
| SECURITY.md published | ✅ Done | #269 (PR #319) |
| CODE_OF_CONDUCT.md published | ✅ Done | #270 (PR #319) |
| ROADMAP.md published | ✅ Done | #267 |
| Redfin (RHEL 10) alpha | 🟡 Carried to Q3 | — |
| Security hardcoded creds removed | ✅ Done | #318, #359 |
| SELinux enforcing | ✅ Done | #318, #322 |
| ublue-os/packages COPR eliminated | ✅ Done | #436 |
| projectbluefin/actions adopted | ✅ Done | #440–441 |
| arm64 builds passing | ✅ Done | #448 |

---

## Q3 2026 (July–September) — "Expand" CLOSED

**Theme**: Expand variant coverage, harden architecture, grow community.

**Quarter close (2026-10-23)**: the 2026-08-22 checkpoint decision sheet was
never signed; tracker #1299 was closed on 2026-09-24. The final Q3 record below
therefore uses merged artifacts and repository evidence, not the unsigned
STAFF/DESCOPE recommendations. Bonito completeness and Redfin's local-build
alpha shipped, RFC/ADR governance landed, and release-stream parity is now an
enforced gate. Work that still lacks its product evidence is carried into the
Q4 gates rather than left behind an elapsed checkpoint date.

| Goal | Owner | Tracking | Status |
|------|-------|----------|--------|
| **Fix ISO downloads** | ci-maintainer | #543, #561 | ✅ Done — downloads verified working (R2, 08-07) |
| Bonito (Fedora 44) completeness | ci-maintainer | #272 | Delivered — #272 closed 2026-10-11 after clean scheduled builds and ISO publication were recorded. Bonito remains **Beta** in the canonical variant table until an explicit [VARIANT-LIFECYCLE.md](VARIANT-LIFECYCLE.md) promotion records all-cell evidence |
| Redfin (RHEL 10) alpha | ci-maintainer | #609, #1123 | Delivered as a reproducible local-build alpha; #1123 closed 2026-10-11. Public CI and publication remain out of scope because RHEL redistribution and RHSM credentials are unavailable to the public runners; see [docs/rhel-setup.md](docs/rhel-setup.md) |
| Ship KDE, COSMIC, Niri, XFCE variants | ci-maintainer | #285, #1254, #2550 | Published; tier-1 stream parity is enforced by PR #2959. A partial release day now fails the cross-stream gate instead of passing silently |
| GitHub Releases page carries ISO assets | ci-maintainer | #1106 | ✅ Verified 08-09 — `gnome-20260809` published with assets; cadence resumed |
| Release-cadence health gate (no silent skip) | ci-maintainer | #1147, #2550 | Delivered — per-stream lookup failures fail closed, and PR #2959 requires every tier-1 stream to publish the same dated release with its required assets |
| Containerfile deduplication | architect | #305 | ✅ Done |
| Hardcoded registry → configurable | architect | #304 | ✅ Done |
| Justfile modular decomposition | architect | #308 | ✅ Done |
| Migration guide (Silverblue/Kinoite/UB) | guide | #273 | ✅ Done (MIGRATION.md) |
| mdBook → tunaos.org centralized | guide | — | ✅ Done |
| Versioning policy documented | strategist | #274 | ✅ Done (VERSIONING.md, date-based + tiers) |
| **External contributor onboarding / Hacktoberfest 2026** | guide / strategist | #1537, #1780, #2304 (#1331 closed) | 🟡 In progress — **09-02 live census: 6 contributable GFI org-wide (tunaos 3, docs 2, spindle 1), below the threshold of 8** and the 10–15 launch target; only 4 carry both `good first issue` and `help wanted`. docs fell from 9 to 2 because six curated tasks were closed by the project's own agent PRs (docs#349–352) between 08-30 and 09-02 (#2304); all three tunaos seeds are the same task type. **Zero curated GFI** in protota, wootc, gtk-office-suite, tunaos-packages, corral and iso-builder; `bootc-installer` is unblocked (#1531 closed, issues enabled) but unseeded. #1331 is closed; live trackers are #1537 (seeding rate), #1780 (composition) and #2304 (consumption). Dated census in [docs/HACKTOBERFEST-2026.md](docs/HACKTOBERFEST-2026.md) |
| Weekly boot report as build gate | ci-maintainer | #989 | 🟡 In progress |
| Outreach sequencing | strategist | #563 | ✅ Done (gate lifted) |
| Populate Q3 milestone | strategist | #562 | ✅ Done (2026-08-08, 9 issues) |
| **User-proven ISO installs roadmap** | ci-maintainer | #763 | 🟡 In progress (Phase 1 baseline dispatched #761; GUI gate #577) |
| **Apple Silicon (Asahi Linux) support** | architect / ci-maintainer | #781 | 🟡 In progress (Bonito & Grouper 36/36 verified #776; D0–D4 installer track active) |
| **Desktop and release parity** | packaging / ci-maintainer | #1294, #2550 | Closed — the size-only desktop finding in #1294 was retired in favor of the release contract in #2550; PR #2959 merged 2026-10-15 with a cross-stream parity job and regression tests. Per-cell installation evidence remains a Q4 lifecycle gate |
| **Q3 checkpoint (08-22): staff or descope #272/#1123/#1093/#1094** | strategist | #1299 | Closed without a signed decision record on 2026-09-24. Final evidence: #272 and #1123 closed 2026-10-11; RFC lifecycle #1093 and ADR coverage #1094 closed 2026-09-24 |
| **Flavor equality mandate (docs wording + cadence parity)** | strategist | #1315, #1254, #2550 | Delivered for release cadence — #1254/#1316 closed and PR #2959 enforces equal dated assets across GNOME, KDE, COSMIC, Niri, and XFCE |
| **NVIDIA flavor family** | ci-maintainer | #1383 | Q3 tracker closed 2026-09-24. NVIDIA publication is judged by the same release and per-cell qualification gates as every other advertised flavor; it is not an exception to flavor equality |
| **Windows conversion channel (wootc)** | wootc maintainer | #1988; wootc#221, wootc#222 | Moved out of this repository's roadmap: #1988 was closed 2026-09-24 with the maintainer decision that wootc work belongs in `tuna-os/wootc`. The Q4 scope boundary and current external gates are recorded below |
| **Flatpak remote ownership and production drift gate** | strategist / accountable remote owner to be named | #2922, #2921; [flatpak-index ROADMAP](https://github.com/tuna-os/flatpak-index/blob/main/ROADMAP.md) | Q3 exit requirement: record the owner and production source in both flatpak-index and docs; define publish-to-availability freshness SLO, incident ownership and rollback; measure catalog, digest, architecture and metadata drift from the served endpoint. Ownership decision precedes Q4 publisher consolidation |
| **Homebrew channel ownership, currency and validation** | strategist / tap and upstream publisher owners | #2922; [homebrew-tap#12](https://github.com/tuna-os/homebrew-tap/issues/12), [#7](https://github.com/tuna-os/homebrew-tap/issues/7); [ROADMAP](https://github.com/tuna-os/homebrew-tap/blob/main/ROADMAP.md) | Q3 exit requirement: each supported entry has an authoritative release source and working publisher or named manual owner; eligible releases reach the tap or receive a visible exception within 48 hours. Resolve publisher credentials through an org admin and explicit package admission; producer-consumer URL, checksum and install validation gates Q4 currency automation |
| **Scoop channel launch and release drift gate** | strategist / bucket and producer owners | #2922; [scoop-bucket#4](https://github.com/tuna-os/scoop-bucket/issues/4), [#14](https://github.com/tuna-os/scoop-bucket/issues/14); [ROADMAP](https://github.com/tuna-os/scoop-bucket/blob/main/ROADMAP.md) | Q3 exit requirement: name publication owner and least-privilege credential model; publish and validate bluefin-cli Windows amd64/arm64 manifest; prove clean Windows bucket-add/install/version journey; make stable-release drift beyond 24 hours owner-visible. Launch evidence precedes Q4 channel expansion |
| **Package sourcing policy (system-repos/tideforge-first + allowlist)** | strategist / sec-check | #1319, #1323; [PACKAGE-SOURCING.md](PACKAGE-SOURCING.md) | Policy and cross-family audit delivered: DNF/COPR audited 2026-08-13; apt, Arch, openSUSE, and Gentoo follow-up added 2026-08-31; CI blocks newly introduced unapproved sources. Formal allowlist decisions, remaining migrations, and final source-graph attestation carry into Q4 |

---

## Q4 2026 (October–December) — "Mature" CLOSED, claim not met

**Theme**: Enterprise readiness, community governance, ecosystem integration.

**Quarter close (assessed 2026-12-30)**: tunaOS cannot claim "Mature". The
[Q4 definition](docs/Q4-MATURE-DEFINITION.md) needs every condition to hold, and
these do not: installer qualification for each advertised cell, one external
production adopter, a signed SBOM on every image, proven org-wide dependency
freshness, and an enforced lifecycle policy. Milestone #3 shows 11 closed
trackers and 0 open ones. That count is not evidence, and several of those
trackers were closed as not planned.

"Met" means that the exit criterion has the named evidence. "Carried over" means
that it does not, and the goal moves to the Q1 2027 table.

| Goal | Outcome | Evidence on 2026-12-30 |
|------|---------|------------------------|
| Tacklebox decoupling | **Met** | `image-versions.yaml` holds the only pin; no workflow overrides it. [TACKLEBOX-CONTRACT.md](docs/TACKLEBOX-CONTRACT.md) |
| Upstream snapshot automation | **Met** | `snapshot-upstreams.yml` ran every week and opens a refresh PR. The last run passed ([52373807860](https://github.com/tuna-os/tunaOS/actions/runs/52373807860)). It was red for three weeks, 2026-11-16 to 2026-11-30 |
| Branch protection + required CI | **Met** | Ruleset 10437561 requires `Lint`, `Unit Tests`, `Ratchet`, `zizmor` and `gnome-setup series builds`. PR #6486, from an account with no bypass, passed the merge queue ([Lint](https://github.com/tuna-os/tunaOS/actions/runs/52770952510), [Test](https://github.com/tuna-os/tunaOS/actions/runs/52770952787)) |
| Release automation | **Met**, with an outage | All five streams published together in each of the four weeks from 2026-11-30, latest `gnome-20261229`. Before that, every run from 2026-10-24 to 2026-11-30 failed (#4427) and left 190 drafts; a8ef71a6 fixed it. Niri also missed 2026-12-17 to 2026-12-21. Install qualification is judged in its own row |
| Adoption metrics | **Met**, with gaps | The [2026-10-22 snapshot](docs/adoption-metrics/snapshots/2026-10-22.md) merged on 2026-10-24, before the 2026-11-01 deadline. It has no R2, pageview, contributor or adoption-call figures. The [November](https://github.com/tuna-os/tunaOS/actions/runs/41321570389) and [December](https://github.com/tuna-os/tunaOS/actions/runs/46822998727) snapshots are not in the repository; the November artifact expires on 2027-01-30 |
| Issue triage policy | **Met** | [TRIAGE-POLICY.md](TRIAGE-POLICY.md) |
| Redfin (RHEL 10) local-build alpha | **Met** | [docs/rhel-setup.md](docs/rhel-setup.md); public CI is out of scope |
| Fedora base readiness | **Met** as a policy | [FEDORA-BASE-POLICY.md](docs/FEDORA-BASE-POLICY.md). [Fedora 45 shipped](https://fedoramagazine.org/announcing-fedora-linux-45/) in November and Bonito still builds on Fedora 44, so Q1 carries the transition |
| Installer qualification, and flavor equality of installs | **Not met**, carried over | 15 of 72 tested cells are proven at their published image; the other 92 published cells have no installer test ([MATRIX-STATUS.md](docs/MATRIX-STATUS.md)). No Yellowfin or Albacore cell is in the 15: their tested desktops passed in the newest run (2026-12-27), but the tested image is not the published one or cannot be compared with it |
| Image-based installer for every desktop | **Not met**, carried over | [ADR 0018](docs/adr/0018-image-installer-suite-and-fisherman-retirement.md) needs 14 green nightlies in a row. None of the 28 scheduled runs from 2026-12-03 to 2026-12-30 was green (26 failed, 2 cancelled). The newest, [52770736968](https://github.com/tuna-os/tunaOS/actions/runs/52770736968), failed at runner setup and tested no cell |
| Adoption evidence | **Not met**, carried over | 0 external production adopters in [ADOPTERS.md](ADOPTERS.md). This alone blocks the "Mature" claim. #3305 was closed as not planned |
| Package signing / SBOM | **Not met**, carried over | 181 of 243 published platform images had a signed SPDX attestation on GHCR. The 62 without one are most of `bonito`, `grouper`, `stingray`, `wahoo` and `wolffish`, and `albacore:gnome-nvidia-hwe`. An image built that day can still be waiting for its attestation run |
| Supply chain hardening | **Not proven**, carried over | The policy and its CI check exist here ([DEPENDENCY-FRESHNESS.md](docs/DEPENDENCY-FRESHNESS.md)). Nothing measures Renovate health across the org, and this review read only this repository |
| Package sourcing policy | **Not met**, carried over | New unapproved sources are blocked in CI. The 2026-11-15 deadline passed with no sign-off. The maintainer decided on 2026-12-30, but images still use rejected niri COPRs and two sources that need a signature fix ([PACKAGE-SOURCING.md](PACKAGE-SOURCING.md)) |
| Variant lifecycle policy | **Not met**, carried over | [VARIANT-LIFECYCLE.md](VARIANT-LIFECYCLE.md) still says DRAFT, and its admission record has flavors "held pending capacity sign-off" |
| Bonito (Fedora 44) promotion | **Not met**, carried over | Bonito is still Beta. No promotion PR records the all-cell evidence |
| Community governance model | **Not met**, carried over | [GOVERNANCE.md](docs/GOVERNANCE.md) merged on 2026-09-02, but [CONTRIBUTING.md](CONTRIBUTING.md) does not link to it and it has no contribution ladder. Both are in the exit criterion |
| tromso first stable release | **Not met**, carried over | The README lists tromso as Alpha. tromso#83 is closed, and [tromso#279](https://github.com/tuna-os/tromso/issues/279) recorded that it closed with no release cut |

**Not assessed here**: Windows conversion (wootc) and the Flatpak, Homebrew and
Scoop channels (#2922). Their evidence is in their own repositories, so their
Q3 gates stay open until those roadmaps are refreshed.

---

## Q1 2027 (January–March) — "Prove what we ship"

**Status**: the maintainer approved these priorities and their order on
2026-12-30. An approved row sets direction. It does not authorize a publish, and
each piece of work still needs its own tracker.

| # | Priority | Owner | Tracker | Blocker | Next action | Exit evidence |
|---|-------------------|-------|---------|---------|-------------|------------------------|
| 1 | Installer qualification and the image-based installer | architect / ci-maintainer | [#4905](https://github.com/tuna-os/tunaos/issues/4905), [#3380](https://github.com/tuna-os/tunaos/issues/3380), [#3474](https://github.com/tuna-os/tunaos/issues/3474) | A nightly image rebuild withdraws the proof for a cell until the next installer run | Get one green nightly, starting with the two reference journeys (Yellowfin and Grouper) | 14 green nightlies in a row for the promoted cells |
| 2 | First external production adopter | Hive | [#6514](https://github.com/tuna-os/tunaOS/issues/6514) | Needs a real user who consents to be named | List the leads and draft the outreach; the maintainer sends anything that goes to another organization | One verifiable entry in ADOPTERS.md |
| 3 | SBOM attestation on every published image | sec-check | None open (#1187 closed) | Cause of the 62 gaps is not diagnosed | Find why five variants miss attestation, then add a scheduled coverage check | The check reports no missing platform image |
| 4 | Bonito promotion and the Fedora 45 base | ci-maintainer | None open (#272, #1171 closed) | None known | Move the `bonito` base to Fedora 45 with the checklist in [FEDORA-BASE-POLICY.md](docs/FEDORA-BASE-POLICY.md), then collect the all-cell evidence | A promotion PR with the evidence ledger |
| 5 | Policy close-out: lifecycle, package sources, governance | strategist / sec-check | None open (#1175, #1319, #1168 closed) | Two sources need a signature fix; the niri COPRs need Tideforge packages | Fix the CachyOS and openSUSE Virtualization signature checks, plan the niri move, audit Packman; link GOVERNANCE.md from CONTRIBUTING.md and add the ladder | No DRAFT label, and no source in use without an admission |
| 6 | Release and metrics reliability | ci-maintainer | None open (#4427 closed) | None known | Decide on the 190 drafts; commit the monthly snapshots | No missed stream for four weeks; a snapshot in the repository each month |
| 7 | Org-wide dependency freshness | sec-check | None open (#1193 closed) | None known | Clear the halted repositories that the weekly Renovate health report lists ([DEPENDENCY-FRESHNESS.md](docs/DEPENDENCY-FRESHNESS.md)) | A report with no halted repository |
| 8 | tromso first stable release | tromso maintainer | None open (tromso#83 closed) | Not assessed here | Set the gate in the tromso roadmap | A stable release in that repository |

**Maintainer decisions, 2026-12-30**

1. The Q1 priorities above are approved.
2. Yellowfin and Albacore move from Mature to Beta until their published images
   are proven. No variant is Mature today.
3. Advertise only the cells that hold installer evidence, then widen the claim.
   [MATRIX-STATUS.md](docs/MATRIX-STATUS.md) says which cells those are.
4. Bonito moves to Fedora 45 before promotion.
5. One external production adopter stays a hard gate for "Mature". Hive looks for
   it.
6. Six third-party source groups are signed off, and the others are rejected or
   deferred, or wait for a fix ([PACKAGE-SOURCING.md](PACKAGE-SOURCING.md#allowlist-current)).
   All seven held flavors stay held
   ([VARIANT-LIFECYCLE.md](VARIANT-LIFECYCLE.md#admission-record)).

---

## Technical Debt Backlog

Items requiring architectural investment before they become blockers:

| Item | Issue | Priority | Effort | Status |
|------|-------|----------|--------|--------|
| Containerfile deduplication | #305 | P1 | L | Done (Q3) |
| Hardcoded container registries | #304 | P1 | M | Done (Q3) |
| Generated workflow cleanup | #311 | P2 | S | Issue closed; outcome not checked in the Q4 review |
| Scanner debt (#299–#302) | various | P3 | S | Not checked in the Q4 review |
| scripts/ vs build_scripts/ consolidation | #310 | P3 | M | Issue closed; outcome not checked in the Q4 review |

---

## How to Contribute

See [CONTRIBUTING.md](./CONTRIBUTING.md) for development setup, build instructions, and PR process.

Priorities listed above — pick an issue labeled `good first issue` or comment on a goal you'd like to own. Contributors are welcome on docs, packaging, and architecture-track issues (#1308 seeds a starter backlog).

---

## Roadmap Governance

This roadmap is maintained by the strategist agent. Propose changes via PR to
this file with an issue reference.

### Quarterly refresh cadence

The strategist coordinates a review of active repositories' roadmaps after
each calendar quarter closes. Each repository's maintainer reviews its local
priorities; contributors can prepare the documentation PR. Complete the review
within seven calendar days of quarter close: **January 7, April 7, July 7, and
October 7 (UTC)**. Also update affected rows when a major milestone lands.

Use the generated Community inventory above to find local roadmaps. At the
[weekly contributor triage](CONTRIBUTING.md#weekly-contributor-triage), check
which refreshes still need a PR or review. An overdue refresh stays on that
agenda until its PR merges; opening a tracker alone does not refresh a roadmap.

For each repository:

1. Read the roadmap on its default branch and check open issues and PRs for
   existing refresh work. Reuse one tracker per repository and link it to the
   coordination issue in this repository. File a local issue only when none
   covers the gap, with acceptance criteria scoped to one documentation PR.
2. Label the closed quarter as historical and the new quarter as current.
   Record completed goals with merged-PR or release evidence. Carry unfinished
   goals forward with their owner, tracker, blocker, and next action. A closed
   tracker must have a completed outcome or a linked successor.
3. Check claims against source issues, release records, and workflow results.
   Link generated evidence for changing counts and CI status instead of
   copying a live-status table. Keep unresolved decisions explicit; do not
   invent priorities or mark a goal complete because its quarter ended.
4. Update the review date only after checking the content. Date any retained
   historical measurements separately. Include evidence links and the local
   tracker in the PR, using that repository's required target branch and checks.
5. Link the local PR from the coordination issue. Check the org goal rows for
   affected dependencies and update them in a separate org-roadmap PR when
   needed. Close each local tracker when its refresh merges.

The initial coordination task is [#3131](https://github.com/tuna-os/tunaOS/issues/3131).
Reuse these local trackers for its three refreshes:

- [mariner#158](https://github.com/tuna-os/mariner/issues/158): separate the
  closed Q3 goals from current Q4 priorities and verify their blockers.
- [remora#144](https://github.com/tuna-os/remora/issues/144): replace the Q3
  exit/Q4 transition framing with current Q4 goals and dated Q3 outcomes.
- [fisherman#286](https://github.com/tuna-os/fisherman/issues/286): label the
  Q3 near-term section as historical and Q4 as current.

These links define the follow-up scope. Read the local trackers for progress;
completion of the coordination task does not imply those refreshes have merged.

Roadmap coverage is an organization-level planning signal, not a requirement
that every repository use the same milestone structure. The Community inventory
above is the source of truth for active-repository coverage; update it when a
repository is archived, adopts a roadmap, or moves its roadmap onto the default
branch.

Infrastructure distribution channels with near-term quarterly milestones must
also have an org goal-table row naming an accountable owner (or an explicit
ownership decision), release-currency objective, producer/consumer validation
exit evidence, and local roadmap/tracker links. Carry unfinished gates forward
as dependencies of the next quarter's automation or expansion work; a local
roadmap alone does not satisfy org planning visibility (#2922).

See [SECURITY.md](./SECURITY.md) for vulnerability reporting.

---
*Maintained by the tunaOS strategist role. Last evidence refresh: 2026-12-30 (#6491).*
