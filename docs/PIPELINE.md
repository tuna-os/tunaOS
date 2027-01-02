# TunaOS Build Pipeline Reference

How images and ISOs get built, verified, and published. If you change CI, read this first; if you change the pipeline's shape, update this file.

---

## The Build Matrix

`variant × desktop × hardware_layer`, defined in `tunaos.toml`.

Shell entrypoints resolve that contract through
`scripts/lib/build-config.sh`. For tests that use an alternate contract, set
`TUNAOS_BUILD_CONFIG`. Do not add new runtime dependencies on the current
`.github/` storage path.

| Variant | Base | Desktops | HWE/NVIDIA | Platforms |
|---------|------|----------|------------|-----------|
| yellowfin | AlmaLinux Kitten 10 | gnome, cosmic, kde, niri, xfce | yes | amd64, amd64/v2, arm64 |
| albacore | AlmaLinux 10 | gnome, cosmic, kde, niri, xfce | yes | amd64, amd64/v2, arm64 |
| skipjack | CentOS Stream 10 | gnome, cosmic, kde, niri, xfce | gnome/cosmic families | amd64, arm64 |
| bonito | Fedora 44 | gnome, cosmic, kde, niri, xfce | nvidia only | amd64, arm64 |
| grouper | Ubuntu 26.04 | gnome, kde, niri, xfce | none | amd64 |

---

## Build Stages (DAG)

```
Stage 1:  base
             │
Stage 2:  ┌──┼──────────────────────────────────────┐
          │  base-hwe  base-nvidia                   │
          │  gnome  kde  niri  cosmic  xfce │  (all parallel)
          └──┬───────────────────────────────────────┘
             │
Stage 3:  gnome-hwe, kde-hwe, niri-hwe, cosmic-hwe     (layer on DE image)
          gnome-nvidia, kde-nvidia, niri-nvidia, cosmic-nvidia
             │
Stage 4:  gnome-nvidia-hwe                              (layer on gnome-hwe)
```

**Key insight**: the overlay stage applies HWE/nvidia layers ON TOP of DE images (not the other way around). `gnome-hwe` = `yellowfin:gnome` + HWE kernel. The DE is never duplicated.

---

## Workflow Files

| File | Role |
|------|------|
| `build-yellowfin.yml` / `build-albacore.yml` / etc. | Top-level per-variant entry points (trigger: schedule + manual) |
| `build-variant.yml` | Unified orchestrator — generates matrix, runs 4-stage DAG |
| `reusable-build-image.yml` | Per-platform build + push + sign + boot-gate (Decomposition Plan: [docs/architecture/reusable-build-image-decomposition.md](architecture/reusable-build-image-decomposition.md)) |
| `reusable-build-artifacts.yml` | ISO/QCOW2 generation |
| `promote-stable.yml` | RFC 018 `:testing` → `:stable` promotion. Daily at 06:00 UTC, it moves the bare tags of each cell to a soaked `:testing` image (see [Stable promotion](#stable-promotion)) |

`negativo17-outage-proof.yml` (dispatch and weekly, read-only, pushes nothing) builds `yellowfin:base` and then `yellowfin:base-nvidia` on that local base, and the same two for `bonito`, with `SIMULATE_NEGATIVO17_OUTAGE=1`. The switch makes `scripts/build-image-inner.sh` pass `--add-host negativo17.org:127.0.0.1 --no-cache`, so curl is refused in every RUN step (tunaOS#6060). Each job fails unless the log shows the tunaOS-copy `nvidia-driver-selinux` warning, `ffmpeg -decoders` lists `h264` and `hevc`, and `rpm -q nvidia-driver-selinux` succeeds. The yellowfin job also needs the RPM Fusion codec warning (Fedora's Bonito takes RPM Fusion codecs with or without the outage). The EL10 images read the policy from `nvidia-driver-selinux-el10`; Bonito (Fedora 44) reads `nvidia-driver-selinux-fc44` (both pinned in `image-versions.yaml`, chosen by `scripts/build-image-inner.sh` like the akmods stream, so the fc44 copy is also mounted on an HWE overlay). The job proves only the cells it builds: yellowfin and bonito (Fedora 44) `base` and `base-nvidia`. **Unproven:** the EL10 HWE NVIDIA overlays (yellowfin, albacore and skipjack `*-hwe`, including `gnome-nvidia-hwe`) and the NVIDIA flavors of `bonito-rawhide`. The EL10 HWE overlays take the Fedora 44 akmods bundle on an EL10 base with no Fedora repos. `bonito-rawhide` takes the same bundle on `fedora-bootc:rawhide`, whose `VERSION_ID` is above 44. The EGL libraries and the fc44 policy's dependencies are measured for Fedora 44 only, so `20-nvidia.sh` takes the signed fc44 copy only when `/etc/os-release` says `ID=fedora` and `VERSION_ID` equals the bundle's release. Both unproven bases still stop while negativo17.org is down. **Not yet run:** dispatch it after merge. The switch is off by default and leaves the build command unchanged.

---

## How a Build Works

1. **Matrix generation** — `build-variant.yml` reads `build-config.yml`, emits per-stage matrices
2. **Stage 1** — builds `base` (Containerfile `base-no-de` target)
3. **Stage 2** — builds DE images via `install-desktop.sh <de>` (reads YAML manifests)
4. **Stage 3-4** — layers HWE/nvidia via `Containerfile.overlay`
5. **Rechunk** — chunkah makes ostree-optimized layers for delta updates
6. **Boot gate** — Corral boots the image under QEMU, and Promote waits for the result (see [Boot gates](#boot-gates)). The gates pull the index digest that the Manifest job pushed, and Promote copies the same digest. Another run can move the `-candidate` tag, so they do not use it. Only a run on the default branch promotes. A manual run on another branch pushes `-candidate` and runs the gates, then stops. Promote first copies that digest to `:<flavor>-signing`, signs and verifies the result, and only then copies the signed digest to the consumer tags, so a failed signature moves none of them. Promote writes `:<flavor>-testing` and the dated tags. The bare `:<flavor>` tags move later, in `promote-stable.yml`.
7. **Publish** — multi-arch manifest pushed to the resolved registry, signed with cosign.
   - `ghcr.io/<owner>` uses `GITHUB_TOKEN`.
   - Any other destination needs the `TUNAOS_PUBLISH_*` credential. [RFC 016](rfc/rfc016-publish-credentials.md) lists the jobs that choose and use it.
   - Stable promotion, live overlays, live initramfs artifacts, the bootc toolchain and the Arch Linux ARM base are also written only from the default branch.
8. **Live overlay** — Promote writes the bare tag of a desktop cell on `main`. Then the `Live and hardware overlays` job starts `live-overlay.yml` for that cell. It passes the digest of the index that Promote wrote.
   - `scripts/dispatch-live-overlay.sh` sends the dispatch. `scripts/live-overlay-matrix.sh` selects the cells.
   - The overlay's base is the tag the cell publishes as, not `<variant>:<flavor>`: `flounder-sid` gnome builds from `flounder:gnome-sid` (`publish_name` + `tag_suffix`, the `scripts/published-image-ref.sh` rule). The workflow publishes the overlay as `live-overlay:<name>-<tag>` of that image (`live-overlay:flounder-gnome-sid`). Tacklebox looks up that tag for the image the browser builds (#4497).
   - When the tag has moved past that index, the overlay run writes a notice and builds from the current base. It binds only a base that the tag still names.
   - Thus the `org.tunaos.live-overlay.base-digest` annotation follows the image that tacklebox selects.
   - GitHub workflow state controls activation. There is no YAML enable switch. If `live-overlay.yml` is disabled, the dispatch step fails and prints `gh workflow enable live-overlay.yml`. The step continues on error, so the variant run stays green. Keep the workflow disabled until strict frontend proof is reviewed. Activation enables the weekly schedule and future eligible after-Promote dispatches; it does not qualify an image.
   - A push to `main` that changes `image-versions.yaml` rebuilds the overlays whose installer is not the one pinned there. `scripts/live_overlay_installer_pin.py` compares the label `org.tunaos.live-overlay.installer-pin` of each published overlay with the pin. An overlay without the label counts as old. At most 8 overlay jobs run at a time. `gh workflow run live-overlay.yml -f only_stale=true` starts the same comparison by hand.
   - The same comparison runs every six hours. It also rebuilds a cell whose overlay `org.tunaos.live-overlay.base-digest` is not in the index that the base tag names now (#5888). `only_stale=true` checks this too. A scheduled drift check is titled `Live Overlay drift check <run number>`. When it fails, `scheduled-failure-alert.yml` reports it. When it passes, the alert does not close the issue, because the check can build nothing.
   - These dispatches are fan-out: one for each cell whose bare tag was written, by this job or by `Rebind overlays` in `promote-stable.yml`. Many run on the same `main` SHA. A rerun audit must not count them as retries. Their run title is `Live Overlay <variant>:<flavor> <base index digest>`; only a second run with the same title repeats work.
9. **Hardware overlays** — the same job rebuilds every enabled hardware-profile flavor (`hardware = "<id>"`, for example `bonito:gnome-x13s`) whose `parent` is the promoted cell.
   - `scripts/dispatch-hardware-overlays.sh` sends one `build-<variant>.yml` dispatch with `flavor=<id>` for each such flavor.
   - `build-variant.yml` builds a hardware flavor only when a dispatch names it. Schedules and `flavor=all` leave it out, so it never chains on an unpromoted `-candidate` parent.
   - The build uses the bare parent tag. `scripts/pin-image-digest.sh` pins that tag to its index digest. The image records the digest in the label `org.tunaos.hardware-overlay.base-digest` and the tag in `org.tunaos.hardware-overlay.base-image`.
   - `Containerfile.overlay` does not run `00-copy-files.sh`, `install-tunaos-overrides.sh` or `90-image-info.sh` again for these flavors. The image is the parent plus the profile.
   - A promotion dispatch comes from `github-actions[bot]`. For that dispatch, the hardware flavor's ISO builds only on the variant's `weekly_day`. A manual dispatch builds the ISO on any day.

### Frontend release scope and pilot evidence

`downloads.bootc_installer` and its two SHA256 values in `image-versions.yaml`
pin the GNOME/Pantheon legacy bundle imports only. KDE, COSMIC, Niri and Xfce
install their apps from the configured `tuna-os` remote. In contrast,
`scripts/check-installer-fisherman-pins.py` checks the declared fisherman
sources for all five frontends on `tuna-os/installer@dev`. Its source floor is
`230f6ec856bf70f40faf76dc1c9e7327cf1a7a2f`. All five frontends build from the
committed `fisherman` gitlink, not the current tip of the branch in `.gitmodules`.
The source check does not prove the deployed binary's identity.

Use `skipjack:gnome` on `linux/amd64` for a one-cell pilot. Record the base
digest that the run used, not just the input index digest. Check that the
published overlay's base annotation still names a platform in the current
base index. Compare `/etc/tunaos/live-source.json` and
`/etc/tunaos/live-installer-info` with the actual installed Flatpak, bundle
SHA256 and helper bytes. The `installer_revision` receipt field comes from
`flatpak info --system --show-commit`, not the OCI catalog.

For release `v2026.10.31-23e47c51`, the measured legacy bundle deployment is
`1d6a03929950bd8b51fea16f8fccd247b8ead6ae515768003882f69e06df7168`.
The GNOME OCI export has a different commit, beginning `5c285`; do not use it
as the expected legacy deployment. See the
[identity checks](ci-troubleshooting/failures/legacy-gnome-bundle-revision-differs-from-the-oci-catalog.md).

A successful dispatch or base-binding check does not prove frontend adoption.
A native window render and a remote Flatpak install without launch do not
prove a VM desktop boot or an end-to-end installation. Record those results
as separate evidence.

---

## Re-running a failed build

`rerun-infra-failures.yml` is the only workflow that re-runs a failed job. It re-runs only when every failed job of the run is attributed to infra. A log that cannot be read is not attributed, except for the 404 of a dead runner.

To re-run a failed `Build *` run by hand, do not use **Re-run jobs** or `gh run rerun`. Both also re-run deterministic failures on the same SHA. Use the classifier:

```bash
gh workflow run rerun-infra-failures.yml -f run_id=<run id>
```

## Stable promotion dry run

[RFC 018](rfc/rfc018-testing-stable-rings.md) splits each cell into two rings. The `:<flavor>-testing` ring gets every image that passes CI. The bare `:<flavor>` tag is the `:stable` ring, and it gets a `:testing` image only after a soak. `promote-stable.yml` runs `scripts/promote-stable.py` daily at 06:00 UTC. It can also run manually for one or more cells (`cell` input, for example `albacore:gnome,yellowfin:*`).

**Phase 2 is a dry run.** The workflow has no `packages: write` permission and runs no copy. Promote in `reusable-build-image.yml` continues to write the bare tags. A `mode` other than `dry-run` fails with `RFC 018 phase 3 not enabled`. The `rollback_to` and `reason` inputs also only report the refs that a repoint would write.

For each cell, the script reads the dated tags `<tag>-YYYYMMDD` for the last 30 days, newest first. A dated tag records the day that its digest became the cell's `:testing` image. The script selects the newest digest that has soaked for `soak_days`. The default is 3 days in `[defaults]` of `tunaos.toml`, and a variant can set its own value (yellowfin: 5).

The soak starts at the end of the dated day. Thus a digest dated D with a 3-day soak is eligible from D+4 at 00:00 UTC. Then the script checks these gates:

| Gate | Holds the cell when |
|---|---|
| release-blocker | An open issue with the `release-blocker` label names the cell in its title (`albacore:gnome` or `bonito:kde-rawhide`), or has the label `variant/<variant>`. |
| desktop contract | The newest default-branch `desktop-contract-sweep.yml` result for the cell (artifact `desktop-contract-baseline`, `all.json`; the sweep reads the `:testing` ring) is not `pass`, is missing, or did not run after the candidate's dated entry into testing. Same-day results do not prove ordering. A `-hwe`, `-nvidia` or other derived flavor uses its desktop's result. A flavor without a swept desktop (`base`, `tuna`) is `n/a`. |
| Soak-After | A commit between a known stable revision and the candidate revision has a `Soak-After: <N>d` trailer, and the candidate is younger than the largest N. Promotion also holds when no stable revision can define that range. |

The revision is `org.opencontainers.image.revision`. If that label is missing, the script uses `org.opencontainers.image.version`, which `Containerfile.final` sets to the short build commit. The workflow reads the commit range from a full-history checkout. A cell is held if the script cannot read a fact. The run stays green when gates hold cells. It fails when the release-blocker or lifecycle lookup fails after 3 attempts, because then no cell can be promoted. The workflow resolves the registry and namespace through `scripts/publish-destination.sh`, including `[build.publish]` settings.

**How to read the output.** The log and the job summary have one row for each cell:

- `PROMOTE` — all gates passed. Phase 3 would copy the candidate digest to the bare tag, the arch tags and the alias images.
- `HOLD` — the reason names each gate that held the cell, for example `soak: ... eligible 2026-11-02T00:00Z` or `release-blocker: #1234 (title)`.
- `NOOP` — the stable tag points at the selected digest, or at a newer digest. While Promote writes the bare tag (phases 1 and 2), `stable is ahead` is the usual result. Then the **Phase-3 verdict** column shows the decision of the phase 3 rules for the soaked digest. Read this column during the phase 2 week.

Run it locally (read-only; needs `skopeo`, `gh` and a full-history clone):

```bash
python3 scripts/config.py generate
python3 scripts/promote-stable.py evaluate --cell 'albacore:gnome,yellowfin:gnome' --summary ''
```

---

## Stable promotion

[RFC 018](rfc/rfc018-testing-stable-rings.md) splits each cell into two rings. The `:<flavor>-testing` ring gets every image that passes CI. The bare `:<flavor>` tag is the `:stable` ring, and it gets a `:testing` image only after a soak. `promote-stable.yml` runs `scripts/promote-stable.py` daily at 06:00 UTC. It can also run manually for one or more cells (`cell` input, for example `albacore:gnome,yellowfin:*`).

**Modes.** A scheduled run uses `promote`. A manual run uses the `mode` input, `dry-run` by default:

- `dry-run` writes only the log and the summary.
- `promote` moves the stable tags of each `PROMOTE` cell.
- `rollback` repoints the stable tags of one `cell` to the dated tag `rollback_to`. It needs a non-empty `reason`. A `dry-run` with `rollback_to` shows the tags that the rollback writes. See [the rollback runbook](../runbooks/rollback-a-bad-image-promotion.md).

**Jobs.** The `Evaluate` job is read-only. In `promote` and `rollback` mode, it writes a plan (artifact `promote-stable-plan`) with the tags to write, each source digest, and the stable digest that it evaluated. The `Write stable tags` job is the only job with `packages: write`. For each cell in the plan it:

1. Reads the bare tag and each source again. If one of them moved after the evaluation, it skips the cell (`SKIPPED`) and writes nothing.
2. Copies by digest (`skopeo copy --all --preserve-digests`), with retries: `<tag>-YYYYMMDD` to `<tag>`, `<tag>-<arch>-YYYYMMDD` to `<tag>-<arch>` for each platform, and `<tag>-YYYYMMDD` to `<alias>:<tag>` for each `aliases:` entry in `build-config.yml`. It writes the bare tag last, so a failed copy leaves `:stable` where it was.
3. Reads each written tag. A digest that is not the source digest, or a failed copy, fails the run (`FAILED`).

The job summary has one row for each cell with the result and the tags written. The workflow runs one at a time and never cancels a run in progress.

The `Rebind overlays` job runs after `Write stable tags` and rebinds the live and hardware overlays of each cell that apply wrote (`PROMOTED` or `ROLLED BACK`; never `SKIPPED`, `FAILED` or a dry run). It reads the apply results file and calls `scripts/dispatch-live-overlay.sh` and `scripts/dispatch-hardware-overlays.sh` with the bare-tag index digest that apply verified. It is the only job with `actions: write`. A dispatch failure leaves an `::error::` annotation and does not fail the promotion.

**Bootstrap.** A new cell has no bare tag. Promote in `reusable-build-image.yml` writes the bare, arch and alias tags of a cell only when the bare `:<tag>` does not exist yet. Thus users can install a new cell before its first soak. If Promote cannot read the bare tag, it does not write it. An alias added to a cell that has a bare tag gets `<alias>:<tag>` at the next promotion of the cell.

For each cell, the script reads the dated tags `<tag>-YYYYMMDD` for the last 30 days, newest first. A dated tag records the day that its digest became the cell's `:testing` image. The script selects the newest digest that has soaked for `soak_days`. The default is 3 days in `[defaults]` of `tunaos.toml`, and a variant can set its own value (yellowfin: 5).

The soak starts at the end of the dated day. Thus a digest dated D with a 3-day soak is eligible from D+4 at 00:00 UTC. Then the script checks these gates:

| Gate | Holds the cell when |
|---|---|
| release-blocker | An open issue with the `release-blocker` label names the cell in its title (`albacore:gnome` or `bonito:kde-rawhide`), or has the label `variant/<variant>`. |
| desktop contract | The newest `desktop-contract-sweep.yml` result for the cell (artifact `desktop-contract-baseline`, `all.json`; the sweep reads the `:testing` ring) is not `pass`, is missing, is older than the candidate, or is older than `freshness_sla_days` of the `desktop` criterion. A `-hwe`, `-nvidia` or other derived flavor uses its desktop's result. A flavor without a swept desktop (`base`, `tuna`) is `n/a`. |
| lifecycle | An expected job for the cell (`variant:flavor (arch)`) did not end with `success` in the newest completed scheduled `bootc-lifecycle.yml` run. A failed, cancelled, skipped or missing job holds the cell, and so does a cell that was added after the run. A run older than `freshness_sla_days` of the `lifecycle` criterion is `stale` and holds every cell in the matrix, and so does having no completed scheduled run at all. The expected cells and architectures follow the `lifecycle` matrix of that workflow. A cell outside the matrix (base and beta cells) is `n/a`. That workflow checks the published bare tag, which is the current `:stable` image, not the candidate. A job for an architecture that the candidate has and `:stable` lacks does not hold the cell. |
| Soak-After | A commit between the stable revision and the candidate revision has a `Soak-After: <N>d` trailer, and the candidate is younger than the largest N. |

The two age limits come from [`.github/green-criteria.yml`](../.github/green-criteria.yml).

**Soak-After and daily builds.** A new image enters `:testing` every day, so the newest soaked candidate can stay younger than a `Soak-After` trailer forever. When that candidate passes every gate except Soak-After, the script tries older generations, newest first. It takes the first one that is newer than `:stable` and has served the trailers between `:stable` and its own revision. If `:stable` has no dated tag in the last 30 days, the candidate's revision must descend from the `:stable` revision. The other gates then check the chosen generation. The trailer is not shortened: an image that contains the commit still waits N days. The reason names the newer image that still waits. When another gate also holds the newest soaked candidate, the cell holds, and the reason names the older image that is promoted after that hold clears. Thus closing a `release-blocker` can promote an image from before the fix; see [Recovery](../runbooks/rollback-a-bad-image-promotion.md#recovery). If an older generation cannot be read or compared, the search stops there and the cell holds: an image older than that one is never taken instead. The reason says that the older images were not checked. If no older generation qualifies, the cell holds.

The revision is `org.opencontainers.image.revision`. `scripts/build-image-inner.sh` sets it to the full build commit on the primary build and on the `Containerfile.final` build. CI sets it to the PR head commit on a pull request, and to `github.sha` for other events. An image from before this label has only `org.opencontainers.image.version`, which `Containerfile.final` sets to the short build commit. The script uses that label if the revision is missing.

The workflow reads the commit range from a full-history checkout. A cell is held if the script cannot read a fact. The run stays green when it holds cells.

**How to read the output.** The log and the job summary have one row for each cell:

- `PROMOTE` — all gates passed. In `promote` mode, the `Write stable tags` job moves the stable tags of the cell to the candidate digest.
- `HOLD` — the reason names each gate that held the cell, for example `soak: ... eligible 2026-11-02T00:00Z` or `release-blocker: #1234 (title)`.
- `NOOP` — the stable tag points at the selected digest, or at a newer digest (`stable is ahead`). Stable is ahead after a manual repoint or a bootstrap. It is also ahead in the first days of RFC 018 phase 3. Until then, Promote wrote the bare tags. Stable does not move back. The **Gate verdict** column shows the decision of the gates for the soaked digest.

Run it locally (read-only; needs `skopeo`, `gh` and a full-history clone):

```bash
python3 scripts/config.py generate
python3 scripts/promote-stable.py evaluate --cell 'albacore:gnome,yellowfin:gnome' --summary ''
```

`--mode promote --plan plan.json` also writes the plan. `apply --plan plan.json` writes the tags; it needs a registry login that can write packages.

### Soak-After trailer

A commit can ask for a longer soak with the trailer `Soak-After: <N>d`, where N is 1 to 30. Each image that contains the commit stays on `:testing` for N days before it can go to `:stable`. The gate uses the largest N in the range, and the longer of N and `soak_days` applies.

Add `Soak-After: 7d` when a change can break a boot or an update:

- `build_scripts/desktop/**`
- `files/usr/bin/tunaos-luks-*` and `files/usr/share/ublue-os/just/60-tunaos-luks.just`
- bootloader or initramfs configuration
- `system_files/**` paths for `bootc`, `rpm-ostree` or `systemd` update units

[AGENTS.md](../AGENTS.md#soak-after-trailer) gives the same rule to agents.

---

## Scheduled verification cadence

[#5856](https://github.com/tuna-os/tunaOS/issues/5856) asked for fewer scheduled job-minutes. Three decisions came from it:

| Workflow | Decision | Reason |
|---|---|---|
| `build-sailfin.yml`, `build-yellowfin.yml`, `build-skipjack.yml` | Stay daily | The issue asked for fewer runs only until these variants are green. When the decision was made, [MATRIX-STATUS.md](MATRIX-STATUS.md) showed nearly all of their desktop cells green. One failed flavor makes a run red while the other flavors still publish. |
| `desktop-contract-sweep.yml` | Stays daily | Its criteria have `freshness_sla_days: 2` in `.github/green-criteria.yml`. Stable promotion also needs a sweep result from after the candidate entered `:testing`. |
| `daily-verify.yml` | Manual only | It pulled three images each day that the sweep also covers. The sweep now runs the same checks on each image that it pulls. |

The sweep reads the `:<flavor>-testing` tag of each cell (`flounder:gnome-sid-testing` for a suffixed variant), not the bare `:stable` tag. That ring supplies the promotion candidates, so a broken `:stable` image cannot hold its own fix ([#5858](https://github.com/tuna-os/tunaOS/issues/5858)). The result describes the newest `:testing` image, which can be newer than the soaked candidate.

The sweep records these checks in `bootc_status` and `bootc_reason` in `result.json` and `all.json`:

- The label `containers.bootc` is `1`.
- The label `ostree.bootable` is `1`.
- `bootc install print-configuration` exits 0.

`bootc_status` is `pass`, `fail` or `untested`. A `fail` makes the sweep run red, and `scheduled-failure-alert.yml` then opens an issue. It does not change `status` or `omissions_status`, so it does not hold a stable promotion. `guppy` is always `untested` ([#657](https://github.com/tuna-os/tunaOS/issues/657), [#658](https://github.com/tuna-os/tunaOS/issues/658)).

**Measured once.** This is a dated record of [run 52990218505](https://github.com/tuna-os/tunaOS/actions/runs/52990218505), measured on 2026-12-31. It is not current status. The run compared 7 days before (2026-12-16 to 2026-12-22) with 7 days after (2026-12-24 to 2026-12-30).

| Workflow | Window | Runs | Job-min/day | Jobs/run | Peak slots | Wall time median (min) | Wall time max (min) | Failure rate | Cancelled runs |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `build-sailfin.yml` | before | 8 | 345.7 | 48.2 | 12 | 279.8 | 682.8 | 4/8 (50.0%) | 0 |
| `build-sailfin.yml` | after | 7 | 322.1 | 47.4 | 13 | 69.9 | 153.1 | 1/7 (14.3%) | 0 |
| `build-yellowfin.yml` | before | 8 | 486.6 | 61.5 | 22 | 166.8 | 954.4 | 8/8 (100.0%) | 0 |
| `build-yellowfin.yml` | after | 7 | 460.7 | 59.1 | 23 | 65.3 | 214.0 | 1/7 (14.3%) | 0 |
| `build-skipjack.yml` | before | 8 | 464.6 | 60.5 | 17 | 274.6 | 678.1 | 8/8 (100.0%) | 0 |
| `build-skipjack.yml` | after | 7 | 366.9 | 45.1 | 19 | 124.3 | 145.9 | 3/7 (42.9%) | 0 |
| `desktop-contract-sweep.yml` | before | 8 | 179.6 | 62.6 | 8 | 101.8 | 345.6 | 5/8 (62.5%) | 0 |
| `desktop-contract-sweep.yml` | after | 7 | 155.3 | 62.6 | 8 | 23.0 | 123.0 | 2/7 (28.6%) | 0 |
| `daily-verify.yml` | before | 7 | 5.0 | 4.0 | 3 | 8.6 | 66.5 | 0/7 (0.0%) | 0 |
| `daily-verify.yml` | after | 0 | 0.0 | n/a | 0 | n/a | n/a | n/a | 0 |
| **All** | before | 39 | 1481.6 | 48.5 | 25 | 137.7 | 954.4 | 25/39 (64.1%) | 0 |
| **All** | after | 28 | 1305.0 | 53.6 | 32 | 68.0 | 214.0 | 7/28 (25.0%) | 0 |

- Only runs with the event `schedule`, created in the window (UTC, both days inclusive), and all their attempts.
- Job-minutes: run time of the jobs that ran, divided by the days in the window. Skipped jobs and jobs that never started count as zero.
- Jobs/run: skipped jobs are excluded.
- Peak slots: the most jobs that ran at the same time. It covers only the workflows in this table, not the whole organization.
- Wall time: observed, from the first job start to the last job end of a run, including any wait before a new attempt. It stands for the "wall critical path" in the issue.
- Failure rate: runs that concluded `failure`, `timed_out` or `startup_failure`, out of all completed runs. A run has the conclusion of its last attempt. Cancelled runs are in the total and also have their own column.

How to read it:

- Total job-minutes per day fell from 1481.6 to 1305.0. The drop is 176.6 (12%), well short of the 500-1,150 estimate in the issue.
- The three builds and the sweep stayed daily. The cadence change removed only the scheduled `daily-verify.yml` runs, which used 5.0 job-minutes per day before.
- The total median wall time fell from 137.7 to 68.0 minutes, and the maximum from 954.4 to 214.0 minutes.
- The total failure rate fell from 25/39 (64.1%) to 7/28 (25.0%).
- The cadence change did not alter their schedules. Do not credit it with their differences in job-minutes, failure rates or wall times. Other changes landed in the same period, and each window is only 7 days.
- Two totals went up: peak concurrent slots (in the listed workflows only) from 25 to 32, and jobs per run from 48.5 to 53.6. The second total also reflects that the small `daily-verify.yml` runs left the average.

---

## Flavor Resolution

`scripts/resolve-flavor.sh` maps any flavor to its build parameters:

```bash
$ ./scripts/resolve-flavor.sh yellowfin gnome-nvidia
CONTAINERFILE="Containerfile.overlay"
DESKTOP_FLAVOR="desktop"
ENABLE_HWE="0"
ENABLE_NVIDIA="1"
OVERLAY_TYPE="nvidia"
PARENT_FLAVOR="gnome"
```

---

## The Manifest Installer

DE packages are installed by `build_scripts/desktop/install-desktop.sh`, which reads `manifests/desktops/<de>.yaml`. `python3 scripts/config.py generate` writes that file from the `[desktops.<de>]` table in `tunaos.toml`, and git ignores it. Edit `tunaos.toml`, not the YAML. This is an example of a generated file:

```yaml
# manifests/desktops/kde.yaml
display_manager: sddm
packages:
  fedora:
    groups: [kde-desktop]
    packages: [sddm, dolphin, konsole, ...]
  el10:
    groups: ["KDE Plasma Workspaces", ...]
    optional: [kdeconnect, nvtop, ...]
  apt:
    - kde-plasma-desktop
    - sddm
versionlock: [plasma-desktop, "qt6-*"]
```

Supports: dnf (Fedora/EL10), apt (Ubuntu/Debian), pacman (Arch/CachyOS).

---

## Image Refs and Pinning

Three sources of image metadata, consolidated via `scripts/resolve-image.sh`:

| Source | Contains |
|--------|----------|
| `tunaos.toml` | `base_image` per variant |
| `image-versions.yaml` | Digest pins for common/brew/zirconium + download versions |
| `registry-map.yaml` | Mirror overrides |

Usage: `./scripts/resolve-image.sh yellowfin common` → full `image@sha256:...` ref.

---

## Local Development

```bash
just build yellowfin gnome             # build locally
just qcow2 yellowfin gnome             # generate VM disk
just verify-disk ./yellowfin-gnome.qcow2  # QEMU boot check
just iso yellowfin gnome               # build ISO via tacklebox
```

---

## Tooling

### Boot gates

Corral runs the boot gate. `scripts/corral-boot-gate.sh` gives the image to `corral vmtest`. Corral installs the image to a disk and boots the disk under QEMU with UEFI. The script then reads the contract markers on the serial console. The Gate job in `reusable-build-image.yml` and the PR gate step use this script. The CI contract declares the PR gate in `.github/green-criteria.yml`.

The verdict is the same as the verdict of `scripts/iso-e2e.sh --disk`:

- **Pass:** `TUNAOS_DESKTOP_CONTRACT_OK` is on the console. Also, `TUNAOS_BASE_CONTRACT_FAIL` does not occur in the next 120 seconds.
- **Fail:** a contract `FAIL` marker, an emergency shell, or a kernel panic is on the console. Corral stops the wait when one of these occurs.
- **Fail:** no marker occurs before the timeout.

The disk agrees with `just qcow2`. A sealed image gets ext4, and other images get xfs. `TUNAOS_QCOW2_FILESYSTEM` overrides this choice. The kernel arguments are the same, and the boot entry also gets `tunaos.countme=0`. Thus a gate guest never sends an adoption report, from the first boot.

`image-versions.yaml` pins the Corral commit in `downloads.corral`, and `scripts/install-corral.sh` builds that commit. The workflow `corral-boot-gate.yml` boots one ostree image and one composefs image through the script when a pull request changes the script. A change to `image-versions.yaml` does not start this workflow, because Renovate changes that file many times each week. The `Boot-verify image (PR gate)` step in `tuna-pr-images.yml` uses the pinned Corral in each cell.

The Tuna cells build in the merge queue (`merge-queue-builds.yml`), not on a pull request; the exceptions are the base image branches, a fork's pull request and the `full-matrix` label. A queue entry builds the reduced set, one cell per recipe family plus the variants whose own files changed. It boots only three of them: skipjack (EL10), sailfin (openSUSE) and grouper (Ubuntu). The input `pr-boot-verify` of `build-variant.yml` and `reusable-build-image.yml` turns the boot off for the other cells. It is `true` unless `tuna-pr-images.yml` sets it. The canary cells and the nightly builds always boot. A boot failure in a cell that the queue does not boot shows up in the nightly Gate. `tests/test_pr_boot_cells.py` pins the three cells.

The GPU-routed compositors (cosmic, niri, xfwl4) use `just qcow2` and `scripts/iso-e2e.sh --disk`, because Corral has no virgl display. The Gate does not schedule these flavors at this time. For the same reason, the boot step of a pull request build skips them.

For a KubeVirt cluster, `scripts/boot-gate.sh` checks for `--karg` support in both fresh and resumed guests. It passes `tunaos.countme=0` before boot, or exits 77 before it creates a guest. See the [measured cause and test](ci-troubleshooting/confirmed-gate-failures.md#automated-corral-guests-could-enter-adoption-counts).

#### Hardware overlay gate

A hardware-profile flavor (for example `bonito:gnome-x13s`) targets a board that CI does not have. Most of these flavors build only for arm64. The Gate and the check of the desktop contract run only on x86, so they never see these images. Promote accepts a skipped gate, so before this gate only Sign came before Promote.

The `Hardware overlay gate` job in `reusable-build-image.yml` runs when the `hardware-profile` input is not empty. `build-variant.yml` passes the flavor's `hardware` value in that input. The job uses a runner of the image's architecture and checks the index digest that the Manifest job pushed:

- `scripts/verify-hardware-overlay.sh` checks the labels and the parent that they name. It reads the inventory that the build wrote and fails on a `MISSING` line. It compares the `kargs.d` file with the profile. It checks that the `devicetree` file is the profile DTB and that the kernel-install hook is present. It checks that the initramfs has the profile drivers and dracut modules and does not have the omitted drivers. It checks that the profile packages are installed. Each package that the image adds to the parent is a profile package, or a profile package needs it. A chain of added packages can link the two. A weak dependency (Recommends) counts as a need. No package of the parent can be missing.
- `scripts/hardware-overlay-install-smoke.sh` runs `bootc install to-disk` to a loop device. The BLS entry must have each profile karg and a `devicetree` line whose file is the profile DTB. Then the script removes the `devicetree` line and boots the disk on a generic QEMU machine (`virt` on aarch64). It waits for a login prompt on the serial console. The board DTB does not describe that machine. This boot checks GRUB, the kernel, the initramfs, ostree and the kargs, not the board.

The gate does not show that the board works. Hardware results go in [X13S-SUPPORT.md](X13S-SUPPORT.md).

#### arm64 boot probe

`arm64-boot-probe.yml` installs and boots the published `linux/arm64` marlin images. It runs every week (`schedule`), by hand (`workflow_dispatch`), and on a pull request that changes the workflow or the probe script (`pull_request`). A pull request run tests the published images, not the diff. A run without inputs uses the flavor `all` and the ring `testing`. The `flavor` input selects one flavor, and the default is `all`. The flavor list comes from `tunaos.toml`. The `ring` input selects the tag: `testing` (the default) reads `marlin:<flavor>-testing`, and `stable` reads `marlin:<flavor>`. The default is `testing` because Promote writes new images to that ring first, and the bare tag moves only after the stable soak. Until then, the bare tag of a new arm64 cell can have no `linux/arm64` image. Each job reads the tag once and tests the `linux/arm64` digest that the tag names. `scripts/arm64-boot-probe.sh` runs `bootc install to-disk` and boots the disk on the QEMU `virt` machine. The job uploads `install.log`, `serial.log` and `verdict.json`.

This is a probe, not a gate. It publishes nothing, and Promote does not wait for it.

- **A pass proves:** this digest installs to a disk, and the disk boots to a login prompt on the serial console.
- **A pass does not prove:** a rendered desktop, or any stage of the seven-stage installer test. The verdict also gives the desktop contract marker (`ok`, `fail`, `waived` or `absent`). The script judges it only with `REQUIRE_CONTRACT=1`. Scheduled and manual runs set it: `fail` or `absent` then fails the job with `stage` `contract`, and `ok` or `waived` passes. A pull request run reports the marker only, because it reads published images and not the diff. The script waits 420 seconds for the marker after the login prompt. The machine has no DRM render node, which COSMIC and niri need. The contract unit has a start limit, and emulation can be slower. The limit was 90 seconds in the images of run 51691671265 and is 300 seconds in images that `install-desktop.sh` builds now.

Status, from the scheduled run [52745491733](https://github.com/tuna-os/tunaos/actions/runs/52745491733) (2026-12-30, `main` at `239218986`, all six flavors, ring `testing`, TCG emulation): on arm64, the boot of marlin to a serial login prompt is **proven** for gnome, kde, cosmic, niri, xfce and tuna. All six jobs passed with the contract marker `ok`. The result holds only for these digests.

Earlier runs tested other images. Run 51691671265 booted all six flavors to a login prompt, but tuna reported the marker `absent` ([row 280](ci-troubleshooting/failures/row-280-the-arm64-boot-probe-reports-contract-marker-absent.md)). In run 51595425357, before it, the kernel stopped with an Oops after switch root for cosmic (row 263 of the [failure catalog](ci-troubleshooting/failures/row-263-the-arm64-boot-probe-reports-stage-boot-login-false.md)). The cosmic digest was the same in those two runs.

| Flavor | Boot to login prompt | `contract_marker` | Image digest |
|---|---|---|---|
| gnome | proven | `ok` | `sha256:f6364a628296fb8d9caa1a083836c36a22b4dfefee9b0ca5289b772052b45665` |
| kde | proven | `ok` | `sha256:94bd49f800ea267ac7eb2f216705ff0ed58f2a598e3340063daf4e30f6b476b7` |
| niri | proven | `ok` | `sha256:3f8c5ed02d307dee9c9c217c7079943a16770c6e6482ab07ecf1e98b4eebdaf9` |
| xfce | proven | `ok` | `sha256:f0f12909b25d86b133e29349346b1733476594e251bd2ad4e67d5cdfa76c2fef` |
| tuna | proven | `ok` | `sha256:a9e5ff62cc99e6883a02f9fbf7f57ea811dcb09b9847d3a8d16bab822b4c2877` |
| cosmic | proven | `ok` | `sha256:f4e615ca612e99f56e45e4f6889263daab71a45543416e73ab3827bf75fdfa86` |

The rendered desktop is **unproven** for all six flavors. The arm64 installer test is **not run**. `image-installer.yml` has a dispatch-only `arm64` input (#6221) that runs only `marlin:gnome` on `ubuntu-24.04-arm`: it resolves the cell with `matrix.py --arch arm64`, builds the medium and publishes nothing. Its first run, 51992376727, stopped at the Flatpak bake with `error: Nothing matches org.tunaos.letters in remote flatpark`, because FlatPark publishes no aarch64 build of `org.tunaos.letters`. When the build arch is not x86_64, `installer-medium/flatpak/bake-flatpaks.sh` now checks each ref with `flatpak remote-info` first. It leaves out an app that its remote does not publish for that arch, prints a `::warning::` line and passes the app to `scripts/check-flatpak-medium.py --absent`, so the check still fails on any other missing or extra app. This matches `flatpak preinstall` in the image, which skips a ref that no remote carries. On x86_64 every declared ref stays mandatory. The `marlin:gnome` arm64 medium build is **proven** by run 52440686121 (2026-12-29, `main`, `arm64=true`, `publish=false`): it built `medium.iso` and left out the four Flatpaks with no aarch64 build (`org.tunaos.compass`, `org.tunaos.decks`, `org.tunaos.tables` and `org.tunaos.letters`). That run ran no stage. The job now also runs the seven stages with `run_e2e.py --arch arm64`: `qemu-system-aarch64` on the `virt` machine with AAVMF and a software TPM, TCG emulation, the USB lane only and an ext4 root. It waits up to 2400 s for SSH and 1800 s for the frontend. Secure Boot and virgl are not supported on arm64. No run of this e2e lane is recorded, so all seven stages are **not run**. The other five marlin desktops are **not run**; the job takes `marlin:gnome` only, until one run shows how long the stages take under TCG.

The earlier run 51493718372 failed for all six flavors, because the root filesystem used fs-verity and the Arch Linux ARM kernel does not support it. The arm64 image now selects xfs (row 249 of the [failure catalog](ci-troubleshooting/failures/row-249-an-installed-marlin-arm64-image-stops-in-the-initramfs.md)).

#### Aurora trial

`aurora-trial.yml` builds the Aurora Silicon stack on Fedora 45 ([ADR 0020](adr/0020-apple-silicon-kernel-and-mesa-stack.md)). It has three jobs.

The `trial` job checks the overlay alone. It builds a local arm64 image from `quay.io/fedora/fedora-bootc:45`, without a desktop, and runs `build_scripts/overlay/asahi.sh` with `ASAHI_STACK=aurora`. Then `scripts/verify-asahi-image.sh --profile aurora` checks the image.

The `recipe` job builds `bonito:gnome` with `just build` on the same `fedora-bootc:45` tag, rootful and without rechunk. Then `just build` adds the `gnome-asahi` overlay through `Containerfile.overlay`, which takes `ASAHI_STACK` (default `asahi`). The job checks that `gnome-shell`, `mutter` and `gdm` are still installed, then runs the verifier. The base change is in this job only: `bonito` stays on Fedora 44.

Each job summary gives the package versions and the `RESULT` line. The workflow runs by hand, and on a pull request that changes a file of the trial. It publishes nothing, and no job waits for it.

A third job, `updater`, unpacks Aurora's `update-aura` packages and runs `tests/aurora_updater/bootbin.py` with them on a scratch root and ESP (ADR 0020, "boot.bin on bootc").


- **A pass proves:** the packages install together, the image has the files that the profile lists, and the updater writes or keeps `boot.bin` as the tests state.
- **A pass does not prove:** a boot on a Mac, a GNOME session or GPU acceleration. All three are **unproven**.

`aurora-trial-families.yml` does the same for the other bases that Aurora's packages install on: `marlin`, `bonito-rawhide` and `wahoo`, each on its own base image from `tunaos.toml`. For each one it builds `gnome`, adds `gnome-asahi` with `ASAHI_STACK=aurora`, checks GNOME and runs the verifier. `flounder-sid` declares no arm64 image, so its job runs the overlay on the bare sid base, without a desktop, and runs the verifier. It publishes nothing. [ADR 0020, Other bases](adr/0020-apple-silicon-kernel-and-mesa-stack.md#other-bases) records the state of each variant.

##### Tests taken from Aurora

Before the build, the trial job runs two steps with scripts in `scripts/aurora/`. They are adapted from [aurora-silicon/fedora-aurora](https://github.com/aurora-silicon/fedora-aurora) at `e4a5f7c62e55b8cc1438f5468ab955b28c880d9f`, MIT licence (`scripts/aurora/LICENSE.fedora-aurora`).

- `test-repository-closure.sh` uses probe packages. It shows that the check refuses a kernel whose `Requires` cannot be met, also when the allowlist leaves the dependency out.
- `check-pinned-release.sh` reads the release, its sha256 and the allowlist from `build_scripts/asahi/install-aurora-stack.sh`. It then runs `dnf5 repoclosure` for aarch64 on that allowlist and the Fedora 45 repositories. It covers all allowlisted packages, also those that the trial image does not install. Run it after you change a pin.

The closure check reads package metadata only. It does not prove that the packages install, start or boot.

The other jobs of Aurora's `checks.yml` test things that the image does not have: Aurora's package recipes and publish steps, the `aurora-repos` package and its key, FEX, and graphics upgrades between Aurora releases. `images/check-basics.py`, which checks Aurora's finished desktop images, is not adopted.

##### Aurora's installer conformance test: not run

[aurora-silicon/aurora-installer](https://github.com/aurora-silicon/aurora-installer) has a conformance test (`macOS/test/conformance`, read at `d1dae1113a1cff0e50b8d2045fec1dd5d1f21e3c`). tunaOS does **not** run it, and has no result from it. It cannot apply to our images yet:

- It replays recorded Macs through the inspection and planning code of Aurora's own macOS installer (`InstallerDryRun`, built with Swift on a macOS runner).
- Each result needs a signed installer catalog and a payload for one distribution and desktop, with the Aurora boot chain on its ESP. tunaOS publishes no such catalog or payload.
- Its list of distributions does not include tunaOS. Its catalog simulator starts from Aurora's live catalogs, so it cannot stand in for a payload of ours.
- Our installer, [bootc-installer-asahi](https://github.com/tuna-os/bootc-installer-asahi), still installs Asahi on its `main` branch (`506c8e1`, read on 2026-12-24).

Revisit it when tunaOS builds an installer payload that Aurora's installer can read.

### PR canary cells (TUNA-2)

`tuna-pr-images.yml` builds five canary cells from the checkout: albacore:gnome, bonito:kde, marlin:cosmic, flounder:xfce and hummingbird:cosmic, one per package family. The cells build in the merge queue, and only when the entry changes a top-level `Containerfile*`, a file under `build_scripts/`, or `tunaos.toml` (`.github/scripts/canary-cell-inputs.sh`). Each cell builds for amd64, does not publish, and runs `verify-desktop-experience.sh` on the built image (`Desktop contract (PR gate)`). Then the PR gate step boots the image, except for the cosmic cells. A failure stops the merge, through the gate job of `merge-queue-builds.yml`. On the same changes, the `arm64 <variant>:<flavor>` jobs build yellowfin, albacore and skipjack GNOME, COSMIC, XFCE and Tuna for arm64 and publish nothing. The build runs the desktop contract, which for GNOME fails below GNOME 50. These jobs do not boot the image, so arm64 boot and install of these EL10 cells are unproven. The EL10 Tuna cells read `tuna-desktop` beta.5 from `rpm/el10/aarch64` on arm64 (#5973). Their arm64 build is measured by the merge queue and their arm64 boot and session are unproven.

`tuna-pr-images.yml` skips a draft pull request. It starts when you mark the draft ready. The selector (`.github/scripts/tuna-pr-build-inputs.sh`) also selects no cell when no pull-request build reads the changed file:

- A `tunaos.toml` change that touches only `[iso_delivery]`. This also selects no canary cell (`.github/scripts/tunaos-config-scope.py`).
- An `image-versions.yaml` change that touches only `fisherman-golang`, `downloads.fisherman` or `downloads.bootc_installer*`. Only `luks-e2e.yml` and the live ISO fetch read these.
- The installer, ISO-transport, qualification, fork-simulation and Gentoo overlay probe scripts that the selector lists.
- The local actions and `.github/scripts` files that the build path does not call.

Shared inputs select all admitted Tuna cells except guppy (fewer on a later push, see below). Guppy runs on changes to `Containerfile.gentoo`, `gentoo-overlay/`, `build_scripts/desktop/gentoo-*`, its own overrides or variant configuration, and the selector itself. An unreadable configuration also selects it. Shared changes are not tested on guppy before merge; the scheduled main-branch Guppy build carries that coverage. Job 159512727890 spent 5,139 seconds building guppy even with the registry layer cache.

Every other path under `scripts/`, `.github/actions/` and `.github/scripts/` still selects the shared matrix. `tests/test_pr_canary_cells.py` fails when a build entry point names a listed script. The detector jobs of `test.yml`, `lint.yml` and `tuna-pr-images.yml` run on `ubuntu-slim`. The `generate_matrix` job of `build-variant.yml` also runs there. These jobs do not wait in the standard runner queue.

`just test-canary-cells` runs the same contract on the published images after a merge.

#### Cell tiers on a later push (#5857)

On a later push to a ready pull request (`synchronize`), a shared input selects one Tuna cell per recipe family: skipjack (EL10), marlin (Arch), flounder (Debian), grouper (Ubuntu), sailfin (openSUSE) and wolffish (Wolfi). The reduced set also keeps each variant that the pull request selects in one of these ways:

- A variant-local path.
- Its own table or `tuna_rollout` record in `tunaos.toml`, also when the edit changes the table structure or comes with a shared edit.
- A background, fastfetch file, lettermark or logo named for it under `system_files/`. A suffix such as `-dark` or `-kde` still names the variant. This does not add `guppy`, which the full selection also leaves out for these files.

Selections from only variant-local paths do not change. If the selector cannot read the base commit or the config, it does not reduce. The canary cells and the boot set do not change.

Opening, reopening and marking a pull request ready build the full selection. To get it again later, use one of these:

- Add the `full-matrix` label. It applies from the next push; adding it starts no run.
- Convert the pull request to draft and mark it ready again.
- Close and reopen the pull request.

A later push does not build the other cells, and it cancels a full run that is still in progress. The nightly builds cover those cells. This includes a shared-file edit that only one of them reads, such as a `[desktops.*.packages.<target>]` section for `eln` or `rawhide`. Add the `full-matrix` label to such a pull request.

The saving is not yet measured. After at least 7 full days, dispatch `measure-ci-cadence.yml` with `workflows=tuna-pr-images.yml`, `event=pull_request`, and before and after windows of 7 or more days on either side of the merge date. Other selector changes made from 2026-12-22 to 2026-12-24 affect the baseline.

### Self-hosted runner experiment

`build-flavor.yml` takes an optional `runner` dispatch input. It threads
through `build-variant.yml` to the image stages of
`reusable-build-image.yml`. Empty keeps GitHub-hosted runners. A label such
as `tuna-ci-bihar` sends amd64 image builds to that self-hosted scale set.

Pull request events never use it. Artifact, manifest, and signature jobs
stay hosted. The self-hosted image must contain podman and buildah. The
build fails early with that message if it does not.

Cache on self-hosted is local first. Persistent podman storage and a local
apt cache on the host carry layers and packages between jobs. The Actions
cache is not the primary cache there. It has a 10 GB limit per repo and it
moves data over the network, which matters on a sporadic link such as
bihar.

Therefore, the apt-cache steps for hosted runners do not run on
self-hosted runners. The buildah layer cache in GHCR stays as the shared
cache. A local registry cache on bihar is the follow-up. See
[local-cache-bihar.md](https://github.com/tuna-os/ci/blob/main/docs/local-cache-bihar.md)
in tuna-os/ci.

#### Per-slot DNF package cache (yellowfin pilot, #5878)

`tuna-ci-bihar` runner pods expose a per-slot host directory in `CI_DNF_CACHEDIR`. `.github/workflows/reusable-build-image.yml` preserves `CI_DNF_CACHEDIR` across `sudo --preserve-env`. When `VARIANT=yellowfin` and `CI_DNF_CACHEDIR` is non-empty, `scripts/build-image-inner.sh`:

1. Rejects relative paths and `/` or `/var` paths (`readlink -m`), creates the host directory if absent, and bind-mounts `${CI_DNF_CACHEDIR}:/run/ci-dnf-cache` on the primary build only (not `Containerfile.final`). Mounting outside `/var` avoids `bootc` and `build_scripts/99-cleanup.sh` wipes, and using a fixed container mount path avoids varying Containerfile layer keys across slots.
2. In the container, `build_scripts/lib.sh` checks both that `/run/ci-dnf-cache` (or `TUNAOS_CI_DNF_CACHEDIR`, stripping any trailing `/` unless `/`) is a directory and that it appears as an active mountpoint in `/proc/self/mountinfo` (or `TUNAOS_CI_DNF_MOUNTINFO` in tests) before prepending `build_scripts/ci-dnf-bin` to `PATH`. `build_scripts/ci-dnf-bin/dnf` enforces the same `/proc/self/mountinfo` mountpoint check (passing through unchanged if the directory is absent or unmounted, e.g. an empty `/run/ci-dnf-cache` left in a `SKIP_RECHUNK=1` image), and otherwise injects `--setopt=cachedir=/run/ci-dnf-cache --setopt=keepcache=1` when calling the real `dnf`, except for `dnf clean all` and `dnf clean packages` (found among the positionals, so `dnf -y --enablerepo foo clean all` is covered too; `build_scripts/99-cleanup.sh` runs `clean all`) and `--version` / `-h` / `--help`. `build_scripts_hash` includes `build_scripts/ci-dnf-bin/dnf`.
3. During Pass 2 rechunk, `scripts/build-image-inner.sh` sets `CHUNKAH_EXTRA_PRUNE="--prune /run/ci-dnf-cache"` on `podman run` so `chunkah` excludes the mountpoint on both rpmdb and non-rpmdb branches.

When `CI_DNF_CACHEDIR` is unset (hosted builds) or `VARIANT` is not `yellowfin`, no `--volume`, wrapper flags, or `chunkah` prune flag are added.

**Unproven in CI:** no `yellowfin` build on `tuna-ci-bihar` with `CI_DNF_CACHEDIR` set has run yet, so cache population/reuse and whether `buildah` leaves an empty `/run/ci-dnf-cache` directory on `SKIP_RECHUNK=1` builds remain unproven (`tests/test_yellowfin_bihar_dnf_cache.py` exercises the wiring with tool stubs).

---

## Renovate (Automated Updates)

`renovate.json` extends the shared `tuna-os/.github` policy and tracks:

- image digest pins (`image-versions.yaml`)
- SHA pins of GitHub Actions
- Git submodules
- pinned download versions

Routine minor, patch, pin, and digest updates may automerge only after required
CI and branch protection pass. Major updates and repository-specific holds
need human review. The config gate runs both Renovate's schema validator
and `scripts/check-renovate-automerge-policy.py`, because schema-valid rules
can still violate the org automerge boundary. See
[DEPENDENCY-FRESHNESS.md](DEPENDENCY-FRESHNESS.md) for the org policy,
Dependabot coordination, and monthly health check.
