# No-reboot install on btrfs: hook contract for #4908

CI will mark the medium root read-only once (`btrfstune -S 1`). A seed never
changes, so the live system can install from it while it runs.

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

- The seed flag. No build step runs `btrfstune -S 1` yet, so `Check` reports
  `supported: false` on each current medium.
- A caller. `fishermand` and the frontends do not call `Run` yet.
- fs-verity and the strict loader entry for composefs.
- The firmware boot entry. `post.d/10-medium-finish` runs offline tools on the
  root, and a migrated root is mounted.
- ostree on a seed.
- The QEMU, swtpm and Secure Boot run that the issue names as done.

## Out of scope

Seed creation (`btrfstune -S 1`) belongs in CI at build time. It never runs on
the installed machine.
