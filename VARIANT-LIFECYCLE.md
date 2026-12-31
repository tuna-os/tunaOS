# tunaOS Variant Lifecycle Policy

**Status**: ADOPTED — by the maintainer on 2026-12-31 (proposed 2026-08-09)
**Owner**: tuna-os (hanthor) / strategist
**Tracks**: #1175 (promotion/exit), #1196 (admission/entry), #1763 (rebuild-config completeness)

## Purpose

Define how base variants and flavors (desktop, GPU, filesystem) enter, mature,
and leave the tunaOS portfolio. Without entry and exit criteria the portfolio
grows without a capacity plan and no variant ever reaches GA — the treadmill
risk flagged in #1175, now observable on the **entry** side (#1185 ZFS root,
#1191 `*-nvidia`, opened the same day #1196 was filed).

## Scope

Applies to every row and dimension in the ROADMAP variant table: base variants
(Yellowfin, Albacore, Skipjack, Bonito, Sailfin, Guppy, Grouper, Marlin,
Flounder, Redfin) and flavors (desktop, `*-nvidia`, ZFS root, etc.).

Also covers **output / deployment architectures** — bootc/ostree images vs.
mkosi DDI (`Format=disk`, systemd-sysupdate + dm-verity + UKI, the particleOS
model), systemd-sysext / portable services, and any other way a variant can be
shipped. The mkosi build-backend investigation (#999, #1227) is explicitly in
scope: adopting a new output architecture is a portfolio commitment and passes
the Proposal admission gate below, even though it reuses existing roots.

## Upstream update tracks and availability

A lifecycle stage describes product maturity; an **upstream track** describes
how predictable its inputs are. These are separate dimensions. A Beta can
consume either a fixed release or a rolling repository, but they cannot carry
the same availability promise.

`tunaos.toml` is the machine-readable source for non-release
tracks. A variant without `upstream_track` consumes a fixed release or stream.
The current exceptions are:

| Upstream track | Variants | Availability promise |
|---|---|---|
| **Rolling** | `bonito-rawhide`, `marlin`, `sailfin`, `guppy`, `flounder-sid`, `stingray`, `wolffish` | Best effort. A newly resolved upstream snapshot may fail until TunaOS catches up; no next-night promotion or uninterrupted-green promise is made. |
| **Experimental** | `hummingbird`, `wahoo` | Evaluation only. No uptime, flavor-completeness, or continued-publication promise; cells can be narrowed or withdrawn when their upstream is incomplete. |
| **Release/stream** (the default) | Every variant not marked above | CI targets continuous promotion. A red scheduled build is treated as a regression instead of expected upstream churn. |

Promotion is fail-closed on every track. A failed rolling build does not replace
the last promoted image with an unverified one. “Best effort” changes how a red
cell is interpreted; it does not waive build, boot, desktop, signing, or other
applicable gates.

Operationally, rolling and experimental failures must still become
**explained failures**: automation should identify upstream dependency or
snapshot movement where possible, and an unexplained red remains a triage item.
Expected churn is not counted as a release-track availability regression and
does not create an obligation to restore promotion by the next nightly. See
#1754 for that queue; fixed-release recovery is tracked separately in #1753.

## Lifecycle stages

| Stage | Meaning | Entry criteria | Exit criteria |
|-------|---------|----------------|---------------|
| **Proposal** | Planned, not yet built | ROADMAP row + owner + acceptance criteria; capacity confirmed (#1174) | Approved → Beta |
| **Beta** | Published for testing | Build + boot-gate green; image on GHCR | Promotion criteria met → Mature |
| **Mature** | GA | — | Deprecation criteria met → Deprecated |
| **Deprecated** | No longer promoted | — | Removed from download after grace period |

The GA stage is called **Mature**, not "Stable": since RFC 018 (#4154),
"stable" names only the image ring (the bare `:<flavor>` tag promoted from
`:<flavor>-testing` after the soak window). A Mature variant ships both rings.

## Stage rules

### 1. Proposal — admission gate (#1196)

A new base variant or flavor needs, **before any build work starts**:

1. **A ROADMAP row** with a named owner and acceptance criteria (one line minimum).
2. **Capacity confirmation** — the new build / boot-gate / LUKS-E2E /
   desktop-contract cells must fit existing CI capacity without displacing
   current milestone close-out. Interim gate: **no new flavors through
   2026-09-30** while the 5 open Q3 milestone items are in flight.
3. **Upstream base availability** — the distro/version must exist and be
   distributable (Zorin, #944, is a live counter-example: its public apt repo
   packages index is empty across all components, dists, and architectures, and
   essential components like `zorin-appearance` and session definitions are not
   published).
4. **A tracking issue** filed with the `roadmap` label before the first commit.
5. **Rebuild-config and manifest completeness** (#1763) — for any variant
   that uses a custom/rebuild package repository or a non-standard desktop stage:
   - **Rebuild repository reachable for all declared architectures**: any custom
     or rebuild package repository must exist, return HTTP 200 (no 404 or missing
     repodata), and publish packages for all declared platforms (`linux/amd64`,
     `linux/arm64`). If an architecture lacks package sources, it must be
     explicitly excluded from the variant's `platforms` — and from any enabled
     flavor's own `platforms` override — in `tunaos.toml` (e.g.
     hummingbird amd64-only until aarch64 repodata converges).
   - **Essential packages for the desktop**: the repository or base must carry
     essential desktop packages (compositor/session, display manager, core shell
     components, and required filesystem tooling like `xfsprogs`).
   - **Manifest sections defined for every declared desktop**: the manifest
     `install-desktop.sh` selects — `manifests/desktops/<flavor>-arch.yaml` /
     `<flavor>-debian.yaml` when that override exists, otherwise
     `manifests/desktops/<flavor>.yaml` — must contain a concrete
     `packages.<os>` section (e.g. `packages.hummingbird`, `packages.eln`) with
     a non-empty package list for every desktop flavor enabled with
     `build_image: true` in `tunaos.toml`. Declaring flavors
     without manifest sections is prohibited.

New **output architectures** (e.g. a mkosi DDI sidecar per variant, #999/#1227)
count as proposals too: they multiply the boot/publish/signing surface (#1187,
#1193) and must clear the same gate — ROADMAP row, owner, acceptance criteria,
capacity — before the first build job lands.

#### Admission record

The following additions were already present in the build matrix when this
policy was written. They are recorded here so the gate is actionable rather
than silently grandfathering them. Until each row has a capacity sign-off, its
status is **held**: existing build definitions may be tested, but the flavor
must not be promoted or gain additional ISO coverage.

| Addition (opened 2026-08-08) | Tracker | Owner | Incremental cells | Acceptance evidence | Status |
|---|---|---|---:|---|---|
| `grouper:gnome-zfs` | #1185 | ci-maintainer | 1 image; 0 ISO | Install-to-ZFS boot E2E (#625), LUKS E2E, desktop contract | Held by the maintainer, 2026-12-30 |
| `marlin:gnome-nvidia` | #1191 | ci-maintainer | 1 image + 1 ISO (amd64) | NVIDIA driver load, boot gate, LUKS E2E, desktop contract | Held by the maintainer, 2026-12-30 |
| `flounder:gnome-nvidia` | #1191 | ci-maintainer | 1 image + 1 ISO (amd64) | NVIDIA driver load, boot gate, LUKS E2E, desktop contract | Held by the maintainer, 2026-12-30 |
| `bonito:gnome-t2` | #1270 | ci-maintainer | 1 image; 0 ISO (amd64) | T2 kernel/hardware modules, boot gate, desktop contract | Held by the maintainer, 2026-12-30 |
| `flounder-sid:gnome-nvidia` | #1191 | ci-maintainer | 1 image; 0 ISO (amd64) | NVIDIA driver load, boot gate, LUKS E2E, desktop contract | Held by the maintainer, 2026-12-30 |
| `hummingbird` (Fedora Rawhide rebuild) — `base`, `cosmic` | #1341, #1755, #1763 | hanthor / strategist | 2 images (amd64); 2 ISOs | Rebuild repo measured (`20251124-x86_64`). COSMIC manifest section present. The project excludes arm64 until the aarch64 rebuild repo has `xfsprogs` and the other mandatory packages. The project excludes KDE and Niri until their package sets exist | Admitted as experimental (#1755/#1763) |
| `hummingbird:gnome` | #1755, #1763 | hanthor / strategist | 1 image (amd64); 1 ISO | Manifest section present, but item 5 fails: on 2026-09-24 the image had no `gdm` and no `gnome-shell`, and the boot Gate failed each night ([docs/HUMMINGBIRD.md](docs/HUMMINGBIRD.md)). Admission needs both packages in the image and a green Gate run | Held by the maintainer, 2026-12-30 |

| Addition (held 2026-12-30) | Tracker | Owner | Incremental cells | Acceptance evidence | Status |
|---|---|---|---:|---|---|
| `guppy:pantheon` | #5436 | hanthor | 1 image (amd64); 0 ISO; 0 LUKS | #5436: GPU-runner strict test, signed publish, installer cell | Held by the maintainer, 2026-12-30 |

| Addition (opened 2026-08-25) | Tracker | Owner | Incremental cells | Acceptance evidence | Status |
|---|---|---|---:|---|---|
| `wahoo` (Fedora ELN / EL11 preview) — `base`, `gnome`, `kde`, `cosmic` | #2048; fedora-eln/eln#214 | hanthor | 0 nightly; 0 ISO; **3 LUKS** (gnome/kde/cosmic, monthly) | Base availability measured before the first commit (`eln-bootc` OCI index, 4 arches). Run 33041330231: all four flavors built on amd64/arm64, `TUNAOS_WISHLIST_OK misses=0` throughout; **base/gnome/kde Gate-green and Promoted**; cosmic built + signed but Promote held behind a Gate that could not launch (AWS `VcpuLimitExceeded`, g4dn limit 0). Desktop contract **waived, not passed** — `missing=1` on each desktop, always the codec gap | Admitted as experimental. Builds are enabled again since 2026-12-24, after a hold of one day (#6064). Still not Beta: §2 wants boot-gate green **and** a download entry; the boot gate is now green for gnome/kde but there is no download entry, and no flavor may be promoted as media-capable while the codec gap stands |

**Maintainer decision, 2026-12-30** ([#6491](https://github.com/tuna-os/tunaOS/issues/6491)):
these flavors stay held: `grouper:gnome-zfs`, `marlin:gnome-nvidia`,
`flounder:gnome-nvidia`, `flounder-sid:gnome-nvidia`, `bonito:gnome-t2`,
`hummingbird:gnome` and `guppy:pantheon`. Hummingbird GNOME now has its desktop
packages and boots, but it failed the installer test of 2026-12-27.

Wahoo is recorded here for the opposite reason to the four rows above: those
were grandfathered in and needed a gate applied retroactively, whereas this
one cleared the gate before its first commit — upstream base availability was
measured, not assumed, and the flavor set was cut to what the compose
carries. It is dispatch-only precisely so it consumes none of the nightly
capacity the interim freeze protects. Its one non-zero cell is the monthly
LUKS sweep, which `luks-e2e.yml` derives from `build_image` with no
experimental filter; that is counted instead of excluded, and pinned by the
denominator in `tests/test_matrix_status.py`.

The ELN codec gap is a portfolio constraint, not just a build detail: ELN
publishes no functional H.264/H.265 decoder, so no wahoo flavor may be
promoted or marketed as media-capable regardless of how green it goes. See
the wahoo section of docs/GREEN-MASTER-PLAN.md.

| Addition (opened 2026-11-13) | Tracker | Owner | Incremental cells | Acceptance evidence | Status |
|---|---|---|---:|---|---|
| `stingray` (Ubuntu interim, `ubuntu:rolling`) — `base`, `gnome`, `kde`, `xfce` | #3252, #3337 | hanthor | 0 nightly; 0 ISO; **3 LUKS** (gnome/kde/xfce, monthly) | Base availability measured before the commit (`ubuntu:rolling` OCI index has amd64 and arm64). Each declared cell must build from the PR head, boot under Corral, and pass the desktop contract for its desktop | Admitted as experimental, dispatch-only. No schedule or download entry before a capacity sign-off |
| `stingray:tuna` (Tuna Desktop, owner decision of 2026-11-14 on tuna-os/tuna-desktop#1050: stingray is required for v1) | tuna-os/tuna-desktop#1050, tunaos-packages `ubuntu-rolling` target | hanthor | 0 nightly; 0 ISO; 0 LUKS (`luks_e2e = false`, amd64 only, like every tuna cell) | tunaos-packages publishes `tuna-desktop` to `tideforge/ubuntu-rolling` and its verify job installs it. The cell builds from the PR head, boots under Corral and passes the Tuna desktop contract | Proposed; dispatch-only with the rest of stingray |

| Addition (nightly from 2026-12-23) | Tracker | Owner | Incremental cells | Acceptance evidence | Status |
|---|---|---|---:|---|---|
| `wolffish` (Wolfi, `wolfi-base`) — `base`, `gnome`, `kde`, `cosmic`, `niri`, `xfce`, `tuna` | #5345 | hanthor | 7 nightly (amd64); 0 ISO; 0 LUKS | Every flavor built, signed and promoted on main on GitHub-hosted runners (Build Wolffish runs 49211835474, 49616744461, 49616752054, 49616757991, 49616764486, 49616777518 and 50674079820) | Admitted to a nightly cron by the owner on 2026-12-23, still experimental. Capacity note: one amd64 build of all seven flavors measured 196 job-minutes on hosted runners (the runs above), about 1,370 a week, 0.35% of the ~397k a week that `build-variant.yml` records. No AWS (RunsOn) runner is used: the COSMIC and Niri Gate that would need the `gpu` group is skipped (#2123), so those two get no boot check. No ISO before #5350 closes |

| Evaluation (opened 2026-11-25) | Tracker | Owner | Incremental cells | Acceptance evidence | Status |
|---|---|---|---:|---|---|
| `aerynos` (AerynOS, independent distro; moss/boulder `.stone` packages) | #4389 | none named | 0 (no build definition) | Desk evaluation only. No OCI base image: `AerynOS/img-tests` builds ISOs and a `create-aosroot.sh` nspawn rootfs, and `AerynOS/os-tools#19` (`moss compose` to OCI) is open. No bootc, ostree or composefs mention in any AerynOS repository (code search, 2026-11-25). moss owns transactional `/usr` state itself. The step 1 bootc spike was not run | **Deferred**: no named owner, no OCI base, and moss and bootc both want to own `/usr` |

AerynOS stays out of `tunaos.toml` until one of these happens:

- AerynOS publishes an OCI base image or ships `moss compose` (os-tools#19);
- AerynOS documents bootc support, or someone shows bootc on an AerynOS
  rootfs;
- a named owner commits to the variant (this policy's gate item 1).

Then a maintainer reopens the issue and runs the step 1 spike. The spike puts
bootc and ostree/composefs on an AerynOS rootfs. It runs `bootc container lint`,
`install to-disk`, a QEMU boot, `upgrade` and `rollback`. The maintainer posts
the output on the issue.

If the spike passes, the path is: RFC and a `tuna_rollout` record
(`status = "unsupported"` until a package target exists), a headless `base`
variant, then `gnome`. A desktop cell needs the usual both-mode receipt
before any ISO cutover. Package work would add a sixth manager to
`build_scripts/lib.sh` and its own `IS_*` branch.

Stingray is the only variant for non-LTS Ubuntu releases. LTS releases get their own
fish (grouper; gurnard until its 2026-12-04 retirement). Interim releases do not: the `rolling` tag and its
Renovate digest bump move stingray to the next interim release. `stingray:tuna`
does not move by itself: its package comes from tunaos-packages'
`ubuntu-rolling` target, which builds one named release (`suites`,
`probe_image`). Move that target and republish `tuna-desktop` with a new
`release` before, or with, the digest bump that crosses a release.

| Addition (opened 2026-11-25) | Tracker | Owner | Incremental cells | Acceptance evidence | Status |
|---|---|---|---:|---|---|
| `azurelinux` (Azure Linux 4.0, public preview) — `base` only | #4086, #4376 | hanthor | 1 image (amd64); 0 ISO; 0 LUKS until a capacity note says otherwise | Base availability measured: `mcr.microsoft.com/azurelinux-beta/base/core:4.0` pinned by digest (amd64 `sha256:9070b051…`, arm64 `sha256:e541db83…`, [docs/AZURELINUX.md](docs/AZURELINUX.md)). Item 5 is a precondition for the first workflow: package repository HTTP 200 per declared arch, `xfsprogs` and the bootc packages resolve, no desktop declared. The image builds from the PR head, passes `bootc container lint`, boots under Corral and reaches `TUNAOS_BASE_CONTRACT_OK` | Proposal. Experimental tier, dispatch-only. No workflow, Containerfile or `tunaos.toml` row yet. Not Beta: Microsoft publishes no support dates and no official bootc base. Redistribution terms need a maintainer read before the first publish |

Azure Linux builds on **amd64 first**. The base image publishes both amd64 and
arm64, so the base does not exclude arm64. The build waits on arm64 until `bootc
install to-disk` works on a native arm64 runner and the aarch64 package
repository carries every mandatory package. The variant's `platforms` lists
only the architectures that pass; arm64 joins through an update to this row.

The cell count is the least extra load on the matrix. It does not mean the work
is free: an ISO cell also uses capacity for grouped-ISO or on-demand
publication and for the boot gate. The owner must attach a capacity note to the
tracker before they change a row to **admitted**. That note must record, for the current
matrix revision:

1. image, ISO, boot-gate, LUKS-E2E, and desktop-contract cell counts;
2. expected CI minutes and peak concurrent jobs;
3. the available CI/runner envelope and the milestone work it could displace;
4. the first review date and the rollback/descope trigger.

The retroactive records first had an interim limit: no promotion or new ISO
surface through 2026-09-30. On 2026-12-30 the maintainer decided that the held
flavors stay held. Only a new maintainer decision, with its capacity note,
admits one of them.

### 2. Beta

- Image builds and boot-gate green on the publishing track.
- Image published on GHCR, and offered by the browser ISO builder or Escape
  Hatch. TunaOS publishes no ISO files.
- Desktop contract: at minimum a session starts (#916); `*-nvidia` and ZFS
  flavors additionally pass their flavor-specific smoke checks.
- Desktop completeness: published editions must meet per-desktop package
  and size floor criteria without undeclared thinness (tracks #1294).

### 2a. Published-edition completeness gate (#1294)

Every declared `variant × desktop` edition must pass the desktop contract
against the image tag that is published. A build-time pass is not
enough: the scheduled `desktop-contract-sweep.yml` workflow rechecks the
published tag and treats a failed, missing, errored, or lost result as a gate
failure.

Package-count and compressed-size deltas are useful audit signals, but they
are not a portable completeness threshold across Fedora/EL, Debian/Ubuntu,
openSUSE, Arch, and Gentoo. A small delta therefore needs both:

1. the desktop contract's required session, display-manager, application,
   portal, and supporting-service checks to pass; and
2. an explicit ROADMAP-linked waiver naming the owner, affected edition,
   evidence, remediation, and expiry date.

An edition with no desktop-specific package or runtime evidence cannot be
promoted or advertised as complete. The non-RPM parity audit and its
remediation are tracked in ROADMAP under #1294 and
tuna-os/tunaos-packages#132/#133.

### 3. Mature — promotion criteria (#1175)

The promotion unit is a **published release cell**: base variant × desktop
flavor × hardware/filesystem edition × supported architecture. A base variant
may be shown as `Mature` in ROADMAP only when every cell that it advertises as
part of that variant has passed the applicable gates below. A passing GNOME
cell does not make a variant with failing KDE, Niri, NVIDIA, ZFS, or arm64
cells Mature. If coverage is intentionally narrower, the ROADMAP row must say
which cells are supported instead of implying that the whole variant is GA.

Promotion Beta → Mature needs **all applicable gates for every advertised
cell**:

- **Boot-gate green for 4 consecutive weeks** of daily runs with no regressions.
- **LUKS E2E green** for the variant and each supported install/storage mode.
- **Desktop-contract pass** — beyond session start: window painted (#1217),
  browser/CI ISO parity gate (#1204) where applicable, and desktop parity floor verified (#1294).
- **≥1 user-proven install**, or a documented telemetry proxy until #1174
  (adoption metrics) lands.

The promotion PR must link an evidence ledger with one row per published cell,
including the boot-gate window, LUKS-E2E run, desktop-contract run, and
user-install evidence. The strategist records the decision in ROADMAP only
after reviewing that ledger; a green default desktop is not a proxy for an
unverified flavor.

### 4. Deprecated

A variant is deprecated when **any** of:

- Its base is superseded (e.g., Fedora 44 → Fedora 45, #1171). Fedora-based
  variants additionally follow the sequencing and one-active-GA-base rule in
  [FEDORA-BASE-POLICY.md](docs/FEDORA-BASE-POLICY.md).
- Its base reaches upstream EOL.
- No green run for 60 consecutive days (unmaintained).

Deprecation is announced in ROADMAP; ISOs leave the download matrix after a
2-release grace period; the ROADMAP row is marked `Deprecated`.

A variant can also retire by owner decision when its desktop moves to
another variant. Gurnard (Ubuntu 24.04 + Pantheon) retired on 2026-12-04:
Pantheon moved to `marlin:pantheon` (#4731). Its build workflow stopped. The
published `ghcr.io/tuna-os/gurnard` tags stay frozen and users can still
pull them. Nobody deletes a package. Ubuntu Pantheon users move to `grouper:pantheon` when
it lands (#5433).

An image can also retire because another image covers it. The Ubuntu Core
Desktop disk image (`ghcr.io/tuna-os/ubuntu-core-desktop`) retired on
2026-12-22 (#6006): TunaOS keeps three Ubuntu images, which are Snapper, Grouper
(LTS) and Stingray (interim releases). Its workflows are gone. The `:gnome` and
`:kde` tags stay frozen and nobody deletes them. They get no more updates.
Users move to Snapper, which has the same snaps in a bootc image. That is a new
installation, not a switch in place: back up the files first.

### 5. Release currency (all published flavors)

Every flavor published on GHCR that is also advertised on the
GitHub Releases channel must carry a **current release asset**:

- **GitHub Releases parity** — the scheduled release pipeline
  (`generate-changelog-release.yml`) must cover every flavor marked `Mature` or
  `Beta` in ROADMAP, not just the gnome default. A flavor whose release has
  gone **>30 days stale** (no new `<flavor>-<YYYYMMDD>` tag) is either
  (a) published by explicit `workflow_dispatch`, or (b) explicitly designated
  **tunaos.org-only** in ROADMAP with a documented rationale.
- **No silent skips** — the release workflow warns-and-exits-0 on skipped
  flavors (see #1254); a skip must leave an actionable trail (issue or
  notification) so deprioritization is a decision, not an accident.
- **Deliberate deprioritization** — if a flavor is intentionally released
  less frequently (e.g., `*-nvidia` monthly, base variants on upstream
  cadence), record the expected currency in its ROADMAP row.

Until the pipeline is extended, the gap observed on 2026-08-10 (kde/xfce/
cosmic/niri releases 36 days stale vs gnome-20260809 current) is a known
violation tracked in #1254.

## Matrix economics

The publish/test matrix (9+ bases × 5 desktops × nvidia/ZFS dimensions, 179
ISOs and growing) is a first-class cost. Variant admission decisions must cite
capacity (CI minutes, boot-gate slots, LUKS-E2E cells, desktop-contract
coverage) — a hard requirement of the admission gate until #1174 provides real
usage data.

## Enforcement

Policy is only as good as its checks. The admission gate is a **PR-time
requirement**, enforced by reviewers and the strategist, not an after-the-fact
audit:

- **Portfolio-change PRs** (adds/removes a base variant, desktop flavor,
  hardware/kernel profile such as T2/Asahi/HWE, or output architecture) must
  carry the `roadmap` label and link a tracking issue that names the ROADMAP
  row, owner, and acceptance criteria **before merge**.
- **Scope is explicit**: hardware/kernel profiles (Apple Silicon Asahi #781,
  Apple T2 `*-t2`, HWE) are in-scope flavors unless the ROADMAP row for the
  base variant says otherwise. If a hardware profile is intentional but
  capacity-constrained, it still gets a ROADMAP row + tracking issue; the
  interim "no new flavors through 2026-09-30" gate applies.
- **No paper gates**: a flavor that lands without a ROADMAP row or `roadmap`
  label is a governance breach to be fixed retroactively (tracking issue +
  row) within one week, not silently accepted. First observed breach:
  `bonito:gnome-t2` (PR #1256), tracked in #1270.

## Maintenance

This policy is maintained by the strategist agent and reviewed quarterly at
milestone planning (next: Q4 2026 kickoff). Criteria changes are filed as
issues on the roadmap tracker (#1159).

---
*Drafted by strategist agent (ACMM L6 — full mode). Tracks #1175, #1196, #1254, #1270, #1294, and #1763.*
