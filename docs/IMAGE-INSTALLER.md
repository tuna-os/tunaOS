# Image installer e2e

CI proves the hybrid medium boots, installs, and updates. It boots the
exact bytes as a CD and as a USB stick. It then runs the full install for
each promoted cell. One standard applies to all desktops.
[WHAT-WE-CAN-PROVE.md](WHAT-WE-CAN-PROVE.md) says which cells have shown it.

## Cells

`scripts/installer-e2e/matrix.py` reads the resolved cells of
`scripts/lib/installer_medium.py`. A workflow dispatch with a cell name takes
any supported cell, promoted or not. `installer-medium/docs/cells.md` lists
every cell and its status. A new promoted cell joins the nightly run with no
workflow edit.

## Schedule

| When (06:23 UTC) | Cells |
|---|---|
| Monday to Saturday | The promoted cells |
| Sunday | All grid cells (`matrix.py --grid`) |

Promoted cells keep their nightly run, so the ADR 0018 count of 14 green
nightlies for them is unchanged. Cells that are not promoted get a result
weekly instead of daily (#5855). The per-cell evidence artifact stays for 9
days, so a Sunday result lasts until the next one.

Baseline before the split, from #5855: about 3,050 job-minutes per run, 77 jobs,
wall time 524 and 453 minutes, and 3 of 4 runs failed (runs 50063937566 and
49858859852). The 7-day measurement after the split is **not run**. It must
record job-minutes per day, jobs per run, peak concurrent slots, wall time and
failure rate.

| Desktop of the cell | GUI input | Display |
|---|---|---|
| `gnome`, `tuna`, `pantheon`, `kde`, `xfce` | AT-SPI matchers | VGA |
| `brussels:xfce` | AT-SPI matchers | virgl |
| `cosmic`, `niri` | OCR fallback | virgl |

The desktop decides the input path, not the full flavor name:
`cosmic-nvidia` uses the OCR fallback as `cosmic` does. Cosmic and Niri have
no tested AT-SPI tree, and their compositors need a render node. The
Brussels XFCE session runs `xfwl4`, which also needs one. `GPU_FLAVORS` and
`GPU_CELLS` in `scripts/installer-e2e/matrix.py` name these cells. The
`bonito:xfce` cell runs LightDM on X11 and needs no render node.

## The hosted GPU path

A hosted runner has no GPU. The cells above still run on one, with this
setup in `image-installer.yml`:

1. The job installs `libegl1`, `libegl-mesa0`, `libgl1-mesa-dri` and
   `libgbm1`. With no `libEGL.so.1`, the QEMU display (`egl-headless`) aborts
   and the guest has no virgl.
2. The job loads the `vgem` kernel module when the runner has no render node.
   `vgem` gives QEMU `/dev/dri/renderD128`, and Mesa renders on it in software.
3. The job makes the render node writable by everyone, right before the e2e
   step. The step passes `--virgl` only when the node is writable, so a
   node with mode 0660 dropped `--virgl` without a message.
4. GPU cells boot OVMF from one file with its variables in RAM
   (`/usr/share/ovmf/OVMF.fd`). In runs with a variable write to a block device, the QEMU log held
   `eglMakeCurrent failed: EGL_BAD_ACCESS`. A niri install then froze at its
   last step. We suspect the write, and we did not prove it. With
   RAM variables, 4 of 4 lanes ran clean. Before it, about half of the runs
   froze.

The guest then reports `[drm] features: +virgl`. The harness fails a stage-1
screen that has one color. A record has a `display` field that names a host
display fault. The step `Record GPU/DRM capability` writes `gpu-preflight.txt`
with what the runner offered. Without virgl, `xfwl4` stopped with
`NoRenderNode` (run 46048824774), and the screen of niri stayed black (runs
45637943733 and 45651256265).

The baseline and candidate digests come from the published ref of the cell.
`bonito-rawhide:gnome` publishes as `bonito:gnome-rawhide`.

## The AWS option

A dispatch with `runner=runs-on` runs the e2e cells on the pool `kvm-amd64` of
[tuna-os/ci](https://github.com/tuna-os/ci/blob/main/docs/runs-on-aws.md), at
most 8 at a time. All other runs use GitHub's runners. A run on AWS never
publishes. No cell has run on this pool: unproven.

## The seven stages

1. Live boot.
2. Installer pages.
3. Install.
4. TPM unlock or recovery key.
5. First-boot setup.
6. Desktop plus `bootc status`.
7. `bootc switch` plus rollback.

Every stage runs on the USB lane and on the CD lane. The `boot` input picks
`usb`, `cdrom` or `both`. A stage that the harness cannot check reports
`unverified`, not `pass`. With one image digest, stage 7 writes
`todo: needs 2 digests`. Stage 4 passes only when the recovery key opens the
disk with the TPM token off.

The `secure_boot` input boots the VMs with Secure Boot on. It takes
`distro-chain` cells only and never publishes. See
[SECURE-BOOT.md](../installer-medium/docs/SECURE-BOOT.md#the-e2e-run-with-secure-boot-on).

The `tpm` input set to `false` runs the passphrase path instead. A GRUB cell
reads its configuration from a stub on the CD (`repart/iso-grub-stub.py`).

On btrfs cells, stage 3 also looks for a file that it wrote in the live
session. That does not prove that the file survives the install: the session
is still the live one, so the harness records `live-file-survives` as
`unverified`. On EL10 cells the
reboot handoff is a TODO marker until #4908 and #4909 land.

The `installer_account` input (default off) makes our installer on Rune ask for
the account on a cell where `gnome-initial-setup` makes it (#6510). The harness
starts the installer again in the live session with a recipe that has a `user`
step, types the account, and stage 5 logs in as it. The medium does not change.
Such a run never publishes.

The `keyboard` input (`none` or `fr`, default `none`) is a test-only lane for
the disk unlock prompt of a no-TPM install (#5090). With `fr` the harness runs
`localectl set-keymap fr` in the live session, restarts the installer so that it
picks the layout up, and types the disk passphrase, the recovery key and the
greeter login with French key positions. It screenshots the unlock prompt before
typing and again before Return; Plymouth masks the characters, so the proof is
that the French key positions unlock the disk. It only works on installers on
Rune that make the account (see `installer_account`). Run 53216840740
(`bonito:xfce`, `tpm=false`, `keyboard=fr`) ran it and failed `first-boot-setup`
on CD-ROM and USB: the prompt rejected the French key positions. Run 53313424906,
on the fisherman fix, unlocked the disk but failed at the greeter login. Run
53323819340 (`bonito:xfce`, `tpm=false`, `keyboard=fr`) passed all seven stages
on CD-ROM and USB, and the `unlock-keyboard-fr-prompt-*` and
`unlock-keyboard-fr-typed-*` pictures show the French key positions opening the
disk: proven for that cell. Its `e2e.log` also prints `greeter X server has us,
localectl says fr`, an open LightDM X11 greeter layout issue (see
[the failure record](ci-troubleshooting/failures/5090-bonito-xfce-keyboard-fr-unlock.md)). Such a run never publishes.

The `btrfs_seed` input (default off) marks the btrfs root of the medium as a
seed (#4908). The harness then adds a `seed-sprout` record after stage 1. It
says whether the live root is a writable sprout that
`io.tunaos.Install.Migrate` can move. The build refuses a cell that is not
btrfs, and a run with this input never publishes. The sprout is proven on
`bonito:gnome` only: see the run below.

The `btrfs_migrate` input (default off) builds the same seed medium and calls
`io.tunaos.Install.Migrate` in the VM. The lane then has only the records
`live-boot`, `seed-sprout`, `seed-migrate`, `seed-reboot`,
`seed-switch-rollback` and `seed-upgrade-rollback`: stages 2 to 7 do not run. It checks that a live file
survives the move to an encrypted disk without a restart. Then it takes the
medium out, starts that disk and checks the file again. On a TPM lane the probe
enrols the disk in the TPM, and a passphrase prompt at any restart is a failure.
The `seed-switch-rollback` record runs `bootc switch` to the candidate and
`bootc rollback`, and checks the digest and the file after each restart. The
`seed-upgrade-rollback` record runs after it passes. It follows a reference local
to the VM, changes that reference to the candidate, runs `bootc upgrade` and
`bootc rollback`, and checks the same things after each restart. The lane needs a GRUB btrfs cell. It never publishes:

```bash
gh workflow run image-installer.yml --ref main -f cell=bonito:gnome \
  -f boot=usb -f btrfs_migrate=true -f publish=false
```

With `-f fishermand_install=true` the same lane lets `fishermand` do the install,
with the calls of an installer frontend: an account, a language, a host name and
an encrypted disk. A file is saved as the live user before it. After the restart
the account must take its password, and own that file.
This is `proven` with the pinned `fishermand` (`34e1104b`) on `bonito:gnome` from
USB with a TPM unlock, without Secure Boot (run
[53026017407](https://github.com/tuna-os/tunaOS/actions/runs/53026017407), all
pictures opened; evidence in
[WHAT-WE-CAN-PROVE.md](WHAT-WE-CAN-PROVE.md#seed-medium-install-through-fishermand)). A typed passphrase,
Secure Boot, an installer frontend on the screen and a login on the desktop are
`not run` with `fishermand`. A CD is `not run`.

On `bonito:gnome` from USB, without Secure Boot, these are `proven` (run
51607852357, all five records passed, artifact opened): the migration, the
restart from the migrated disk with a TPM unlock and no prompt, `bootc switch`
and rollback, and the live file with the same sha256 after each restart. Run
51563357760 proved the restart with a typed passphrase. `bootc upgrade` and
rollback on the migrated disk are `proven` for the same cell, from USB, without
Secure Boot (run 51994636608, artifact `image-installer-bonito-gnome` opened:
`seed-upgrade-rollback` passed with the digests baseline, candidate, baseline,
the same live-file sha256 after each restart, and a TPM unlock; all nine pictures
were opened: the desktop after the follow and rollback restarts, no prompt, and
a boot splash after the upgrade restart, whose digest and sha256 come from the
stage record). Under a `-f secure_boot=true` dispatch on `bonito:gnome` from USB
(TPM lane), live `SecureBoot` = 1 (`secure_boot.live.enabled: true`, `value: 1`),
migration, restart from the migrated disk via `\EFI\fedora\shimx64.efi` (with
kernel lockdown logged in `serial-usb-installed.log`), TPM unlock with no
prompt, `bootc switch` with rollback, and `bootc upgrade` with rollback are
`proven` (run [52042711819](https://github.com/tuna-os/tunaOS/actions/runs/52042711819),
artifact `image-installer-bonito-gnome` opened: `results.json` has
`"secure_boot": true`, `usb-stages.json` passed all six records with
`tpm-unlock: pass`, `booted` baseline/candidate/baseline for
`seed-upgrade-rollback`, and marker sha256 `8e4dbc7756b6...` across every
restart; `serial-usb-installed.log` booted `\EFI\fedora\shimx64.efi` with kernel
lockdown; all nine pictures were opened: live desktop and Welcome dialog, boot
splash on `usb-seed-reboot` and `usb-seed-switch`, GNOME desktop with no
passphrase prompt on `usb-seed-switch-rollback`, `usb-seed-upgrade-follow`,
`usb-seed-upgrade`, and `usb-seed-upgrade-rollback`, and black `usb-0-boot-01`);
that run did not read `SecureBoot` on the migrated disk. `SecureBoot` = 1 on the
migrated (installed) disk is `proven` (run [53020153089](https://github.com/tuna-os/tunaOS/actions/runs/53020153089),
`bonito:gnome`, USB, artifact opened: `usb-stages.json` has
`secure_boot.installed.enabled: true`, `value: 1`, and `live-boot`,
`seed-sprout`, `seed-migrate`, `seed-reboot`, `seed-switch-rollback` and
`seed-upgrade-rollback` all `pass`); the
`--no-tpm` typed-passphrase path with `secure_boot=true` is `not run`. See
[btrfs-seed-migrate-hook.md](../installer-medium/docs/btrfs-seed-migrate-hook.md).

## Run it from a branch

Add the label `run-installer-e2e` to a pull request that touches
`installer-medium/`, `tunaos.toml`, or the workflow file. The run starts
without a merge and never publishes. It runs one cell, `albacore:gnome`.
`workflow_dispatch` lists the workflow
only once its file is on the default branch.

## Publish

Dispatch runs publish nothing unless you set `publish`. Only a run on the
default branch publishes, also with `publish` set. A run on another branch
builds and tests the medium, then stops. A called run uses the caller's ref,
so it publishes only from the caller's default branch.

The Sunday run publishes each cell that passes, while the repository variable
`INSTALLER_MEDIUM_PUBLISH` is `true` (ADR 0018, amendment of 2026-12-17). That
run stays on GitHub's runners, because a run on AWS never publishes. Without the
variable, and from Monday to Saturday, a scheduled run only tests. Only the
owner sets the variable. To stop the publishing, delete it.

CI publishes only after all stages pass on a cell. It pushes the OCI
layout from `chunk-publish.py` to `ghcr.io`, then signs the digest with
keyless cosign. The receipt holds the digest, the config hash, and the
verify output.

| Tag | Example | Moves |
|---|---|---|
| `<variant>-<flavor>` | `albacore-gnome` | To the newest digest that passed. A failed run leaves it where it was. |
| `<variant>-<flavor>-YYYYMMDD` | `albacore-gnome-20261227` | A second publish on the same day moves it. |

All tags are for amd64. Escape Hatch and the browser builder pin a digest, not
a tag.

Retention (`installer-medium/publish/retain-tags.py`) keeps the five newest
dated tags of a cell. With an older one it deletes the signature and the
attestation. It never deletes a version that also carries the undated tag. The
schedule publishes weekly, so a pinned digest stays for about five weeks. Each
approved dispatch makes that shorter.

A new image reaches people when Escape Hatch pins it. For an image built in
its own repository, such as Ohio, take the pin from the `installer-pin:` line
in the log of the publish step. It holds the manifest digest, the medium's
sha256 and size, the receipt digest and the download size. The fields go in
`helper/internal/catalog/siblings.go` and `iso-builder/app/public/siblings.js`
of tuna-os/escape-hatch.

## Cost

Each cell runs two boots in one job. The job budget caps a cell at six
hours. Two cells run side by side, so a full run ends in about six
hours. Real times land in `comparison.json` after the first green run.

## Local checks

Run the full loop with no KVM or root:

```bash
python3 scripts/installer-e2e/run_e2e.py --list-stages
python3 scripts/installer-e2e/run_e2e.py --dry-run --cell tromso:kde --medium out.iso
python3 -m pytest tests/test_installer_e2e_matchers.py tests/test_installer_e2e_harness.py -q
actionlint .github/workflows/image-installer.yml
```

VM boots, builds, and the publish path run in CI only.

## Warnings: defects that no stage fails on (tunaOS#5982)

A green lane says that the steps could be driven to the end. At the end of
each lane, `scripts/installer-e2e/evidence_checks.py` also reads the records
and reports:

| Warning | Source |
|---|---|
| A failed unit on the installed system that no issue tracks | `systemctl --failed` in `desktop-status` |
| The installed system has another language than the live session | `localectl` in `live-boot` and in `installed-system` |
| A window is open with the installer (niri cells only) | `niri msg --json windows` in `live-boot` |
| No window of the installer has the focus (AT-SPI cells only: not niri, not COSMIC) | `installer-windows` in `live-boot` |
| The first-boot language page was not measured (COSMIC cells only) | `language-page` in `desktop-status` |
| The disk asked for the passphrase after the switch, on a TPM cell | `switch-rollback` |

They go into `warnings` and `known-failures` of `<boot>-stages.json`, the run
summary, and the job log. They change no stage status and no exit code.

`language-page` (tunaOS#4517) is `pass` when the "Select a language" page of
cosmic-initial-setup lists 3 or more rows. It is `fail`, and fails
`desktop-status`, when the page lists fewer or `locale -a` has no UTF-8 name
other than `C.utf8`. All other results are `unverified`, with a reason. The
picture is `<boot>-6-language-page.png`.

`scripts/installer-e2e/known_failed_units.toml` names the failed units that an
open issue tracks, for each cell. Such a unit is listed as known with its
issue, not as a warning. Remove an entry with the fix.

To judge the records of an old run again:

```bash
python3 scripts/installer-e2e/evidence_checks.py wolffish:kde e2e/evidence/*-stages.json
```

## Stage timing and `--disk-cache` (tunaOS#5089)

Every run writes `disk_cache` ("none" when `--disk-cache` is unset) into
`results.json` and each `<boot>-stages.json`. The stage file also carries
`stage_seconds`: wall-clock seconds per stage, keyed by stage number
(`{"3": 412.7}` is the install). A stage that did not run has no key.

To measure whether `cache=unsafe` shortens the install, run one cell twice on
a KVM host, once with `--disk-cache none` and once with `--disk-cache unsafe`,
then compare `stage_seconds["3"]` of the two `<boot>-stages.json` files.

In CI, dispatch `image-installer.yml` twice with the `disk_cache` input set to
`none` and `unsafe`. A non-default value never publishes. `compare_paths.py`
copies `disk_cache` and `stage_seconds` into `comparison.json` and the job
summary, and prints a `stage3_seconds=` line.

Result, stage 3 seconds on `albacore:gnome`, one run per mode:

| `disk_cache` | CD-ROM | USB | Run |
|---|---|---|---|
| `none` | 128.9 | 125.8 | [50672697564](https://github.com/tuna-os/tunaOS/actions/runs/50672697564) |
| `unsafe` | 171.2 | 145.7 | [50646049563](https://github.com/tuna-os/tunaOS/actions/runs/50646049563) |

In this pair `unsafe` was not faster. It is one sample per mode, in separate
CI runs, so it does not show that `unsafe` is slower in general. It gives no
reason to change the default: `--disk-cache` stays opt-in. The default leaves
`cache=` out, which is QEMU's own default and not `none`; this pair did not
measure it.
