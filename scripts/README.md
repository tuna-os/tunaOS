# scripts/ — build orchestration & tooling

Scripts in this directory run on the **build host** (outside the container).
They orchestrate image builds, CI pipelines, ISO generation, and
verification — as opposed to `build_scripts/`, which runs **inside** the
container during `podman build` (see `build_scripts/README.md`).

Invoked by:
- `just` (via `just build`, `just iso`, etc. — see `just/`)
- GitHub Actions workflows (`.github/workflows/`)
- Developers directly on the command line

## Key scripts

| Script | Purpose |
|---|---|
| `resolve-flavor.sh` | Routes a variant/flavor to its Containerfile, target, parent, and build flags |
| `resolve-image.sh` | Resolves image references (base, common, brew, akmods) |
| `build-image-inner.sh` | The build engine (env-var driven) |
| `verify-image-hostname.sh` | Fails a built image that ships an `/etc/hostname` with a name in it, read with `podman cp` (`build-image-inner.sh` runs it after each build) |
| `evidence-bundle.sh` | Normalizes a gate's logs and verdicts under `evidence/<variant>/<flavor>/<arch>/` |
| `qualify-image-packages.py` | Verifies stock/addition base, desktop and overlay images for all six native package routes and emits retained per-route evidence |
| `config-only-image-qualification.py` | Uses the primary TOML compiler to build/gate local stock and config+owned-asset-only Yellowfin/RPM and Grouper/APT image evidence; no publication or install/boot claim |
| `gen-build-health.py` | Writes `docs/build-health.json`, the feed of tunaos.org/build-health, from `docs/matrix-provenance.json` and Actions run metadata |
| `contracts/targets.py` | Derives `schemas/build-health-required.json`, the targets that the build-health feed must report, from `tunaos.toml`. tuna-os/docs runs it at this path to check its copy |
| `gen-ci-lanes.py` | Generates the PR/post-merge/scheduled workflow inventory in `docs/CI_SPEC.md` |
| `fork-simulation.py` | Classifies PR workflows and generates synthetic fork events for the weekly `act` simulation |
| `run-fork-simulation.sh` | Executes the classified workflows under `act` for the requested contributor personas |
| `fork-simulation-gh` | Serves the synthetic PR API fixture for simulated workflows; rejects every unlisted request without contacting GitHub |
| `sync-upstream-snapshots.sh` | Syncs and drift-checks the `_upstream-snapshots/` tree |
| `iso-e2e.sh` | Orchestrates ISO/disk E2E modes: live smoke, SSH, `--luks` install + unlock, app launches |
| `installed-lifecycle-pilot.py` | Boots a disposable installed Skipjack/GNOME qcow2 through an exact A → B update and B → A rollback, retaining schema-defined evidence |
| `lib/e2e-visual.sh` | Captures and evaluates QEMU framebuffer evidence for the E2E harness; unit-testable without a VM |
| `install-checkpoints.py` | OCRs the frames `iso-e2e.sh` captured and asserts them against `tests/install-pipeline-screens.yaml` (see `docs/INSTALL-PIPELINE-CHECKPOINTS.md`) |
| `installer-walkthrough.py` | Drives the installer frontend with `sendkey` and asserts its pages against `tests/installer-screens.yaml` |
| `check-upstream-snapshot-size.sh` | Fails refreshes that exceed the snapshot size or change budget |
| `audit-git-blobs.py` | Inventories oversized blobs reachable from selected Git refs; see the [rewrite runbook](../docs/GIT-HISTORY-REWRITE.md) |

See `docs/AGENT_GUIDE.md`'s Key Files table for the fuller list and how
these fit into the overall build pipeline (`docs/PIPELINE.md`,
`docs/build-pipeline.md`).

## Fork config

A fork edits `tunaos.toml`; `config.py` validates it and writes its adapters.
`config.py migrate-fork-config --legacy OLD.yaml [--write]` converts a retired
YAML fork config; see [PRIMARY-CONFIG-MIGRATION.md](../docs/PRIMARY-CONFIG-MIGRATION.md#migrating-a-legacy-fork-config).
