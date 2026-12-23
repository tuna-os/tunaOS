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
`seed-sprout` and `seed-migrate`: no installer page and no later stage runs.
If `seed-sprout` fails, `seed-migrate` fails too and no disk is touched.

`scripts/installer-e2e/migrate_probe.sh` runs as root in the live session. It
takes only the disk with the QEMU serial `TARGET`, and only when that disk is
empty and is not the medium. It makes one LUKS volume with a throwaway key and
calls `Run` through the socket, for at most 30 minutes. The record passes only
when all of these are true:

- The last reply has `step` `done` and `progress` 100.
- The live root has one btrfs device, the LUKS volume. The zram device and the
  seed are gone.
- A file written before the migration has the same sha256.
- The `boot_id` is the same: the system did not restart.
- A new file below `/var` can be written and synced.

The record also holds the replies, the devices before and after, and the
elapsed seconds. A failed record adds the journal of the service and the btrfs
lines of the kernel log.

The probe does not prove that the target disk boots. It makes no ESP, no
bootloader and no TPM enrolment, and it throws the key away. The migration in a
VM is `unproven` until this page names a run id.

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
- `hooks/medium-migrate-btrfs TARGET_DEV` runs `btrfs device add` on the
  unlocked target, then removes zram and the seed through `/var`. It refuses a
  session with no sprout. It also refuses a whole disk, a mounted device, and
  a device on the disk of the medium.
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

No VM run tested any part of this page. These items remain:

- A seed in the default medium. Only a `btrfs_seed` dispatch sets the flag, so
  `Check` reports `supported: false` on every other medium. No seed medium has
  booted yet: the sprout, `Check` and the seed itself are unproven in a VM.
- A run of the `btrfs_migrate` probe. The migration in a VM is unproven.
- A caller. `fishermand` and the frontends do not call `Run` yet. Only the
  probe does.
- fs-verity and the strict loader entry for composefs.
- The firmware boot entry. `post.d/10-medium-finish` runs offline tools on the
  root, and a migrated root is mounted.
- ostree on a seed.
- The QEMU, swtpm and Secure Boot run that the issue names as done.

## Out of scope

Seed creation (`btrfstune -S 1`) belongs in CI at build time. It never runs on
the installed machine.
