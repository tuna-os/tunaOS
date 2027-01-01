# installer-medium: build the hybrid installer medium

CI builds the hybrid medium once per cell and publishes it as an OCI image
for the installer. CI signs the image. It is the
[default install path](../docs/adr/0018-image-installer-suite-and-fisherman-retirement.md#amendment-2026-12-17-the-medium-is-the-default). Builders only fetch, verify, and write it. Never run
an image build locally; CI owns `bootc install`, `systemd-repart`, and
`btrfstune -S`.

## Cells

Every variant:flavor of the `tunaos.toml` matrix resolves to one medium cell.
`scripts/lib/installer_medium.py` computes each row by rule, so the cells
cannot drift from the matrix. [`installer-medium/docs/cells.md`](docs/cells.md) is the
generated table.

| Field | Source |
|---|---|
| Frontend | `[installer_medium.frontends]` maps the desktop of the flavor to a directory in `frontends/`. The desktop is the flavor up to its first dash: `kde-nvidia` uses `kde`. |
| Bootloader, backend | The installer recipe probe on the published image, recorded in `evidence/images.json`. |
| Filesystem | The same probe with the btrfs opt-in. EL bases and Fedora ELN (no btrfs module) get xfs. Other bases get btrfs. A composefs image on a kernel without the btrfs fs-verity fix (7.3.8 in 7.3, or 7.4-rc2) gets ext4. |
| Architectures | `platforms` of the flavor, else of the variant. |

Each cell has one status:

- `promoted`: supported, and in the nightly. `promoted = true` in
  `[[installer_medium.cells]]` sets it. Ten cells have it:
  `albacore:gnome`, `albacore:kde`, `gurnard:pantheon`, `tromso:kde` and
  `bonito:{gnome,tuna,kde,cosmic,niri,xfce}`.
- `supported`: the evidence gives a layout. Dispatch the workflow with the
  cell name to build it.
- `unverified`: no image, an image that the scan cannot read, or a flavor
  that is not built. The row states the reason. A build stops with that
  reason. The resolver guesses nothing from a name.
- `no-medium`: a `base` flavor. It has no graphical session, so it has no
  installer on screen. Install it with `bootc install` or a disk image.

### Evidence

```bash
installer-medium/evidence/scan-images.py [--cell CELL]...
scripts/gen-installer-medium-cells.py
```

`scan-images.py` reads each layer of each published image from the
registry. It keeps only the paths that the probe reads, then runs
`live-iso/common/src/installer-recipe-backend.sh` on that tree. It writes the
result with the image digest and the date. Only this script uses the network.
Run it again when an image changes its bootloader or backend, then generate
the table. `verify-cell-layout.sh` runs the probe again inside the image at
build time and stops the build on a difference.

An image can carry the probe inputs in the label
`org.tunaos.installer.probe`. The script reads that label from the image
config first, and reads the layers only when the label is absent or not
valid. `--layer-scan` ignores the label. No published image has the label
yet: [docs/probe-label.md](docs/probe-label.md) has the design and the
rollout steps.

`tests/test_installer_medium_cells.py` replays the probe on every record.
`tests/test_installer_probe_label.py` holds the label reader to the result
of the layer scan.
`scripts/lib/installer_medium.py` validates the table.

### Explicit rows

`[[installer_medium.cells]]` can declare `filesystem`, `bootloader` and
`backend` with a `reason`. Use it for an image that the scan cannot read:
`tromso:kde` and `brussels:xfce` are BuildStream images and have no matrix
flavor. A declared bootloader or backend that contradicts the evidence fails
validation. A declared ext4 can replace a measured btrfs.

`live_payload = "image"` says that the image carries the live payload itself:
fishermand, the frontend and the `tunaos.live` units. Its own project builds
them in, as Icefish does with Nix. The medium then builds no
`Containerfile.live` layer and runs no probe. A layer changes the composefs
digest that a sealed UKI names. Such an image also has no shell for the probe.

For Snapper, a change under `installer-medium/` reaches the medium only after
`build-snapper.yml` publishes a new image. Its path filters start that build on
main. A `fisherman_ref` change in `tunaos.toml` needs a manual dispatch.

`sealed_uki = true` says that the image boots a prebuilt UKI (Icefish). `bootc
install` refuses `--karg` for it, so the medium passes none. `live_payload` does
not imply it: Snapper carries its payload and still takes kernel arguments.

The row must declare `filesystem`, `bootloader` and `backend` (tunaOS#5291).
The checklist in
[`installer-medium/docs/retire-path.md`](docs/retire-path.md#onboarding-checklist) says what a
new BuildStream image needs.

### Bootloader target

`evidence/bootloader-target.json` records, for each base, if the distribution
publishes a signed systemd-boot and who signs it (tunaOS#4955). The resolver
reports a target for each variant next to the current bootloader. No cell
changes its bootloader from that record. A maintainer decision in `decisions`
replaces the derived target of a variant. The same file records which bootc
backend accepts systemd-boot, and which bases publish a signed UKI.

### Disks that already hold something

`image-installer.yml` installs onto an empty disk.
`installer-disk-scenarios.yml` runs `scripts/installer-e2e/disk_scenarios.py`
on virtual disks that are in use (LVM, RAID, swap, LUKS) or shared with Windows
or another Linux. It cancels, installs through `fishermand`, starts the
installed disk without the medium, and checks that the old partitions did not
change.

## Secure Boot

Each supported cell has a `secure_boot` mode (tunaOS#4955):

- `distro-chain`: the distribution signs what the medium boots. Every GRUB
  cell has it. A systemd-boot cell has it only when the shim of the base
  accepts the signed systemd-boot (`shim_accepts` is `yes`).
- `tunaos-key`: the CI of tunaOS signs systemd-boot. `secure_boot_enroll` says how
  the medium enrolls the key: `if-safe` (default), `manual`, `off` or `force`.
  A `tunaos-key` cell always boots systemd-boot.

`secure_boot_vendor_sha256` pins the vendor certificate of a `distro-chain`
cell. `[[installer_medium.cells]]` can declare all four fields with a
`secure_boot_reason`; the validator applies the same rules. When
`secure-boot/bases.toml` (tunaOS#4958) is in the tree, the resolver takes
`shim_accepts` and the pins from it.

### Wahoo

Wahoo is Fedora ELN. Its `os-release` has `rhel` in `ID_LIKE`, so the
resolver puts it with the EL bases and gives it xfs. That is the intended
result: ELN is the EL base of the next release, not a Fedora desktop base.
`tests/test_installer_medium_config.py` holds the row to xfs.

### Redfin and the BuildStream images

Redfin (RHEL 10) is not in `tunaos.toml`, so it has no row. It is an EL10
base, so its filesystem is xfs. No scan has read its bootloader and backend:
the image is local-build only. See [`installer-medium/docs/retire-path.md`](docs/retire-path.md)
for that and for the BuildStream repositories.

## Build flow

```bash
installer-medium/build-medium.sh CELL OUT.ISO [--dry-run]
```

Steps in order:

1. `build-live-image.sh`: podman builds `Containerfile.live` FROM the cell
   ref. The live layer carries skip drop-ins, the live setup, and the
   dracut config. It never alters the deployed image behavior: each unit
   keys off `tunaos.live`. A payload stage also builds `fishermand` from
   `fisherman_ref` (`daemon/build-fishermand.sh`) and runs
   `frontends/install-frontend.sh` for the cell's desktop. The layer ships
   the four `fishermand-*.socket` units, `fishermand.service`, the polkit
   policy and rules, and the autostart entry. This step runs before repart
   copies the partitions, so every later step carries the daemon and frontend.
   `verify-cell-layout.sh` then runs the probe inside that image.
2. `build-to-disk.sh`: `bootc install to-disk` writes the live layer image
   to a blank disk with the cell backend and bootloader. The script sizes the
   disk from the image (x1.25, plus `MEDIUM_FLATPAK_RESERVE_MB`, 6144 by default
   or 10240 for a cell with `flatpak_set = "image"`,
   and `MEDIUM_BOOT_RESERVE_MB`); `MEDIUM_RAW_SIZE` overrides.
3. `add-live-entry.sh`: writes the live boot entry. GRUB cells get a BLS
   entry, and copies of the kernel and initrd on the ESP. Systemd-boot cells get a
   Type #1 entry plus the live-only initrd (Dakota pattern).
4. `sysext/build-sysext.sh` + `place-sysext.sh`: the sysext
   with the pinned systemd goes into `/var/lib/extensions` on the medium.
   On an ostree or composefs medium that is the `var` directory of the
   deployment, not `var` of the mounted root (`medium-paths.sh`).
5. `repart/build-hybrid.sh`: `systemd-repart --el-torito=yes` copies each
   partition with `CopyBlocks=` into the hybrid file. One file boots as CD
   and as dd-written USB. `repart/pad-sector.sh` then pads the file to a
   multiple of 2048 bytes (Ventoy refuses other sizes).
6. `flatpak/bake-flatpaks.sh`: installs and deploys the fixed set from
   `[flatpak_preinstall]` into `/var/lib/flatpak`, then
   `scripts/check-flatpak-medium.py --store` reads the deployed store
   (`flatpak list`) and proves it equals the generated policy.
   A cell with `flatpak_set = "image"` (`ohio:tuna`) bakes what its own image
   declares in `preinstall.d` instead (`flatpak/image-set.py`), runtimes
   included, and the check compares the store with that set. A declared ref
   that neither Flathub nor FlatPark carries stops an x86_64 build.
   With `MEDIUM_BTRFS_SEED=1` only, `seed-medium.sh` runs next.
7. `publish/chunk-publish.py`: chunks, compresses, and writes the OCI
   layout that `tacklebox write-medium` reads.

8. `publish/make-bmap.sh`: runs `bmaptool create` on the finished medium and
   uploads `medium.bmap` with the receipt. The map describes the image and
   changes no byte of it. The job summary shows the sparse ratio (mapped
   bytes over apparent size).

### Write the medium to a USB drive with the block map

Download `medium.bmap` from the `image-installer-<tag>-receipt` artifact. Put
it next to the raw medium file, with the same name and a `.bmap` suffix, or
name it:

```bash
sudo bmaptool copy --bmap medium.bmap medium.iso /dev/sdX
```

`bmaptool` writes only the mapped blocks and checks each range against the
map. Plain `dd` still works and writes every block.

`--dry-run` prints each step and touches nothing. The test suite drives it
without root.

## The daemon

`fishermand` is the Varlink daemon that every frontend talks to. It
serves the `io.systemd.SysInstall` and `io.systemd.CryptEnroll` calls that
gnome-setup uses. The native frontends use the same sockets. The
daemon knows the live entry `medium-live` and the `tunaos.live` kernel
argument. On the installed copy it removes the medium-only sysext and
`EFI/tunaos-live`. It supports encrypted installs only.

`fisherman_repo` and `fisherman_ref` in `tunaos.toml` pin the source: a
commit on `dev` of `tuna-os/fisherman`. `tuna-os/installer` takes that
repository as a submodule. A fix that is not on `dev` yet is a patch in
`daemon/patches/`. The build stops if a patch no longer applies.

The Go module is at `fisherman/` in `tuna-os/fisherman` and at
`fisherman/fisherman/` in `tuna-os/installer`. `daemon/fisherman-module-dir.sh` finds
it in both, so the pin move is a `tunaos.toml` change only.

## Secure Boot

`secure-boot/stage-medium.sh MODE ROOT ESP` runs after the live entry exists.
`MODE` is `distro-chain` or `tunaos-key`. A `secure_boot` dispatch sets
`MEDIUM_SECURE_BOOT` from the cell. `distro-chain` verifies the distro files.
On a systemd-boot cell it first stages the distro's shim and signed
systemd-boot (Debian amd64 and openSUSE x86_64 only, so far; the openSUSE cells
are unproven with Secure Boot on). `tunaos-key` stages shim, MokManager, the certificate and
the key bundle. Only CI signs (`secure-boot/ci-sign.sh`). See
`docs/SECURE-BOOT.md` for the facts per base, the flows and the threat notes.

## CD boot support

Linux does not scan `sr` devices for partitions. The `90medium-sr0` dracut
module starts a service for each drive. The service attaches a disc that has
a GPT as a read-only loop device. PARTUUID paths then resolve on both boots.
A GRUB cell also needs `repart/iso-grub-stub.py`: the signed GRUB looks for
its configuration in the ISO 9660 file system of the disc. The same script
writes `EFI/BOOT/GRUB.CFG` for Ventoy's GRUB2 mode, which loads
`EFI/tunaos-live/ventoy.cfg` from the ESP (`add-live-entry.sh` writes it). Run
51895347639 proves that Ventoy path on `yellowfin:gnome`, on the head
`119735e77` of PR #6290.

An image with no dracut keeps its own initramfs, so the module is not in it.
A Type #1 live entry of such a cell (Brussels, Tromsø) carries the same
service, rule and script in `live.initrd`, which `add-live-entry.sh` appends
to the image's initrd. The script needs only `losetup` and `udevadm`: the
initrd of a GNOME OS image has no `dd`. A UKI cell with no dracut has no
initrd to append to, and its CD boot and Ventoy ISO mode boot have no fix yet.

A Ventoy disk in ISO mode gives Linux no disc at all. `medium-exfat.sh` in the
same module then finds the ISO on the exFAT partition and attaches it (see
`installer-medium/docs/hybrid-medium.md`). `live.initrd` carries it too, with the exFAT module
of the live image, where the kernel has exFAT as a module. Icefish has no
Ventoy ISO mode support: its initrd does not have `medium-exfat`.

## Hooks for #4908 and #4909

- `hooks/initrd-90medium-install/`: initrd module slot for the seed,
  migrate, copy, and soft-reboot payload.
- `medium-migrate.socket`: the Varlink interface `io.tunaos.Install.Migrate`.
  It runs `hooks/medium-migrate-btrfs`. No medium uses it by default.
- `seed-medium.sh`: marks the btrfs root of a finished medium as a seed. It is
  an opt-in: `MEDIUM_BTRFS_SEED=1`, or the `btrfs_seed`, `btrfs_migrate` or
  `fishermand_install` input of `image-installer.yml`. Such a medium is never published. It is proven on
  `bonito:gnome` only (run 51563357760).
- `hooks/medium-migrate-finish`: puts the boot files on the disk that the live
  system moved to. GRUB cells only. The `btrfs_migrate` probe calls it, and so
  does `fishermand` (run 53026017407).
  On a composefs root it then runs `post.d/30-medium-composefs-verity`, which
  makes fs-verity strict. That needs `fsverity` in the live image. This step is
  unproven (tested with a stub only), and no published cell can reach it: the
  composefs cells are ext4, so they have no btrfs seed, and they use
  systemd-boot, which `medium-migrate-finish` refuses (`installer-medium/docs/cells.md`).
  On `bonito:gnome` from USB without Secure Boot, the restart from that disk
  with a TPM unlock and `bootc switch` with rollback are proven (run
  51607852357), and so are `bootc upgrade` and rollback (run 51994636608). Under
  a `secure_boot=true` dispatch on the TPM lane (run 52042711819), live
  `SecureBoot` = 1 (`secure_boot.live`), restart via `\EFI\fedora\shimx64.efi`
  with kernel lockdown in the serial log, TPM unlock, `bootc switch` with
  rollback, and `bootc upgrade` with rollback are `proven`. `SecureBoot` = 1 on
  the migrated disk is `proven` (run 53020153089,
  `secure_boot.installed`). The `--no-tpm` typed-passphrase path
  with `secure_boot=true` is `not run` (see
  `installer-medium/docs/btrfs-seed-migrate-hook.md`).
- `hooks/medium-install-post`, `medium-install-post@.service`: target-disk
  finish step that gnome-setup starts.
- `installer-medium/docs/btrfs-seed-migrate-hook.md`,
  `installer-medium/docs/el10-soft-reboot-hook.md`,
  `installer-medium/docs/el10-soft-reboot-spike.md` (probe status):
  the contracts that each issue makes. The EL10 verdict: plain ostree has no
  soft-reboot path, so EL10 keeps a normal reboot.

## Boundaries

- `.github/workflows/` belongs to the CI session.
- `installer-medium/frontends/{kde,cosmic,niri,xfce}/` belong to the native-frontend session. See `frontends/README.md` for the contract.
- Never post the vendored patch upstream; systemd#44968 carries it.

## Live-media preflight (tunaOS#4904)

`scripts/live-media-preflight.sh --image IMAGE` (or `--root DIR`) runs the
fisherman shipped in a live medium against a recipe whose disk is
`/never-a-device`. fisherman hashes every embedded blob before it validates the
disk, so the check passes only on that exact disk error and writes nothing. The
expected line sits in `scripts/live-media-preflight.pin` beside the fisherman
commit it was read from. `tests/test_live_media_preflight_pin.py` fails when that
commit differs from `fisherman` in `image-versions.yaml`. When a new fisherman
changes the order of validation, update both lines of the pin file.
Without a `media-input.json` receipt fisherman cannot verify the medium, so the
script reports "not run" and exits 0. That is not a pass. `tacklebox build`
writes no receipt, but its ISOs embed an offline payload, normally in
`LiveOS/store.squashfs.img` (X13s media has none). On these ISOs the preflight
only checks that the rootfs and store images are present and not truncated. It
does not hash the blobs of that payload.
For the ISOs that `scripts/build-iso-tacklebox.sh` builds, which include every
ISO of `reusable-build-artifacts.yml`, the payload is checked at build time only.
Before `tacklebox build` packs the staged store, it reads every payload layer
back, checks its digest, and fails the build on a mismatch
([tacklebox#604](https://github.com/tuna-os/tacklebox/pull/604), in the
`tacklebox` pin of `image-versions.yaml`). The log line is
`[offline-store] verifying layers of <ref>`. That check ends before
`mksquashfs`: it does not cover the packed store, the finished ISO or later
damage to the medium. Embedded-blob verification of the finished ISO is still
**unproven**. The `cmd/purebuild` run below does not cover these ISOs.

Record of 2026-12-25, for tunaOS#6107: `iso-e2e.yml`
[run 51741469765](https://github.com/tuna-os/tunaos/actions/runs/51741469765),
cell `albacore:gnome`, commit `1a30840701aafe898e8c53a70e736c634fd8e2f1`,
tacklebox `d5324fb8908b28a51788c0c8043a835f10ef0e45`. It stands in for run
51577475139, whose logs were not read. It is not a reading of that older build.
The build log (`iso-build.log`) has one of the four lines:

```
>>> [offline-store] verifying layers of ghcr.io/tuna-os/albacore:gnome in embedded store
```

The other three did **not** appear. Only one of those absences is evidence.
Run 51741469765 was built without `--verbose`, and at that pin tacklebox
then discards the stdout of the squash script
([`runner.DefaultRun`](https://github.com/tuna-os/tacklebox/blob/d5324fb8908b28a51788c0c8043a835f10ef0e45/internal/runner/runner.go)):

| Line | Printed by | Its absence means |
|---|---|---|
| `squashfs carries SELinux labels` | the tacklebox process | the live root was **not** labelled |
| `selinux-pseudo failed` | the squash script | nothing: the line cannot reach the log |
| `mksquashfs -pf rejected` | the squash script | nothing: the line cannot reach the log |

CI builds now pass `--verbose` (`TUNAOS_TACKLEBOX_VERBOSE`, default 1 under
`GITHUB_ACTIONS=true`), so for a build made after that change the absence of
the two warning lines is evidence. The table above describes the run
without `--verbose`; run 52000369419 (below) is the one with it.

The script's `selinux pseudo file: N lines` and `SELinux labels embedded` lines
are discarded too. So the `no match` in `iso-build-selinux.log` for other
`SELinux` or `enforcing=0` lines is not evidence either.

The live root is **not labelled**. For an unlabelled root the pinned source
[keeps `enforcing=0`](https://github.com/tuna-os/tacklebox/blob/d5324fb8908b28a51788c0c8043a835f10ef0e45/cmd/tacklebox/build_install.go#L306)
on the live boot entry, which makes the session permissive. That is read from
the source, not measured: `serial.log` does not carry the live kernel command
line. The session (`serial.log`) was permissive, and the two paths that it
probed had no label:

```
TUNAOS_SELINUX_PROBE enforce=Permissive lib=3.11-2.el10 policy=43.1-1.el10
TUNAOS_SELINUX_PROBE label=system_u:object_r:unlabeled_t:s0
TUNAOS_SELINUX_PROBE dir=system_u:object_r:unlabeled_t:s0
TUNAOS_SELINUX_PROBE expected=system_u:object_r:default_context_t:s0
```

The probed paths are `/etc/selinux/targeted/contexts/dbus_contexts` and its
directory. The other paths of the live root were not probed.

**Why the root was not labelled (measured, run 52000369419).** In `iso-e2e.yml`
run [52000369419](https://github.com/tuna-os/tunaos/actions/runs/52000369419)
(main, `--verbose`, `albacore` gnome, kde, cosmic, niri, xfce) `selinux-pseudo`
wrote a full pseudo file (`>>> [live] selinux pseudo file: N lines`, 164958 to
368453 lines), and then the runner's `mksquashfs version 4.6.1 (2023/03/25)`
aborted on it with `malloc(): corrupted top size Aborted (core dumped)`. All five
flavors logged `mksquashfs -pf rejected the SELinux pseudo file`, so the entry
kept `enforcing=0` and every live session probed
`TUNAOS_SELINUX_PROBE enforce=Permissive` with an `unlabeled_t` root. The serial
log does not carry the live kernel command line, and no step logs the image's
`/etc/selinux/config` mode. The remaining fix is in tuna-os/tacklebox (pseudo
file generation, or a fallback when `mksquashfs -pf` aborts) or in a newer
`squashfs-tools` on the runner; it is not yet decided which.

That run used the `tacklebox` pin `2f57899d6fd5923c494fe7597fcd8dae53b32f57`
([tacklebox#628](https://github.com/tuna-os/tacklebox/pull/628)), which logs the
labelling lines without `--verbose` too. A later run at the same pin, scheduled
`iso-e2e.yml` run
[52343180343](https://github.com/tuna-os/tunaos/actions/runs/52343180343)
(`albacore:gnome`), reports the same `mksquashfs` 4.6.1 abort in its
annotations. Both ran the squash script, so neither was a squashfs cache hit.
With `--verbose` the log also holds the script's source, which quotes each
message. `scripts/check-offline-store-verify.sh` and the `Keep the SELinux build
lines` step skip those source lines (`>>"$PF.report"`).

The browser and Media Writer engine (tacklebox `cmd/purebuild`) does write a
receipt. It names an OCI layout at `/run/initramfs/live/OCI`, which is `/OCI` on
the ISO, and its `LiveOS/<id>.rootfs.sfs` is an EROFS image. For a root with a
receipt, `--iso` mounts the ISO at `/run/initramfs/live` and the store at
`/var/lib/superiso-store`, both read-only, because fisherman refuses a layout or
store on a writable filesystem. These mounts and every EROFS image need root and
loop devices. Without root, a squashfs root is checked without the mounts and the
script says so.
The strict check is **proven** on one real ISO with a receipt: tacklebox
`pure-iso` [run 51270468465](https://github.com/tuna-os/tacklebox/actions/runs/51270468465),
image `tuna-os/yellowfin:niri`, built with `cmd/purebuild`, with this script at
`6a973badf1d845503a17504f0a97499909d36afc`. The job requires
`every embedded blob verified` and fails on "not run". It then changes one byte
in one layer blob and requires fisherman to refuse that blob with a hash
mismatch. The live boot gate passed after it. The job used `--root`:
tacklebox [ci-pure-preflight.sh](https://github.com/tuna-os/tacklebox/blob/d916db7e0773cf03efd49533bdeeef489a2f41b2/scripts/ci-pure-preflight.sh) mounted the ISO, the EROFS root and an
overlay.
`--iso` on a real receipt-carrying ISO with an EROFS live root has also passed:
tacklebox `pure-iso`
[run 51415195951](https://github.com/tuna-os/tacklebox/actions/runs/51415195951),
image `tuna-os/yellowfin:niri`, built with `cmd/purebuild`, with this script at
`1d42754cb972cb986276b8bf63643c5378088344`. The job checks the intact ISO with
`--iso` and fails unless the output says `every embedded blob verified`. It also
rejected a one-byte change in one layer blob with a hash mismatch, but that check
used `--root`, not `--iso`. Still **unproven**: ISOs from the browser build and
other editions.
`--iso FILE` finds every rootfs image under `/LiveOS` with `xorriso` and runs the
`--root` check on each root in it. A group ISO has one `combined.rootfs.sfs` with
a root per desktop in its top-level directories. A squashfs root is unpacked in
full only when it has a receipt; an EROFS root is mounted. `--iso` fails when the
ISO has no rootfs image, when a squashfs rootfs or store image is truncated, or
when an EROFS image cannot be mounted. It runs in `iso-e2e.yml` (before the VM lane), in
`reusable-build-artifacts.yml` (before the boot gate) and in
`live-iso-bootc.yml` (before the artifact upload). An ISO that
fails the preflight is not uploaded by any of them. Tests:
`tests/bats/test-installer-medium.bats` (truncated-blob fixture, no-receipt cases
and small real ISOs for `--iso`) and `tests/test_live_media_preflight_order.py` (step order and
upload condition), plus the pin test
`tests/test_live_media_preflight_pin.py`.
