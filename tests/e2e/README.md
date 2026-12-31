# End-to-end tests

This directory is a pointer, not a new test suite — tunaOS already has
substantial E2E coverage, just not under this path:

- [`.github/workflows/iso-e2e.yml`](../../.github/workflows/iso-e2e.yml) +
  [`scripts/iso-e2e.sh`](../../scripts/iso-e2e.sh) — boots the live ISO under
  QEMU and asserts the installer frontend actually appears.
- [`.github/workflows/luks-e2e.yml`](../../.github/workflows/luks-e2e.yml) —
  drives fisherman over SSH through a full disk install (including the
  encrypted path) and asserts the resulting system boots.
- [`.github/workflows/bootc-lifecycle.yml`](../../.github/workflows/bootc-lifecycle.yml) —
  published-manifest, bootc-label, install-configuration, alias, and
  containerized desktop sanity checks (the `lifecycle` job; these do **not**
  update or roll back an installed system), plus the weekly
  `installed-lifecycle` job, which installs `:gnome-testing` of Yellowfin
  (ostree) and Albacore (composefs) to a disk and runs the A → B → A pilot
  below against the `:gnome-candidate` digest. A cell whose candidate already
  is `:testing` is skipped, not passed.

## Btrfs root sweep (#4906)

Both ISO E2E and LUKS E2E take an `allow_btrfs` boolean input. It defaults to
`false`, which keeps the cell's default: btrfs for the cells in `tunaos.toml`
`[installer] btrfs_cells`, ext4 or xfs for the rest. Scheduled and PR runs
therefore measure what each cell ships. Pass `true` to force btrfs for one cell
at a time:

```bash
gh workflow run iso-e2e.yml --repo tuna-os/tunaos \
  -f variant=bonito -f flavors=gnome -f allow_btrfs=true
gh workflow run luks-e2e.yml --repo tuna-os/tunaos \
  -f variant=bonito -f flavor=gnome -f allow_btrfs=true
```

The input sets `TUNAOS_INSTALLER_ALLOW_BTRFS=1` on the ISO build.
`scripts/build-iso-tacklebox.sh` re-exports it into the live-customize
container, where `installer-recipe-backend.sh` writes the btrfs root into the
recipe that fisherman installs from. A value lost at any step leaves the old
recipe and makes the run green without testing btrfs.

The #4906 gate is per cell. Run both workflows for a cell and read the
evidence before flipping that cell's default. A composefs cell whose kernel
predates the fs-verity fix (254e15591ee4, first in v7.4-rc2) stays on ext4.
EL10 stays on xfs.

## Installed update and rollback pilot

[`scripts/installed-lifecycle-pilot.py`](../../scripts/installed-lifecycle-pilot.py)
is the Skipjack/Yellowfin/Albacore GNOME amd64 pilot from tunaOS#3798 (extended and scheduled in #4902). It takes
an already-qualified installed-A qcow2, verifies immutable A and B platform
digests before it makes a disposable overlay, then proves this exact sequence:

1. cold boot A with no installation media and verify the booted registry
   deployment plus the installed GNOME runtime contract;
2. `bootc switch --retain` to B, reboot, and verify B plus the contract;
3. `bootc rollback` to A, reboot, and verify A plus the contract.

The input disk is never opened as a host block device. The harness refuses
tags, equal A/B digests, another target or architecture, an unverified disk
digest, and execution without `--confirm-disposable-vm`. It records bounded
command output and every passed, failed, or skipped stage in
[`schemas/installed-lifecycle-evidence-v1.schema.json`](../../schemas/installed-lifecycle-evidence-v1.schema.json).
Statically rejected inputs are refused before a backend is constructed, so
their cleanup stage is skipped because nothing was created. Once a backend
exists, cleanup always runs, including after an interrupt; a cleanup failure
is recorded without replacing the first lifecycle failure.

During execution, `installed-lifecycle-evidence.partial.json` is only an
in-progress recovery checkpoint. It can contain pending stages and an
`incomplete` result, so it does not conform to the final evidence schema.
Successful or normally failed runs replace it with the schema-valid
`installed-lifecycle-evidence.json`; the partial file remains only after an
interrupt or abrupt failure.

A passing verdict is enforced twice. The harness accepts a boot stage only
when it returns the booted registry deployment for the expected digest and a
passed runtime desktop contract, and it passes only when all eight stages,
including cleanup, passed. The schema independently rejects a `passed`
verdict with any failed or skipped stage, with a missing stage, with a boot
stage that lacks booted-deployment proof, or with mutable or malformed
identities. Failed reports keep rejected inputs verbatim, so they stay
schema-valid and visible.

```bash
scripts/installed-lifecycle-pilot.py \
  --disk installed-a.qcow2 \
  --disk-sha256 "$DISK_SHA256" \
  --image-a "ghcr.io/tuna-os/skipjack@sha256:$A_DIGEST" \
  --image-b "ghcr.io/tuna-os/skipjack@sha256:$B_DIGEST" \
  --variant skipjack --flavor gnome --platform linux/amd64 \
  --ssh-key "$SSH_KEY" \
  --source-run-id "$RUN_ID/$RUN_ATTEMPT" \
  --source-head-sha "$SOURCE_HEAD_SHA" \
  --harness-sha "$HARNESS_SHA" \
  --output-dir lifecycle-evidence \
  --confirm-disposable-vm
```

Offline tests exercise the state machine only:

```bash
pytest -q tests/test_installed_lifecycle_pilot.py
```

They are not runtime acceptance. Acceptance requires a retained, schema-valid
report from an approved exact-head one-cell run whose cold, warm, and recovery
outcomes all passed. A container inspection, no-op update, failed/skipped
stage, or run that booted a different deployment remains non-passing. Rebase
is explicitly outside this pilot.

See [`.github/green-criteria.yml`](../../.github/green-criteria.yml) for how
the existing scheduled checks feed into what "green" means for a given
(variant, flavor) cell. This opt-in pilot does not replace or widen those
production gates.
