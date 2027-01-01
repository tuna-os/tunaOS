# ADR 0022: Publish the install without a restart one image at a time

- Status: accepted. The owner decided on 2027-01-01: one image at a time, GNOME first.
- Date: 2027-01-01
- Issue: [#6498](https://github.com/tuna-os/tunaOS/issues/6498)
- Related: [ADR 0018](0018-image-installer-suite-and-fisherman-retirement.md),
  [btrfs-seed-migrate-hook.md](../../installer-medium/docs/btrfs-seed-migrate-hook.md)

## Context

On btrfs, the installer can move the running live system to the disk, so the
user does not restart (ADR 0018). That needs a medium whose root is a btrfs seed.
CI builds a seed only for tests and never publishes it.

Once the move starts, it cannot be cancelled. A failure needs a restart of the
medium. The other install copies the medium and restarts.

## Decision

1. **One image at a time.** An image publishes a seed medium only after it passes
   every check below. Each image has its own switch. Nothing turns on all btrfs
   images together.
2. **The order:**
   1. `bonito:gnome`.
   2. The other `bonito` desktops, each after its own run shows that nothing of
      the live session stays ([#6496](https://github.com/tuna-os/tunaOS/issues/6496)).
   3. `hummingbird`, which also uses GRUB and btrfs.
   4. Images on systemd-boot and composefs, after one passes
      ([#6497](https://github.com/tuna-os/tunaOS/issues/6497)). They use ext4
      today, so their media also change file system.
3. **EL10 stays on xfs** and keeps the restart.
4. **Low memory keeps the restart.** Below a memory floor the medium refuses the
   move, and `fishermand` copies the medium. The floor is for machines of 8 GiB,
   the only size that the VM runs have. Lower it only after a run with less
   memory passes.
5. **A publish still needs the owner's OK,** for each image. This decision turns
   no image on.

## Checks for each image

Each one needs a run id, from a medium of that image:

- The live account is not on the disk after the install.
- An install through `fishermand` passes, with a new account.
- Switch, upgrade and rollback pass after it.
- It passes with Secure Boot, through `fishermand`.
- The progress bar moves while the system is copied.
- The medium starts as a USB stick, as a CD and from Ventoy.
- An install that is driven from the screens of the installer passes.
- On a machine below the memory floor, the install copies the medium and the
  installed system starts.
- On a machine with 4 GiB, the live desktop starts.

[WHAT-WE-CAN-PROVE.md](../WHAT-WE-CAN-PROVE.md) has the runs.

## Alternatives

- **All btrfs images at once.** Faster, but a fault in the move reaches every
  desktop at the same time. Rejected.
- **Keep the seed for tests only.** No risk, but no user gets the install.
  Rejected.

## Consequences

- The switch of each image, and the checks that are not run yet, are still work
  to do.
- For a time, some images install without a restart and some do not. The
  installer must say which one it does before it starts.
