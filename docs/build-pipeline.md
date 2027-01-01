# TunaOS Build Pipeline Guide

This document provides an overview of the CI/CD pipeline for TunaOS. The
pipeline builds images on staggered schedules and publishes them with
per-flavor tags after the required verification jobs pass. For the detailed,
maintained architecture, see [PIPELINE.md](PIPELINE.md) and the
[Developer Guide](DEVELOPER-GUIDE.md).

## 🏗️ Architecture Overview

Most variant entry points run daily on staggered schedules. A successful build
first writes a `<flavor>-candidate` manifest. The reusable workflow verifies that
candidate and then promotes it to the user-facing `<flavor>` tag. `latest` does
not represent all desktops; each flavor has its own tag.

### Variants

`tunaos.toml` is the source of truth for the build matrix. Do not
copy a static subset from this page into automation: variants and their flavor,
platform, ISO, and QCOW2 availability are declared there. The generated
[Matrix Status](MATRIX-STATUS.md) provides the current per-cell verification
view, and the root [README](../README.md#choose-your-image) summarizes the
published and local-build-only images for readers choosing a base.

### Flavors (4-stage DAG; source of truth: `tunaos.toml`)

| Stage | Flavors | Description |
|---|---|---|
| 1 | `base` | Minimal OS (required for all downstream stages) |
| 2 | `base-hwe`, `base-nvidia`, `gnome`, `cosmic`, `kde`, `niri` | HWE/nvidia base layers + desktop environments |
| 3 | `<de>-hwe`, `<de>-nvidia` (e.g. `gnome-hwe`, `kde-nvidia`) | DE layered on HWE or nvidia base |
| 4 | `gnome-nvidia-hwe` | GNOME + nvidia + HWE combined |

Flavor availability varies per variant — e.g. `marlin` omits GNOME 50 (Arch ships the latest GNOME natively).

### Hardware Enablement (HWE)

HWE is a dedicated `base-hwe` layer (stage 2), not bundled with any desktop. It provides:
- **kernel**: `coreos/fedora` via `ublue-os/akmods`
- **NVIDIA drivers**: `ublue-os/akmods-nvidia-open` using coreos-stable builds

Desktop HWE images (`<de>-hwe`) layer on the corresponding desktop image in
stage 3. NVIDIA images (`<de>-nvidia`) do the same. Both paths use
`Containerfile.overlay`; `OVERLAY_TYPE` selects the hardware layer and
`PARENT_FLAVOR` identifies the desktop parent. The stage-2 `base-hwe` and
`base-nvidia` cells remain independently buildable base images.

---

## 🔄 Workflows

### Image package checks

Run `qualify-image-packages.yml` by hand to check all six base routes. It does
not publish images. Each route builds a stock base, a base with one added
package, and a desktop with that package. EL10 also builds an HWE image.

The cells in `tests/fixtures/package-qualification-cells.json` must use flavors
with `build_image = true`. Debian uses `flounder:xfce`; `flounder:gnome` is off.
The builds share local layers through Buildah's `--layers` flag. The cache key
includes `build_scripts/lib/image-packages.tsv`, so a package change cannot
reuse the stock package layer. Each job keeps its plan, report and build logs.

### 1. Unified Build (`build-variant.yml`)

The shared orchestrator called by the per-variant `build-<variant>.yml` entry
points and the manual `build-flavor.yml` dispatcher.

- **Triggers**:
  - Schedule: staggered daily schedules in most per-variant entry points
  - Manual: per-variant dispatchers or `build-flavor.yml`
  - Pull request: the repository's PR workflows select the affected build and
    validation lanes; PR candidates are never promoted
- **Process**:
  1. **Matrix Generation** (`generate_matrix`): reads `.github/build-config.yml` via `yq` + `jq`, emits one matrix per stage (S1–S4). Only flavors with `build_image: true` enter the matrix. Current counts come from that source file; the generated [Matrix Status](MATRIX-STATUS.md) page is the current per-cell view.
  2. **Stage 1** (`build_base`): builds `{variant}:base` for every variant in parallel
  3. **Stage 2** (`build_stage2`): builds `base-hwe`, `base-nvidia`, and all desktop flavors (gnome, kde, niri, cosmic) — runs after all stage 1 complete
  4. **Stage 3** (`build_stage3`): builds `<de>-hwe` and `<de>-nvidia` — runs after all stage 2 complete
  5. **Stage 4** (`build_stage4`): builds `gnome-nvidia-hwe` — runs after all stage 3 complete
  6. **Artifacts** (`build_artifacts_s2`, `build_artifacts_s3`, `build_artifacts_s4`): per-stage artifact jobs build ISOs through the Tacklebox adapter (`scripts/build-iso-tacklebox.sh`; the local `just iso` recipe calls the same path) and QCOW2s for combo cells where `build_iso: true` / `build_qcow2: true`. Each stage's artifacts depend only on that stage's image builds.
- **Key Features**:
  - **DAG enforcement**: jobs use `needs` to enforce stage ordering; within a stage, `fail-fast: false`
  - **Multi-platform artifacts**: `linux/amd64` and `linux/arm64` ISO/QCOW2 matrices per stage for multi-arch variants (#1378)
  - **Cosign signing + SBOM** with transient error retry and deadline backoff for all published images (#1377)
  - Pull-request builds do not promote user-facing tags

#### ISO delivery cutover

`iso_delivery` in the authoritative `tunaos.toml` (and its generated
`.github/build-config.yml` adapter) is the reviewed switch between
browser-first delivery and routine publication of prebuilt ISOs to R2. Each
`cutover_targets` entry uses an exact `variant` / `flavor` / `platform`
identity. Each entry also needs `browser-qualified` status, a date, and an
`evidence` digest. If no entry matches, scheduled and explicit publication
continue through the prebuilt path.

The evidence is a `BrowserIsoQualificationReceipt/v1` from the
`iso-builder-ci.yml` workflow of `tuna-os/escape-hatch` on `main`. Before the
builder moved there, `tuna-os/iso-builder` made the receipts. Those stay valid
by digest (`iso-qualification/retired-producer-receipts.txt`), and a new
receipt from that repository is refused. The receipt is for one ISO from
the browser builder. That ISO passed the plain leg and the LUKS leg of the
strict guest test. Each leg installs through the GUI and boots cold without
the ISO. It then creates the GNOME account. A warm boot with a new boot ID and
a GDM login follow.

The workflow attests the receipt with build provenance.

The receipt image is the published image of the target, because users
install that image. A variant can set `publish_name` or `tag_suffix`. Then
the image is not `<variant>:<flavor>`. For example, the image for
`flounder-sid` GNOME is `flounder:gnome-sid`.

To add a target, do these steps:

1. Run `python3 scripts/collect-qualification-receipt.py <run-id> <slug>`.
   The script checks the run and the attestation, then validates the receipt.
   It writes the exact receipt bytes to
   `iso-qualification/receipts/<sha256>.json` and prints the entries.
2. Add the printed entries to `cutover_targets` and the R2 names to
   `retained_r2_isos`.
3. Run `python3 scripts/nvidia-sync.py --write` to add any matching `inherits`
   entries for built nvidia siblings, then run `python3 scripts/config.py generate`.
   CI also checks sync with `scripts/nvidia-sync.py --check` and refreshes
   missing entries via `.github/workflows/nvidia-sync.yml`.
4. Commit `tunaos.toml` and the receipt file in one pull request.

For a target that already has an entry, the job `import-receipts` of the
`Matrix Status` workflow does these steps each day
(`scripts/import-qualification-receipts.py`) and opens one pull request from
`automation/strict-receipts`. It adds no new targets. It needs the ISO artifact
of the run, because the receipt names it. A strict run keeps that artifact for
3 days unless the dispatch sets `retain_iso_artifact_days`. *Live overlay* in
`docs/MATRIX-STATUS.md` lists the targets whose receipt has been behind the
pinned installer for more than 3 days.

The script prints only a `linux/amd64` entry, also when the flavor builds
arm64. The policy refuses an arm64 entry in `cutover_targets`, because an
amd64 receipt does not prove arm64. The policy also refuses an entry if the
receipt file is missing, has a different digest, breaks a contract rule or
names a different target. The `qualified_at` value must be the receipt date.
`amd64/v2` targets stay on the prebuilt path.

An nvidia flavor has no receipt of its own. The guest test has no GPU, so it
cannot prove the driver. The maintainer decided to assume nvidia when its
desktop qualifies. Such a flavor uses `inherits = "<sibling>"` in place of
`evidence`: `gnome-nvidia` inherits `gnome`, and `gnome-nvidia-hwe` inherits
`gnome-hwe`. The sibling must have its own receipt-backed entry for the same
variant and platform.

The entry copies the date of that receipt. The policy refuses any other use
of `inherits`. Retention rules are the same.

A cut-over target with a native ISO must retain its `-latest` pointer. A fully cut-over group must retain `<variant>-latest.iso`. The policy does not need a versioned (dated) object. R2 holds none for the grouped ISOs. The goal is to stop using R2.

The browser builder reads its targets from a catalog snapshot. Make that
snapshot with `scripts/generate-catalog-snapshot.py`, not by hand. The script
writes one target for each platform of each built flavor in `tunaos.toml`. It
reads the published image index for each target. A target is `qualified` only
if a committed receipt names its variant and flavor and the registry still
holds the receipt image.

The image tag moves to a new digest at each daily build. The `linux/amd64`
target then continues to build the receipt image:
`resolvedInputs.platformManifestDigest` is the receipt digest, and
`facts.digest` is the current digest of the tag. The installed system still
follows the tag. If the registry no longer holds the receipt image, the target
is `stale-qualification-receipt`.

A `linux/arm64` target is never `qualified`. The qualification run boots an
amd64 guest. Its receipt does not prove an arm64 install or boot, because the
kernel, bootloader and initramfs differ. Each arm64 target is `unqualified`
with the reason `platform-has-no-receipt-basis`, also when an amd64 receipt
exists for the same variant and flavor. It builds the current arm64 image of
the tag. Only a receipt from an arm64 guest can change this, and until then
arm64 keeps its native ISO.

With `--offline --prior <file>`, the script reads no registry and keeps the
availability and facts of the old snapshot. It keeps a receipt image only if
the old snapshot used that image. Give the output to
`iso-builder/scripts/sync-catalog-snapshot.py` in the `tuna-os/escape-hatch`
repository.

A `qualified` target can still install an old system. Each run prints a
`stale pin:` line on stderr for these two cases (tunaOS#5971):

- The installer was in use before the TPM enrollment fix of 2026-11-10
  (fisherman#360). A later receipt for the same installer digest does not
  change this, because the digest names the same bytes.
- The receipt is older than `--max-pin-age-days` (default 30) and the tag has a
  newer image.

The script does not qualify a target of the first case. It makes the target
`unqualified` with the reason `installer-predates-tpm-fix`, and prints a
`dropped:` line. This removes the browser download (maintainer decision of
2026-12-22 on tunaOS#5971). A new receipt with a newer installer makes the
target `qualified` again. `--no-drop-pre-fix-installers` keeps these targets
`qualified`, for diagnosis only. Do not publish such a snapshot.

`--fail-on-stale-pins` stops the run with exit code 1 if a stale pin is left. A
target that stays `qualified` is not a proof that TPM unlock works: the receipt
has no TPM result.

Escape Hatch does not offer every target. With
`--installer-results docs/matrix-provenance.json` the script adds `offer.app` to
each entry (`scripts/lib/catalog_offer.py`):

| State | Meaning | In Escape Hatch |
| --- | --- | --- |
| `offered` | The newest result for this target is a pass: the scheduled `image-installer.yml` run, or the target's own browser receipt. | In the normal list. |
| `untested` | No result, or a pass older than 14 days on another image. | Only with the "Show untested images" switch, labelled "Not tested". |
| `withheld` | The newest result is a failure, or the live overlay carries an installer from before the TPM fix. | Never. |

- The entry names the test, its run, its date, and both digests: the image that
  was tested and the image of the tag. The scheduled test installs the image with
  an installer medium. It does not test the ISO that the app builds.
- A pass counts only for the target it ran on. An arm64, amd64/v2 or NVIDIA
  target stays `untested`, and `related` names the result of the nearest target
  that has one.
- Nobody edits a list. A target comes back at the next catalog refresh after it
  passes, or after its overlay is rebuilt with a newer installer.
- A failure stays until a newer pass. A result that is missing from the board
  keeps the one from the prior snapshot, with its date.
- The script writes nothing and exits 1 if the board cannot be read, or if more
  than 15% (at least 5) of the offered targets go in one refresh. The catalog
  then stays as it was. `--accept-offer-drop` accepts such a drop after a person
  has checked the evidence.

The browser builder ignores `offer.app` for its own downloads: it needs a
receipt (`qualification`).

The workflow closes R2 publication for a group only if every buildable flavor
in its offline store has an exact cutover entry. Partial qualification keeps
the group open. `scripts/iso-delivery-policy.py` evaluates both matrix forms.
This keeps the two workflows in sync.

See the [R2 exit plan](r2-exit.md) for what still publishes to R2 and how to retire it.

Before you add a cutover target, record every existing versioned and `-latest`
ISO basename in `retained_r2_isos`. Keep this list after a rollback. If you
remove a target, publication resumes and retains those objects.

When a requested versioned or latest name is in `retained_r2_isos`, the shared
uploader writes a fresh ISO and unchanged signed sidecars under a
`-snapshot-sha256-<prefix>` name. It also updates
`<variant>-<flavor>-latest[...].json` (`TunaOSIsoResolution/v1`) with the
current signed download. After rollback, download surfaces use this resolver,
not historical `-latest.iso` objects. The retention workflow protects each
resolver target, every explicit retained ISO, and each sidecar. Superseded
snapshots age out after 14 days. Policy validation rejects a published target
or fully covered group without a retained latest pointer and a retained
versioned ISO.

### 2. Pull Request Checks

Pull requests run the repository's validation workflows and any selected image
build lane without promoting user-facing tags. The exact selection logic lives
in the workflow files and CI contract tests; it is intentionally not duplicated
as a static flavor list here.

The legacy monolithic `build.yml` (and its `generate-release.yml` companion)
were removed in 2026-09; `git log --all -- .github/workflows/archive/` has
them if the history is needed.

---

## 🛠️ Scripts & Tools

The pipeline relies on several helper scripts in the `scripts/` directory and Justfile recipes:

- **`reusable-build-image.yml`**: Shared CI job for image build, multi-arch
  manifest assembly, signing, SBOM generation, candidate verification, and
  promotion.
- **`generate_matrix`** (in `build-variant.yml`): `yq` + `jq` pipeline that reads `build-config.yml`, keeps the flavors marked `build_image: true`, and emits per-stage JSON matrices.
- **`build-iso-tacklebox.sh`** + `just iso`: Tacklebox-backed bootc→ISO builder using `ghcr.io/tuna-os/tacklebox`. CI may invoke the adapter directly; the `iso` recipe is the local entry point. This replaces the legacy anaconda-based ISO path.
- **`iso-e2e.sh`**: QEMU+OVMF+KVM end-to-end harness for ISO and installed-disk
  checks; it captures screenshots and serial logs and validates readiness. The
  PR image gate builds a QCOW2 and uses this harness. QEMU sets the marker
  for CI before boot to exclude adoption reports.
- **`dnf_retry`** (in `build_scripts/lib.sh`): Retries transient EPEL/RPM fetch failures up to 4 attempts with exponential backoff.

---

## 📖 How-To Guides

### How to Manually Trigger a Build
1. Go to the repository's **Actions** tab.
2. Select **Build Flavor** (`build-flavor.yml`) for a specific matrix cell, or
   select a per-variant build workflow.
3. Click **Run workflow** and choose the inputs shown by that workflow.
