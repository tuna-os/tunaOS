# No-reboot install on btrfs: hook contract for #4908

CI can mark the medium root read-only once (`btrfstune -S 1`). A seed never
changes, so the live system can install from it while it runs. The seed is an
opt-in for tests: the default medium has none.

## Build and probe a seed medium

`seed-medium.sh CELL OUT.ISO [--dry-run]` sets the flag on the root partition
and reads it back. `build-medium.sh` runs it only with `MEDIUM_BTRFS_SEED=1`,
after the Flatpak bake and before `chunk-publish.py`. A seed cannot be mounted
read-write, so no later step can write to the root. It refuses a cell whose
filesystem is not btrfs.

Dispatch it for one btrfs cell. A seed medium is never published:

```bash
gh workflow run image-installer.yml --ref main -f cell=bonito:gnome \
  -f boot=usb -f btrfs_seed=true -f publish=false
```

The input also gives `run_e2e.py` the `--btrfs-seed` option. After the live
boot, the harness adds a `seed-sprout` record to `<boot>-stages.json`. The
record holds the two `/run/medium-seed-*` files, the mounts, the btrfs devices,
the unit states and the result of `medium-migrate-btrfs --check`. It passes
only when both files have content and the check exits 0. A failed record fails
the lane, but the later stages still run. This probe never calls `Run`.

## Migrate in a VM

The `btrfs_migrate` input also builds a seed medium, then calls `Run`. It is
off by default, and a run with it never publishes:

```bash
gh workflow run image-installer.yml --ref main -f cell=bonito:gnome \
  -f boot=usb -f btrfs_migrate=true -f publish=false
```

`run_e2e.py` gets `--btrfs-migrate`. The lane ends after `live-boot`,
`seed-sprout`, `seed-migrate` and `seed-reboot`: no installer page and no later
stage runs. If `seed-sprout` fails, `seed-migrate` fails too and no disk is
touched. If `seed-migrate` fails, there is no restart.

`scripts/installer-e2e/migrate_probe.sh` runs as root in the live session. It
takes only the disk with the QEMU serial `TARGET`, and only when that disk is
empty and is not the medium. The medium must be a GRUB medium. The probe makes
an ESP, a `/boot` and one LUKS volume. The passphrase is the test passphrase of
the harness, which comes over stdin. Then it calls `Run` through the socket, for
at most 30 minutes, and runs `medium-migrate-finish`. The `seed-migrate` record
passes only when all of these are true:

- The last reply has `step` `done` and `progress` 100.
- The live root has one btrfs device, the LUKS volume. The zram device and the
  seed are gone.
- A file written before the migration has the same sha256.
- The `boot_id` is the same: the system did not restart.
- A new file below `/var` can be written and synced.
- `medium-migrate-finish` exited 0.

The record also holds the replies, the devices before and after, and the
elapsed seconds. A failed record adds the journal of the service and the btrfs
lines of the kernel log.

Then the harness powers off, takes the medium out and starts the same VM from
the target disk. It types the passphrase, because nothing is enrolled in the
TPM. The `seed-reboot` record passes only when all of these are true:

- `tunaos.live` is not on the kernel command line.
- `/sysroot` is btrfs on one device, the LUKS volume of the migration. No zram
  device and no missing device is in it. `btrfs device stats` names the devices.
- The file written live has the same sha256.
- The `boot_id` is not the one of the live session.

The probe ends with a fixed word. If SSH fails or that word is missing, the
harness runs the probe again, at most 5 times in 8 minutes, and never judges a
partial answer. A complete answer is judged at once. A failed record says how
many attempts it took and has a short `reboot-summary`, which the job log and
an annotation show. It names each copy of the marker file below
`/sysroot/ostree/deploy`, the live mounts and the mounts now. The record also
holds the output of `btrfs filesystem show`, which is not judged.

A disk that does not start leaves the last serial lines and the output of the
emergency shell in the evidence.

Run [51343050057](https://github.com/tuna-os/tunaOS/actions/runs/51343050057)
on `bonito:gnome` was a green job of the lane before it had the finish step and
the restart. Nobody has opened and reviewed its artifact,
`image-installer-bonito-gnome`.

Run [51443552152](https://github.com/tuna-os/tunaOS/actions/runs/51443552152)
on `bonito:gnome` is the first with the restart. `live-boot`, `seed-sprout` and
`seed-migrate` passed. `seed-reboot` failed on the devices, the LUKS chain and
the sha256 of the marker file. That version of the probe kept neither the SSH
status nor the error output, and nobody has opened the evidence of this run.

Run [51502784899](https://github.com/tuna-os/tunaOS/actions/runs/51502784899)
on `bonito:gnome` gave the same result with a probe that says why. Its artifact,
`image-installer-bonito-gnome`, was opened: the stage records, both serial logs
and two pictures (the live session after the migration, and the desktop after the
restart). Measured:

- `live-boot`, `seed-sprout` and `seed-migrate` passed. The migration took 83 s.
  The live root then had one device, the LUKS volume, and the marker file had the
  same sha256.
- The disk started without the medium. `/sysroot` and `/var` were mounted from
  the LUKS volume of the migration, and the desktop came up.
- `seed-reboot` failed for two separate reasons.

The first reason was the probe. `btrfs filesystem show --raw /sysroot` exited 1
with `not a btrfs filesystem: /usr`. The command opens each btrfs mount and stops
at the first one that it cannot open as btrfs. The probe now uses
`btrfs device stats /sysroot`, which opens only that path. Hypothesis, not
measured: the medium-only sysext covered `/usr`. The artifact does not list the
mount on `/usr`.

The second reason was a real loss of live files:

| Session | Source of `/var` |
|---|---|
| Live | `/dev/zram1[/ostree/deploy/default/deploy/<checksum>.0/var]` |
| After the restart | `/dev/mapper/luks-...[/ostree/deploy/default/var]` |

`medium-live-relabel-scope.service` bound `/sysroot/var` on itself in the initrd.
`/var` was then a mount already, so ostree's `var.mount` did not bind the `var`
directory of the stateroot. The live session wrote to the directory of the
deployment. `btrfs device remove` copied it, but the installed system does not
mount it. The unit now skips that bind when `/run/medium-seed-zram` exists.
Every other medium keeps it. No run has tested this fix.

With the fix, the live session sees `/var/lib/extensions` of the stateroot, so
the sysext can cover `/usr` before the migration too. For that reason the
migration probe and `medium-migrate-finish` also use `btrfs device stats`.

Status:

- The migration in a VM: `unproven`. It passed its checks in run 51502784899, but
  the live files were in the wrong directory.
- The restart from the migrated disk: `unproven`. Both of its runs failed.

## Boot files on the target

`Run` moves the root only. `/usr/libexec/medium-migrate-finish TARGET_DISK`
makes the disk bootable. Run it as root in the live session, after `Run` replied
`done` and before the restart. `--dry-run` does the same checks, prints the
commands and writes to no disk. It does these steps:

1. Copy the ESP and `/boot` of the medium over those of `TARGET_DISK`. It finds
   them by GPT type. All data in these two target partitions is lost.
2. Mount the live btrfs at its top level, `/boot` and the ESP in a private mount
   namespace. `/sysroot` is not remounted.
3. Run `post_finish.py`. It replaces the UUID of the seed with the new UUID of
   the live file system, adds `rd.luks.uuid` and removes the live entry.
4. Remove `EFI/tunaos-live` from the target ESP.
5. Fail if no boot entry names the new root and the LUKS volume.
6. Add a firmware boot entry. If that fails, print a warning: the firmware must
   then start `EFI/BOOT`.

It refuses these cases before it writes to a disk, also with `--dry-run`. To
check the medium, it mounts the ESP and `/boot` of the medium read-only for a
moment, or reads them where the live system has them mounted:

- The session is not live, or its root was no seed.
- The live root is not on one LUKS volume of `TARGET_DISK`.
- `TARGET_DISK` is the medium, or is not a whole disk.
- The medium or the target has no ESP or no separate `/boot`. A systemd-boot
  medium has no `/boot`.
- `/boot` of the medium has no GRUB directory, or no entry other than the live
  one that names the root of the seed.
- The ESP of the medium has no `EFI/BOOT` loader for this architecture.
- A target partition is smaller than that of the medium, is mounted, or holds
  an open volume.
- A tool that it needs, or `post_finish.py`, is absent.

Limits:

- The copy keeps the UUIDs of `/boot` and the ESP, because the `grub.cfg` of the
  ESP can find `/boot` by UUID. Remove the medium before the restart. With both
  disks attached, two file systems have the same UUID.
- The live root has no tmpfs overlay, so the changes of the live session stay on
  the installed disk. These include the account `liveuser` with no password, its
  sudo rule with no password, its automatic login and the medium-only sysext. No
  step removes them yet. Do not offer this path to users before one does.

`post.d/10-medium-finish` is not part of this path. It changes the UUID of a
root that is not mounted.

## Initrd slot

`hooks/initrd-90medium-install/` ships an empty hook directory. The #4908
change adds one executable hook per supported layout. The initrd calls each
hook with the device node of the booted medium as `$1`. A hook exits 0 when
it has staged its payload, or when this boot needs no payload.

Rules for hooks:

- Never write the medium. The seed stays read-only.
- Read source blocks from PARTUUID paths. Both boots expose them: USB
  through the kernel scan, CD through the `90medium-sr0` loop attach.
- Mount the sprout device, never the seed, read-write.

## Post-install slot

`medium-install-post@.service` starts after the copy or migrate step and
waits for no other install step. Each hook in
`/usr/libexec/medium-install-post.d` receives the target disk. Hooks do these steps in order:

1. Set new filesystem UUIDs.
2. Rewrite the boot config (BLS entries, ESP configs, deployment fstab).
3. Remove the live entry and the GRUB default.
4. Remove the sysext from `/var/lib/extensions`.
5. Grow the root.
6. Add the firmware boot entry.

## Implemented so far (#4908)

- `hooks/initrd-90medium-install/medium-seed-zram` and its unit add a zram
  device to the mounted seed after `sysroot.mount` and before
  `bootc-root-setup.service` and `ostree-prepare-root.service`. It does
  nothing off the live medium or on a non-seed root. It writes the seed device
  to `/run/medium-seed-dev` and the zram number to `/run/medium-seed-zram`.
- `medium-live-root.service` does not run when `/run/medium-seed-zram` exists.
  Its tmpfs overlay would keep the live writes in memory, and the migrate step
  would not copy them.
- `medium-live-relabel-scope.service` does not bind `/sysroot/var` on itself when
  `/run/medium-seed-zram` exists. The live `/var` must be the one that the
  installed system mounts.
- `hooks/medium-migrate-btrfs TARGET_DEV` runs `btrfs device add` on the
  unlocked target, then removes zram and the seed through `/var`. It refuses a
  session with no sprout. It also refuses a whole disk, a mounted device, and
  a device on the disk of the medium.
- `hooks/medium-migrate-finish TARGET_DISK` puts the boot files on the disk of
  the migrated root. See "Boot files on the target".
- `medium-migrate.socket` and `medium-migrate.service` serve the Varlink
  interface `io.tunaos.Install.Migrate` in the live session.

## Varlink interface

The socket is `/run/tunaos/io.tunaos.Install.Migrate`. A link to it is in
`/run/varlink/registry`. The service returns its full interface description.

| Method | Reply | Authorization |
|---|---|---|
| `Check()` | `supported`, `reason` | None |
| `Run(target)` | `step`, `progress` | polkit action `io.tunaos.Install.Migrate.Run` |

- Call `Run` with `more` to get a reply for each change. `step` is
  `add_target`, `remove_sprout`, `copy` or `done`. `progress` is a percentage.
- The migration continues when the caller disconnects.
- `Run` starts one migration in a boot. A later call gets `AlreadyStarted` with
  the current step. After `Failed`, restart the medium. The seed is unchanged.
- `InvalidTarget` and `NotSupported` change nothing. The caller can try again.

## Not yet done

These items remain:

- A run in which the `seed-reboot` record passes, with the live `/var` of the
  stateroot.
- A seed in the default medium. Only a `btrfs_seed` or `btrfs_migrate` dispatch
  sets the flag, so `Check` reports `supported: false` on every other medium.
- A caller. `fishermand` and the frontends do not call `Run` or
  `medium-migrate-finish` yet. Only the probe does.
- Removal of the live account and its settings from the migrated root.
- TPM enrolment, and an unlock with no prompt.
- Secure Boot.
- fs-verity and the strict loader entry for composefs, and systemd-boot cells.
- `bootc upgrade` and rollback on the migrated system.
- New UUIDs for `/boot` and the ESP.

## Out of scope

Seed creation (`btrfstune -S 1`) belongs in CI at build time. It never runs on
the installed machine.
