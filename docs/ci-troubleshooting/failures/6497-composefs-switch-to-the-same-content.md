---
symptom: "Target image has the same fs-verity digest as the existing Some(Booted) deployment"
area: "installer"
---

# `bootc switch` to a copy of the booted image fails on composefs (#6497)

## Symptom

Run 53068571703 (`marlin:gnome`, USB, `btrfs_migrate`): `seed-upgrade-rollback` fails
at `bootc switch --transport oci`:

    Target image has the same fs-verity digest as the existing Some(Booted) deployment

The move to the disk, the restart, the switch to the candidate and the rollback pass
before it.

## Cause

The check follows a local copy of the booted image, so that `bootc upgrade` has a
reference to follow. The ostree backend deploys that copy. The composefs backend
names a deployment by its fs-verity digest and refuses a second one with the same
content.

## Fix

On composefs, the harness adds one file to the copy before the switch
(`UPGRADE_MARK_BASELINE` in `scripts/installer-e2e/run_e2e.py`).
