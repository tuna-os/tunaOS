# No-reboot install on btrfs: hook contract for #4908

CI can mark the medium root read-only once (`btrfstune -S 1`). A seed never
changes, so the live system can install from it while it runs. The seed is an
opt-in for tests: the default medium has none. [ADR
0022](../../docs/adr/0022-publish-the-no-restart-install.md) says when an image
may publish one.

`medium-migrate-btrfs --check` refuses a machine with less than 7 GiB of
`MemTotal` (an 8 GiB machine reports a little under 8). `fishermand` then copies
the medium and asks for a restart. No run has tested that copy from a seed.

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
`seed-sprout`, `seed-migrate`, `seed-reboot`, `seed-switch-rollback` and
`seed-upgrade-rollback`: no
installer page and no later stage runs. If `seed-sprout` fails, `seed-migrate`
fails too and no disk is touched. If `seed-migrate` fails, there is no restart.
If `seed-reboot` fails, there is no switch. If `seed-switch-rollback` fails,
`seed-upgrade-rollback` does not run.

`scripts/installer-e2e/migrate_probe.sh` runs as root in the live session. It
takes only the disk with the QEMU serial `TARGET`, and only when that disk is
empty and is not the medium. The probe makes an ESP, a `/boot` if the medium has
one (GRUB), and one LUKS volume. The passphrase is the test passphrase of
the harness, which comes over stdin. On a TPM lane (`--tpm`, the default) it also
enrols the volume with `systemd-cryptenroll`, bound to PCR 7. The passphrase
stays as the fallback. The migration does not start if the enrolment fails or if
the LUKS header then has no `systemd-tpm2` token. `luks-tokens` in the record has
the types of the tokens. Then the probe calls `Run` through the socket, for
at most 30 minutes, and runs `medium-migrate-finish`. The `seed-migrate` record
passes only when all of these are true:

- The last reply has `step` `done` and `progress` 100.
- The `copy` replies have at least three different values between 0 and 100. With
  `fishermand_install`, the same holds for `overallPct` inside `install_os`.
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
the target disk. With `--no-tpm` it types the passphrase. The `seed-reboot`
record passes only when all of these are true:

- `tunaos.live` is not on the kernel command line.
- `/sysroot` is btrfs on one device, the LUKS volume of the migration. No zram
  device and no missing device is in it. `btrfs device stats` names the devices.
- The file written live has the same sha256.
- The `boot_id` is not the one of the live session.
- `live-left` is empty: no file of `/etc` names `liveuser`, and its sudo rule, its
  home and the record of `medium-live-undo` are gone.
- On a TPM lane, the disk opened with no passphrase prompt: `tpm-unlock` is
  `pass`. After 120 s the harness looks for a prompt. If there is one, it types
  the passphrase to collect the evidence, and the record fails with
  `tpm-diagnostics`. `not seen` means that the system did not start and that no
  prompt was seen.

The probe ends with a fixed word. If SSH fails or that word is missing, the
harness runs the probe again, at most 5 times in 8 minutes, and never judges a
partial answer. A complete answer is judged at once. A failed record says how
many attempts it took and has a short `reboot-summary`, which the job log and
an annotation show. It names each copy of the marker file below
`/sysroot/ostree/deploy`, the live mounts and the mounts now. The record also
holds the output of `btrfs filesystem show`, which is not judged.

With `-f fishermand_install=true` (`--fishermand-install`) the lane also builds
a seed medium, and `fishermand` does the install in place of the probe. It makes
the partitions, enrols the TPM, calls `Run` and `medium-migrate-finish`, and
makes an account. In `seed-migrate`, the checks of the install events, the
target configuration and the handoff replace those of the last reply and of the
`medium-migrate-finish` exit code. `seed-reboot` also checks the account, its
password, the `wheel` group, the host name, the language, the time zone and the
owner of a file saved in the live session.

A disk that does not start leaves the last serial lines and the output of the
emergency shell in the evidence.

After a passed `seed-reboot`, the `seed-switch-rollback` record runs `bootc
switch` to the `--candidate` digest, restarts, runs `bootc rollback` and restarts
again. It shares this code with stage 7. It passes only when all of these are
true:

- The first restart boots the candidate, and the second one boots the baseline.
- After each restart, the file written live has the same sha256.
- On a TPM lane, neither restart shows a passphrase prompt.

Without `--candidate` the record is `todo`, and the lane exits 3, as in stage 7.
The record is about `bootc switch`. `seed-upgrade-rollback` covers `bootc upgrade`.

After a passed `seed-switch-rollback`, the `seed-upgrade-rollback` record checks
`bootc upgrade`. Nothing is published or retagged on GHCR. The baseline comes
from the booted deployment, not from GHCR: the migrated system boots the
medium's own unpublished build, which the registry does not hold. The guest
runs `bootc image copy-to-storage --target localhost/e2e-upgrade-baseline`,
copies that image with `skopeo` into an OCI layout under `/var/tmp`, removes the
storage image (on the composefs backend after it adds one file, because bootc
refuses an image with the content of the booted one), runs `bootc switch --transport oci` to the layout and restarts.
It then fills the same layout with the `--candidate` image from GHCR (the
image `seed-switch-rollback` already pulled), runs `bootc upgrade`, restarts,
runs `bootc rollback` and restarts. It passes only when the three restarts boot
the baseline, the candidate and the baseline again, the file written live keeps
its sha256 after each, and a TPM lane shows no passphrase prompt. It also fails
when the two layout digests are the same. The record keeps the last 3000
characters of the output of each step (the last 1000 for the `podman rmi`). Without `--candidate` it is `todo`. Run 51989397516 failed at the
first fill, when it pulled the baseline from GHCR (failure-catalog row 303).

Run [52042711819](https://github.com/tuna-os/tunaOS/actions/runs/52042711819)
(`bonito:gnome`, USB, `btrfs_migrate=true`, `secure_boot=true`, `publish=false`;
`results.json` has `"secure_boot": true`, `"boot": {"usb": 0}`,
`"offline": true`, `"disk_cache": "none"`) passed all six records under a
`secure_boot=true` dispatch. Artifact `image-installer-bonito-gnome` opened;
`usb-stages.json` has `code: 0`, `secure_boot.live.enabled: true` (`value: 1`),
no `warnings` or `known-failures`, and `live-boot`, `seed-sprout`,
`seed-migrate`, `seed-reboot`, `seed-switch-rollback` and
`seed-upgrade-rollback` all `pass`. `secure_boot.installed` is absent from
`usb-stages.json` because `scripts/installer-e2e/run_e2e.py` at that time called
`secure_boot_fault(..., "installed")` only in the regular installer flow, not in
the `btrfs_migrate` path, so the migrated disk's `SecureBoot` EFI variable was
not read by the lane:

- `seed-migrate` moved `/dev/sda3` + `/dev/zram1` to `/dev/vda` with LUKS token
  `systemd-tpm2`, keeping `boot-id` `13577ae9-3853-4251-88e4-4ff0bc61389c` and
  marker sha256 `8e4dbc7756b6...` (`8e4dbc7756b6458a98b580b74aacd78aa396646c8b3d8f36e7c11e347ccf0f8e`),
  and `medium-migrate-finish` exited `0` (94.4 s).
- `seed-reboot` started from the target disk (`boot-id`
  `c2021ddc-b6f7-44ee-8d5d-f52fe1bc012d`, `root-fstype` `btrfs`), with marker
  sha256 `8e4dbc7756b6...` and `tpm-unlock` `pass` (35.1 s).
- `seed-switch-rollback` switched from baseline
  `sha256:138b81839417...` (`138b818394171c0ebec79ef72a31ba924e49af10e3a0293c5cde8286019ab3db`)
  to candidate `ghcr.io/tuna-os/bonito@sha256:a2a58b4ad0bd...` (manifest
  digest `sha256:9f4abebc9d83...`) and rolled back to `sha256:138b81839417...`,
  with `marker-shas` `8e4dbc7756b6...` twice and `tpm-unlock` `pass`.
- `seed-upgrade-rollback` exported the booted deployment to
  `/var/tmp/e2e-upgrade-ref:ref` (`reference-baseline`
  `sha256:5f9934f86913...` / `5f9934f869138d3ad97a89279b99800465cecdce337d68fedacc83499f437936`,
  `podman rmi` `Untagged: localhost/e2e-upgrade-baseline:latest`), refilled the
  layout with `reference-candidate` `sha256:9f4abebc9d83...`, ran `bootc upgrade`
  and `bootc rollback`, and `booted` `5f9934f86913...`, `9f4abebc9d83...`,
  `5f9934f86913...` with `marker-shas` `8e4dbc7756b6...` three times and
  `tpm-unlock` `pass`.
- `e2e.log` has no passphrase prompt (two lines: image creation and QEMU exit).
  `serial-usb.log` boots `Boot0007` `\EFI\fedora\shimx64.efi` to GRUB
  (`Bonito Live (try or install)`). `serial-usb-installed.log` runs
  `Boot Option Restoration` from `Boot0008` `\EFI\BOOT\BOOTX64.EFI`, resets, and
  then boots `Boot0001` `\EFI\fedora\shimx64.efi` across `seed-reboot` and all
  five subsequent restarts, logging kernel lockdown (`Lockdown: systemd-logind:
  hibernation is restricted`) during `seed-switch-rollback`; it does not read
  the `SecureBoot` EFI variable on the migrated disk, and as in earlier runs,
  the installed serial log has no initrd console, so the absence of a passphrase
  prompt comes from the `tpm-unlock` records and `e2e.log`.
- All nine PNG files under `e2e/screenshots` were opened: `usb-0-boot-01` is
  black (captured before display output); `usb-1-live-boot` shows the live
  GNOME desktop and `usb-seed-migrate` shows the live desktop with the
  `Welcome` language page; `usb-seed-reboot` and `usb-seed-switch` show the
  fishing-pole boot splash on a black screen (guest still starting, so no
  prompt, desktop, or digest is visible); `usb-seed-switch-rollback`,
  `usb-seed-upgrade-follow`, `usb-seed-upgrade` (GNOME overview), and
  `usb-seed-upgrade-rollback` show the GNOME desktop after their restarts with
  no passphrase prompt. None of the pictures shows Secure Boot state or image
  digests; those come from `results.json`, `usb-stages.json`, and the serial
  logs.

Run [53020153089](https://github.com/tuna-os/tunaOS/actions/runs/53020153089)
(`bonito:gnome`, USB, `btrfs_migrate=true`, `secure_boot=true`; `results.json`
has `"secure_boot": true`, `"boot": {"usb": 0}`, `"offline": true`,
`"disk_cache": "none"`) read the variable on the migrated disk. Artifact
`image-installer-bonito-gnome` opened; `usb-stages.json` has `code: 0`, empty
`warnings` and `known-failures`, and `secure_boot.live` and
`secure_boot.installed` both `enabled: true`, `value: 1`:

- `live-boot` `pass`.
- `seed-sprout` `pass`: seed `/dev/sda3` with sprout `/dev/zram1`, `check-exit` `0`.
- `seed-migrate` `pass`: moved to `/dev/vda` with LUKS token `systemd-tpm2`, the
  same `boot-id` and marker sha256 (`1ef302876f63...`) before and after,
  `run-exit` and `finish-exit` `0` (77.3 s).
- `seed-reboot` `pass`: new `boot-id`, `root-fstype` `btrfs`, the same marker
  sha256, `tpm-unlock` `pass` (35.2 s).
- `seed-switch-rollback` `pass`: baseline `sha256:6f5e2395c684...`, candidate
  `ghcr.io/tuna-os/bonito@sha256:a88b018efcbf...` (manifest digest
  `sha256:300a301663be...`), then the baseline again, with the same marker
  sha256 and `tpm-unlock` `pass`.
- `seed-upgrade-rollback` `pass`: `booted` `sha256:e20e86ea13f3...`,
  `sha256:300a301663be...`, `sha256:e20e86ea13f3...` (baseline, candidate,
  baseline), with the same marker sha256 and `tpm-unlock` `pass`.
- `serial-usb.log` boots `\EFI\fedora\shimx64.efi` to GRUB.
  `serial-usb-installed.log` first boots `\EFI\BOOT\BOOTX64.EFI` (`Boot Option
  Restoration`), then `\EFI\fedora\shimx64.efi` six times. It has no kernel
  lockdown line and no initrd console. `e2e.log` has no passphrase prompt.
- All nine PNG files were opened: `usb-0-boot-01` is black; `usb-1-live-boot`
  and `usb-seed-migrate` show the live desktop with the `Welcome` language page;
  `usb-seed-reboot` shows the `Welcome!` page of the initial setup;
  `usb-seed-switch` and `usb-seed-upgrade-follow` (identical files) show the
  GNOME desktop with no window; `usb-seed-switch-rollback`, `usb-seed-upgrade`
  and `usb-seed-upgrade-rollback` show the `Welcome` page again. None shows a
  passphrase prompt, Secure Boot state or an image digest.

Run [51994636608](https://github.com/tuna-os/tunaOS/actions/runs/51994636608)
(`bonito:gnome`, USB, `btrfs_migrate=true`, no Secure Boot; `results.json` has
`"secure_boot": false`) passed the record. Artifact `image-installer-bonito-gnome`
opened; `usb-stages.json` has `live-boot`, `seed-sprout`, `seed-migrate`,
`seed-reboot`, `seed-switch-rollback` and `seed-upgrade-rollback`, all `pass`:

- `reference-baseline` was `sha256:ea70bc25c799...` (the exported booted
  deployment) and `reference-candidate` was `sha256:9f4abebc9d83...`.
- `booted` lists `ea70bc25c799...`, then `9f4abebc9d83...`, then `ea70bc25c799...`
  again: baseline, candidate after `bootc upgrade`, baseline after `bootc rollback`.
- `marker-shas` is `460d92342497...` three times, and `tpm-unlock` is `pass`.
  `e2e.log` has no passphrase prompt.
- The guest's `bootc image copy-to-storage` and `skopeo copy` output is kept in
  `baseline-export-output` and `baseline-copy-output` (`Copying blob sha256:...`
  lines), and `podman rmi` printed `Untagged: localhost/e2e-upgrade-baseline:latest`.
  `bootc upgrade` printed `Queued for next boot: ostree-unverified-image:oci:/var/tmp/e2e-upgrade-ref:ref`,
  `Digest: sha256:9f4abebc9d8353fc4875ae26744c730f5c7cb94ec0159328a6ede24c0ca1db09`.
- All nine PNG files of the artifact (`e2e/screenshots`) were opened. They show
  what the logs say and no more: the medium's GRUB menu (`usb-0-boot-01`, no
  sign of Secure Boot either way), the Welcome page of the live session
  (`usb-1-live-boot`, `usb-seed-migrate`), and the GNOME desktop at the
  restarts of the earlier records (`usb-seed-reboot`, `usb-seed-switch`,
  `usb-seed-switch-rollback`). For the upgrade record they show the desktop
  after the follow restart (`usb-seed-upgrade-follow`) and after the rollback
  restart (`usb-seed-upgrade-rollback`), with no passphrase prompt. The
  picture after the upgrade restart (`usb-seed-upgrade`) is the boot splash on
  a black screen: the guest was still starting, so it shows no prompt, and it
  shows no digest. The digests, the sha256 values and the TPM unlock of that
  restart come from `usb-stages.json`, not from a picture.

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
Every other medium keeps it. Run 51563357760 tested this fix.

With the fix, the live session sees `/var/lib/extensions` of the stateroot, so
the sysext can cover `/usr` before the migration too. For that reason the
migration probe and `medium-migrate-finish` also use `btrfs device stats`.

Run [51563357760](https://github.com/tuna-os/tunaOS/actions/runs/51563357760)
on `bonito:gnome` (main at 38c986d3a, USB) is the first in which all four records
passed. Its artifact, `image-installer-bonito-gnome`, was opened: the stage
records, the serial logs and all six pictures. Measured:

- The live `/var` was `/dev/zram1[/ostree/deploy/default/var]`, the directory of
  the stateroot. After the restart it was the same directory on the LUKS volume.
- The marker file had the sha256 `c4696a350398...` before the migration, after it
  and after the restart.
- The migration probe took 125 s. The `boot_id` did not change in that time. The
  live root then had one device, the LUKS volume.
- The disk started without the medium, with a new `boot_id` and with one device
  in the root. A picture shows the passphrase prompt that the harness answered.
- `btrfs filesystem show` failed on `/usr` in the live session and after the
  restart. `btrfs device stats` worked in both.

Limits of this run: Secure Boot was off, and nothing was enrolled in the TPM. The
last picture shows the boot splash and the system state was `starting`, so the
run does not show the desktop after the restart.

Run [51607852357](https://github.com/tuna-os/tunaOS/actions/runs/51607852357)
on `bonito:gnome` (USB, 2026-12-24) is a `btrfs_migrate` run on a TPM lane in
which all five records passed. Its artifact, `image-installer-bonito-gnome`, was
opened: the stage records, `e2e.log`, both serial logs and all six pictures. The
artifact does not record the main commit of the run. Measured:

- Inputs: `results.json` has `secure_boot: false`. The records are those of
  `btrfs_migrate`. `seed-migrate` has the LUKS token `systemd-tpm2`, and the
  restart records have `tpm-unlock`, which only a TPM lane writes. The baseline
  was `sha256:b525b81dc2f6...` and the candidate
  `ghcr.io/tuna-os/bonito@sha256:21689cc1e5e4...`.
- `seed-migrate`: the migration probe took 82 s with the same `boot_id`. The
  live root then had one device, the LUKS volume.
- `seed-reboot`: the disk started without the medium, with `tpm-unlock` `pass`
  and the same sha256 of the marker file. The record took 34 s. The harness
  types no passphrase on a TPM lane before 120 s, so the disk opened with no
  passphrase typed. A picture shows the GNOME desktop after the restart. The
  system state was still `starting`.
- `seed-switch-rollback`: the first restart booted the candidate (manifest
  `sha256:e96793a1458c...`) and the second one the baseline. The marker file had
  the same sha256 after each, and `tpm-unlock` was `pass`.
- The serial log of the installed system has no initrd console, so it cannot
  show a prompt or its absence. The TPM result comes from the records.

Status, from USB (`bonito:gnome` unless a line names another cell):

- The migration in a VM, without Secure Boot: `proven` (runs 51563357760 and
  51607852357).
- The restart from the migrated disk with a typed passphrase, with the live file
  intact: `proven` (run 51563357760).
- The removal of the live session at the first start from the disk: `proven` on
  `bonito:gnome` (run 52712199307).
- The same removal on `bonito:kde`: `proven` (run
  [53065574934](https://github.com/tuna-os/tunaos/actions/runs/53065574934)).
- On `bonito:xfce`: `proven` (run
  [53076325451](https://github.com/tuna-os/tunaos/actions/runs/53076325451)).
- On `bonito:cosmic`: `proven` (run
  [53084190059](https://github.com/tuna-os/tunaos/actions/runs/53084190059)).
- On `bonito:niri`: `proven` (run
  [53091299302](https://github.com/tuna-os/tunaos/actions/runs/53091299302)).
- On `marlin:pantheon` (btrfs seed on systemd-boot and composefs): `proven`
  (run [53300551743](https://github.com/tuna-os/tunaos/actions/runs/53300551743); USB, TPM, no Secure Boot; `fishermand` made the account
  `tester`; installed image digest `sha256:def40710ecc4`). `seed-sprout`,
  `seed-migrate`, `seed-reboot`, `seed-switch-rollback` and
  `seed-upgrade-rollback` passed, `live-left` was empty, and `medium-live-undo`
  removed the LightDM autologin file and `liveuser`. The `seed-reboot` picture is
  the LightDM login screen. Not run: a login, Secure Boot, CD. Run
  [53196253939](https://github.com/tuna-os/tunaOS/actions/runs/53196253939) was
  the earlier attempt and stays `unproven` (#6674).
- An install through `fishermand` that makes an account, with a file saved in
  the live session, a TPM unlock and no Secure Boot: `proven` (run
  [53026017407](https://github.com/tuna-os/tunaOS/actions/runs/53026017407)).
- The TPM unlock with no prompt, without Secure Boot: `proven` (run
  51607852357).
- `bootc switch` and rollback on the migrated disk, without Secure Boot:
  `proven` (run 51607852357).
- `bootc upgrade` and rollback on the migrated disk, without Secure Boot:
  `proven` (run 51994636608).
- Under a `secure_boot=true` dispatch on the TPM lane: live boot with
  `SecureBoot` = 1 (`secure_boot.live.enabled: true`, `value: 1`), migration,
  restart of the migrated disk via `\EFI\fedora\shimx64.efi` (with kernel
  lockdown logged in `serial-usb-installed.log`), TPM unlock with no prompt,
  `bootc switch` with rollback, and `bootc upgrade` with rollback: `proven`
  (run [52042711819](https://github.com/tuna-os/tunaOS/actions/runs/52042711819)).
- `SecureBoot` = 1 on the migrated (installed) disk: `proven` (run [53020153089](https://github.com/tuna-os/tunaOS/actions/runs/53020153089),
  `secure_boot.installed.enabled: true`, `value: 1`, `seed-reboot` `pass`).
- The `--no-tpm` typed-passphrase path with `secure_boot=true`: `not run`.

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
   the live file system, adds `rd.luks.uuid` and removes the live entry. It gets
   `--tpm2` only when the LUKS header has a `systemd-tpm2` token. This script
   enrols nothing: the caller prepares the volume before `Run`.
4. Remove `EFI/tunaos-live` from the target ESP.
5. Fail if no boot entry names the new root and the LUKS volume.
6. Run `post.d/30-medium-composefs-verity`. It ran with a real
   `fsverity` in run 53076997948. No published cell reaches it: every composefs cell is
   ext4 (`cells.md`), so it has no btrfs seed. It does nothing on an ostree
   root, also one that has `composefs/objects` (bootc unified storage).
   On a composefs root it checks each object against its sha512 name, enables
   fs-verity and makes the `composefs=?` or `composefs.digest=?` karg strict, in
   the entries of `/boot` and of the ESP. A session that booted composefs fails
   if there is no repository or no entry with the karg.
7. Add a firmware boot entry. If that fails, print a warning: the firmware must
   then start `EFI/BOOT`.

It refuses these cases before it writes to a disk, also with `--dry-run`. To
check the medium, it mounts the ESP and `/boot` of the medium read-only for a
moment, or reads them where the live system has them mounted:

- The session is not live, or its root was no seed.
- The live root is not on one LUKS volume of `TARGET_DISK`.
- `TARGET_DISK` is the medium, or is not a whole disk.
- The medium or the target has no ESP. The medium has a `/boot` and the target
  has none.
- The medium has no `/boot`, and its ESP has no entry for the installed system.
- `/boot` of a GRUB medium has no GRUB directory, or no entry other than the live
  one that names the root of the seed.
- The ESP of the medium has no `EFI/BOOT` loader for this architecture.
- A target partition is smaller than that of the medium, is mounted, or holds
  an open volume.
- A tool that it needs, `post_finish.py` or the verity hook is absent. A
  composefs session also needs `fsverity` (package `fsverity-utils`). The medium
  build installs it on a seed medium only.

Limits:

- `post_finish.py` writes no `crypttab` on an ostree root. Its report has the
  line, but `/etc` is not at the top level of the file system (`rewritten` of run
  51563357760 lists no `crypttab`, nor does that of run 51607852357). The TPM unlock thus depends on the LUKS token
  that `systemd-cryptsetup` finds in the initrd. This is `proven` without Secure
  Boot (run 51607852357).
- The copy keeps the UUIDs of `/boot` and the ESP, because the `grub.cfg` of the
  ESP can find `/boot` by UUID. Remove the medium before the restart. With both
  disks attached, two file systems have the same UUID.
- The live root has no tmpfs overlay, so the changes of the live session move to
  the disk. The first start removes them: see "The live session on the disk".

`post.d/10-medium-finish` is not part of this path. It changes the UUID of a
root that is not mounted.

## systemd-boot and composefs cells

Status: `unproven`, because nobody opened the pictures. The job logs of two runs
show that all six records pass, with switch, upgrade and both rollbacks
(tunaOS#6497). Without `fishermand`: run
[53076997948](https://github.com/tuna-os/tunaOS/actions/runs/53076997948).
With it, at `ad7f032c`: run
[53121167314](https://github.com/tuna-os/tunaOS/actions/runs/53121167314).
Both are `marlin:gnome`, USB, TPM, no Secure Boot, 2027-01-01.

- **Filesystem.** A composefs root on btrfs needs a kernel with the fs-verity fix
  254e15591ee4: 7.3.8 or later in 7.3, or 7.4-rc2. `images.json` can be older than
  the image, so `MEDIUM_BTRFS_SEED=1` gives a composefs cell btrfs, and
  `verify-cell-layout.sh` stops the build unless the image itself has such a
  kernel. Every other medium of these cells stays on ext4.
- **Tools.** `live-seed-tools.sh` installs `btrfs-progs` and `fsverity-utils` in
  the live layer, on a seed medium only.
- **Live writes.** The live initrd of these cells has a `setup-root-conf.toml`
  that puts `/etc` and `/var` in a tmpfs. A seed medium leaves the file out, so
  both are the directories of the deployment and move to the disk.
- **Boot files.** The medium has no `/boot`. `medium-migrate-finish` copies the ESP
  only, and removes `EFI/Linux/medium-live` and the live entry. An entry with no
  `root=` stays as it is: systemd-gpt-auto-generator finds the LUKS volume.
- **fishermand** moves the live system on a seed medium of these cells, with no
  restart. On every other medium of these cells it copies the medium, and the person
  restarts.

```bash
gh workflow run image-installer.yml --ref main -f cell=marlin:gnome \
  -f boot=usb -f btrfs_migrate=true -f publish=false
```

## The live session on the disk

The live session writes an account `liveuser` with no password, a sudo rule with
no password, an automatic login and settings for each desktop. It runs as that
account until the restart, so it cannot remove it. `/usr/libexec/medium-live-undo`
does that at the first start from the disk:

1. `medium-live-setup` calls `snapshot` before its first change and `record`
   after its last hook. The record in `/var/lib/medium-live/undo` has the
   content of each changed file of `/etc`, before and after. Only a seed medium
   does this.
2. `medium-migrate-btrfs` refuses a session with no complete record, so `Check`
   says `supported: false`.
3. `medium-live-undo.service` runs `medium-live-undo run` before
   `systemd-user-sessions.service` and any login manager. It does nothing with
   `tunaos.live` on the command line or without a record.

What the last step does:

- It removes the sudo rule first, then the account, its home and its records.
- It puts back each file of `/etc` that nobody changed after the live setup. A
  file that the install changed stays, for example one with the automatic login
  of the new account. If it still names `liveuser`, it goes back.
- It removes `/etc/cups/subscriptions.conf` and `subscriptions.conf.O` when they
  name `liveuser`. cupsd writes them during the live session, after `record`, so
  the record does not list them. Clients make their subscriptions again.
- The language, the time zone, the keyboard and the names of the computer stay.
- It moves files that the person saved in the live session to `Live session` in
  the home of the new account. Hidden files and settings are not kept. With no
  account, or more than one, they go to `/var/lib/medium-live/Live session`,
  which only root can read.
- It removes the medium-only sysext.

If the account or the sudo rule is still there after that, the service fails.
`systemd-user-sessions.service` requires it, so only root can log in, and the
next start tries again. The `seed-reboot` record of the `btrfs_migrate` lane
fails when anything of the live session is left.

`bonito:kde` run 53031087783 failed on the two cups files. The fix is `proven`
by `bonito:kde` run 53065574934: its journal shows both files removed, and its
`seed-reboot` record found nothing left.

The KDE, XFCE, COSMIC and Niri runs above used the `btrfs_migrate` lane from USB
in QEMU, with a TPM unlock and Secure Boot off (2027-01-01). In each one,
`seed-migrate`, `seed-reboot`, `seed-switch-rollback` and
`seed-upgrade-rollback` were `pass`. An agent, not a person, opened the
pictures:

| Cell | Picture after the restart (`seed-reboot`) | Later pictures |
|---|---|---|
| `bonito:kde` | Login screen with empty username and password fields | `seed-switch` and `seed-upgrade`: black with a pointer. Both rollbacks and `seed-upgrade-follow`: login screen. |
| `bonito:xfce` | Login screen, user "Other..." | Login screen in all five. |
| `bonito:cosmic` | Login screen with a password field and no user name | Login screen in all five. |
| `bonito:niri` | Login screen with an empty username field | `seed-switch`, `seed-upgrade` and `seed-upgrade-follow`: login screen. Both rollbacks: plain grey with a pointer. |
| `marlin:pantheon` (run 53300551743; USB, TPM, no Secure Boot) | LightDM login screen with the user "Tester" and a focused password field; not initial-setup and not an automatic login | All five later pictures (`seed-switch`, `seed-upgrade`, `seed-upgrade-follow` and both rollbacks) are the same login screen, each with its own clock (14:31 to 14:42), so none is stale. `seed-migrate` shows the Marlin Installer welcome page. |

No picture after a restart shows a desktop. A black or grey picture shows no
login screen, so it proves nothing about the login; its cause was not examined.
The KDE, XFCE, COSMIC and Niri runs made no account, so a login is `not run`.
Pantheon is covered by the btrfs seed of `marlin:pantheon` on systemd-boot and
composefs, which has run the migrate lane since #6497, so no btrfs GRUB Pantheon
cell is needed. Run 53300551743 made the account `tester`, so the greeter showed a
login screen. Run 53196253939 made none: `io.elementary.greeter` starts Initial
Setup itself when no account exists (`build_scripts/desktop/pantheon-greeter-refresh.sh`),
which is why its picture was the language page. A login on Pantheon is `not run`
(#6674).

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
- `hooks/post.d/30-medium-composefs-verity` makes fs-verity strict on a
  composefs root. `medium-migrate-finish` runs it, and fails without a composefs
  repository. Run 53076997948 passed it with a real `fsverity`.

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

- Secure Boot (`secure_boot=true`) on the `--no-tpm` typed-passphrase path, CD
  lane (without Secure Boot, `bonito:gnome` passes it: runs 53075434464 and, through
  `fishermand`, 53121148405), and cells other than `bonito:gnome`: `not run`.
- A seed in the default medium. Only a `btrfs_seed`, `btrfs_migrate` or
  `fishermand_install` dispatch sets the flag, so `Check` reports
  `supported: false` on every other medium.
- With `fishermand`: a typed passphrase, Secure Boot, an installer frontend
  on the screen and a login on the desktop are `not run`.
- A systemd-boot composefs cell with Secure Boot or as a CD.
- A move that `Check` refuses for low memory, and the copy that follows.
- New UUIDs for `/boot` and the ESP.

## Out of scope

Seed creation (`btrfstune -S 1`) belongs in CI at build time. It never runs on
the installed machine.
