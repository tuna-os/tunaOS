# What we can prove

TunaOS tries to make the distribution under a desktop matter as little as possible. That is a claim, and a claim needs evidence.
This page lists what has a run id behind it. It also lists what does not.

Status date: 2026-11-29, except where a note gives a later run date. AI agents ran and read most of these tests. A person decides what we publish.

## How to read this page

The bar is the seven-stage installer test. It runs on the `image-installer.yml` workflow, with a real install in QEMU.

1. Live boot.
2. Installer pages.
3. Install.
4. Recovery key and TPM unlock. The key must also open the disk without the TPM.
5. First-boot setup.
6. Desktop, and `bootc status`.
7. `bootc switch`, then rollback.

A cell counts as proven only when all of these are true:

- All seven stages pass from a USB image and from a CD image.
- A person has read the screenshots. The harness verdict alone is not enough. Early versions of the harness reported a pass on a black screen. They also reported a pass when the installer did not save the recovery key.
- SELinux runs in `Enforcing` mode on the installed system, where the base has SELinux. Run 45751284121 shows the same state in the live session. The run records show it on the installed system.
- The run has a run id of `tuna-os/tunaOS`.

The pictures and stage records are in the program evidence folder, outside this repository. GitHub keeps run artifacts for a limited time only.

### What the runs used

Read this before you trust a row.

- At the status date, `main` still built `fishermand` from `tuna-os/fisherman` at `4968eaae` (`fisherman_ref` in `tunaos.toml` names the pin of today). Since 2026-12-30 the pin is a `tuna-os/fisherman` `dev` commit again. Run 53026017407 used the `dev` pin `34e1104b` and passed, on the seed-migrate lane, not the seven-stage test ([below](#seed-medium-install-through-fishermand)). `wolffish:xfce` run 52987549899 ran on a `main` with that pin and failed stage 3. No passed seven-stage run on this page is recorded with a `dev` pin of 2026-12-30 or later.
  The installer pull requests 495, 517 and 518 wait for the owner, and so does tunaOS#5135, the pin move. The owner must merge the installer pull requests as merge commits. A squash drops the pinned commit.
- Every run after 2026-11-27 in the tables below ran on a temporary branch. The branch held `main`, plus the `fishermand` pin from `tuna-os/installer`, plus the open fixes that the row names.
  A row that names `main` is an exception, for example the Secure Boot runs 51318804315, 51487071813 and 51590463938.
  A dispatch from plain `main` did not reproduce the other results at the status date. Run 46053696855 is an example: `main` failed stage 3 for the sector-size bug that the pin fixes.
- The test branches for KDE and COSMIC also carried a `frontend_ref` change. CI built those frontends from commits that `tuna-os/installer` has not merged. The owner must first unblock its Actions. So those test runs do not prove a published frontend. For KDE, one later run does, on one cell: run 52559969686 (`tromso:kde`, `main`, 2026-12-29) passed all seven stages on USB and CD with the pinned frontend `f8b89f12`. For COSMIC, no run proves a published frontend. (Earlier niri test runs 46185028574 and 46194175531 also used test frontend `5f57eae4`; run 51796566060 on `main` used the pinned frontend `f8b89f12`.)
- Every KDE, COSMIC, Niri, XFCE and Pantheon row below ran the installer of its day: an older Flatpak, or gnome-setup on Pantheon. The medium now shows our installer on Rune on these desktops, and no row has that one yet. [Retire path](../installer-medium/docs/retire-path.md#installer-frontends) names its runs.
- Ten cells carry the status `promoted` in `tunaos.toml`. That means "in the nightly set". It does not mean "proven". The `e2e (bonito:gnome)` job of run 51093343123 (`main`) passed; that cell has no row below yet.
- The nightly schedule of `image-installer.yml` is on since 2026-12-01. Since #5855, Monday to Saturday it tests the promoted cells, and on Sunday all grid cells (`matrix.py --grid`). It never publishes. Promoted cells keep their nightly, so the ADR 0018 count of 14 green nightlies for them is unchanged. Cells that are not promoted get a result weekly instead of daily. ADR 0018 asks for those 14 before it retires the old installer path. We have none yet.

## Desktops

Each row is one cell. `USB` and `CD` are the two boot lanes.

| Cell | Result | Run ids | What it ran on | Not proven |
|---|---|---|---|---|
| `albacore:gnome` (EL10, xfs, GRUB) | 7/7 on USB and CD, with Secure Boot on. `SecureBoot` is 1 in the live and the installed system on both lanes. Stage 7 shows two digests. | 46083821418 (pin `02b22d1a`), 46182189725 (pin `3e5ed00c`, 52 pictures read), 51590463938 (Secure Boot on, 2026-12-24) | Temporary branch with the installer pin. Run 51590463938: `main` (the records name no commit), pin `4d101ccc`, QEMU with OVMF. An agent opened its 56 pictures; no person has. Both rollback pictures show the login screen. | Real hardware: not run. Run 51318804315 (2026-12-23) is history: its USB rollback picture showed only the boot splash. |
| `albacore:kde` (EL10) | 7/7 on USB and CD | 46176146745 (rebuilt image), 46185991965 (pin `3e5ed00c`) | Test frontend `7c35490a`. The image needed the wallpaper fix of #5159, or the desktop was black. | A published KDE frontend on this cell. The progress bar does not move during the copy (#5167). The other EL10 KDE cells have no run. |
| `bonito:kde` (Fedora) | 7 stages on USB and CD | 45836370728 | The older daemon pin `4968eaae`. Test frontend `82fe10ae`. | A run on the newer pins. |
| `bonito:cosmic` | USB 7/7, CD 7/7 | 46200071843 (USB), 46204562342 (CD) | Pin `3e5ed00c`. Test frontend `53b5d0f3`. The screen reader step passed. | A published frontend. The second first-run wizard still shows after the install (#5012, unmerged). |
| `bonito:xfce` | 7/7 on USB and CD | 46215623415 (rebuilt image, pin `a3b8697b`) | The published frontend. | The stage 7 pictures: nobody opened them. The no-TPM lane passed earlier (45904649718, older pin, unmerged frontend). |
| `bonito:niri` | TPM: 7/7 on USB and CD (`code: 0`), TPM unlock passed and the recovery key opens the disk on both lanes, SELinux `Enforcing` in the installed system. Earlier no-TPM USB: 7/7. | 52116840296 (2026-12-27, pinned), 51796566060 (2026-12-25, pinned), 46185028574 (TPM, old test), 46194175531 (no TPM, old test) | Run 52116840296: `main`, `fisherman_ref` `4d101ccc`, `org.tunaos.InstallerNiri` (`pin.env` on `main` then named `f8b89f12`; the artifact records no frontend commit), tested amd64 `sha256:1af2914a8bdf` (offline, `secure_boot: false`, OCR input). Hosted runner with `virgl` over `vgem` (`virtio-vga-gl`, `egl-headless`, `/dev/dri/renderD128`) and OVMF variables in RAM. Stage 7 switched to the published candidate and rolled back. An agent opened all 60 PNGs (30 CD, 30 USB); each has visible content: firmware or GRUB boot, 9 distinct wizard pages (Welcome, Session, Source, Disk, Encryption, Account, Confirm, Installing, Recovery key), boot splash, DMS greeter and Niri desktop. The Keyboard field on the Session page is empty. The Confirm page says filesystem `xfs`, but the installed root is `btrfs` on LUKS on both lanes. | A match with the current promoted image: the run matched when first recorded, but `docs/matrix-provenance.json` now says `digest-mismatch` (promoted amd64 `sha256:b5e7c8b0ba6f`), so `docs/MATRIX-STATUS.md` shows `⬜`. No person has opened the screenshots of run 52116840296. A screenshot of every frontend page: tunaOS#5879 counts 18, and this run captured 9. The counter reads `of 11` on the recovery key page, and no later page (done, reboot) has a screenshot (`done-by: handoff reboot`). The cause of the `xfs`/`btrfs` difference. Secure Boot, `a11y` (`not run`), online install, no-TPM CD lane, and real hardware. |
| `flounder:kde` (Debian 13, ext4, systemd-boot) | 7/7 on USB and CD, with Secure Boot on. `SecureBoot` is 1 in the live and the installed system on both lanes. | 51487071813 (2026-12-24) | Plain `main` at `8d1b4d88c`, pin `4d101ccc`, QEMU with OVMF. An agent opened its 46 pictures; no person has. Three failed units are known (#5976). | Real hardware: not run. With Secure Boot on, only this cell and `albacore:gnome` are proven. AppArmor was in permissive mode. Pin `cff1c01d`: runs 53069414381 and 53121029961 (KDE on Rune; both 2027-01-01) passed 7/7 on both lanes, but nobody opened their pictures, so that pin is unproven. |
| `gurnard:pantheon` (Ubuntu 24.04) | 7/7 on USB and CD | 46170085570 (image of build 46164859591) | Pin `4c1b07b0`, plus tunaOS#5144, which is still open | Plain `main`: without #5144, run 46192996083 leaves stage 5 unverified, and stages 6 and 7 fail. Gala crashed on the disk page in some earlier runs, and not in the last four lanes. |

Cells that this table does not name have no complete run that we can cite.

## Cells built to get their first boot

| Cell | Result | Run ids | What it ran on | Not proven |
|---|---|---|---|---|
| `albacore:gnome-nvidia-hwe` (EL10, fc44 kernel) | Boot and desktop contract proven. | `build-albacore.yml` 52773504100 | A VM; the Gate installs the image to an xfs disk | NVIDIA hardware. An installer run. |
| `yellowfin:gnome-nvidia-hwe` (EL10, fc44 kernel) | Unproven. The cell builds (tunaOS#2518). | None | Not run | Its own Gate boot past `sysroot.mount`. |
| `skipjack:gnome-nvidia-hwe` (EL10, fc44 kernel) | Unproven. The cell builds (tunaOS#2518). | None | Not run | Its own Gate boot past `sysroot.mount`. |

## btrfs root

A btrfs root is the default only for the cells in `tunaos.toml` `[installer] btrfs_cells` (tunaOS#4906).
This is a LUKS end-to-end test, not the seven-stage installer test.

| Cell | Result | Run ids | What it ran on | Not proven |
|---|---|---|---|---|
| `bonito:gnome` (amd64) | Proven: btrfs root on an encrypted disk, passphrase unlock and boot of the installed system. | 51847582671 (2026-12-25) | `main` at `0a4a69e85`, with the btrfs opt-in set. A dev ISO built in the run (modified-canary evidence), not a promoted image. | A promoted image. TPM unlock. arm64. |
| `bonito:kde` (amd64) | Proven: btrfs root on an encrypted disk, passphrase unlock and boot of the installed system. The desktop contract and pixel gate passed. | 51873508697 (2026-12-26) | `main` at `d987152ff`, with the btrfs opt-in set. A dev ISO built in the run (modified-canary evidence), not a promoted image. | A promoted image. TPM unlock. arm64. The installer window and a logged-in desktop on screen: the two required screen checkpoints failed (the live picture shows only the wallpaper, the installed one the clock screen). |
| `bonito:cosmic` (amd64) | Proven: btrfs root on an encrypted disk, passphrase unlock and boot of the installed system. | 51904829051 (2026-12-26) | A `luks-e2e.yml` dispatch on `main` with `allow_btrfs=true`. A dev ISO built in the run, not a promoted image. The run warned of 2 live-image smoke check failures. | A promoted image. TPM unlock. arm64. What is on screen: the pictures were not reviewed. |
| `bonito:xfce` (amd64) | Proven: btrfs root on an encrypted disk, passphrase unlock and boot of the installed system. | 51929141194 (2026-12-26) | A `luks-e2e.yml` dispatch on `main` with `allow_btrfs=true`. A dev ISO built in the run, not a promoted image. The run warned of 2 live-image smoke check failures, and of `mksquashfs` rejecting the SELinux pseudo file (it aborted with `malloc(): corrupted top size`). | A promoted image. TPM unlock. arm64. What is on screen: the pictures were not reviewed. |
| `bonito:niri` (amd64) | Unproven. The run failed with exit 6. Its log and artifact were not read, so the cause and the root filesystem are not confirmed. | 51946887644 (failed) | A `luks-e2e.yml` dispatch with `allow_btrfs=true` on a hosted runner without virgl. | btrfs root, and a drawn niri screen. Run again with `virgl=true`: not run. |
| `hummingbird:gnome` (amd64) | Proven: btrfs root on an encrypted disk, passphrase unlock and boot of the installed system. The installer ran `mkfs.btrfs` and the installed system mounted `/sysroot btrfs`. The desktop contract on the installed system and the pixel gate passed. The build-time desktop contract did not pass: it was waived with 2 unmet requirements. | 52088127155 (2026-12-27) | `main` at `8f4a898fd`, with the btrfs opt-in set. A dev ISO built in the run (modified-canary evidence), not a promoted image. The run waived the build-time desktop contract (`verify-desktop-experience.sh`): `WAIVED: gnome (projectbluefin/bluefin-lts)`, 2 requirements unmet, "this image is NOT a verified gnome desktop". The run also warned of `mksquashfs` rejecting the SELinux pseudo file (it aborted with `malloc(): corrupted top size`). The run had 2 screen checkpoint keyword failures: `live-desktop` (required) and `installed-desktop` (optional). The `installed-session` and `tpm-autounlock` frames were not captured. The live system failed 3 checks (`/usr is read-only`, DNS resolution, network connectivity), the `bootloader-update.service` and `tunaos-branding-contract.service` units and the `boot.bls` branding check. The check for a `systemd-tpm2` token in the LUKS header failed after install; the first boot enrolled one later. | A verified GNOME desktop. A promoted image. TPM unlock. arm64. The installer window and a logged-in desktop on screen: the live picture shows the GNOME overview with no installer window, and the installed one shows the login screen, which lists a `liveuser` account. |
| `hummingbird:cosmic` (amd64) | Proven: btrfs root on an encrypted disk, passphrase unlock and boot of the installed system. The installer ran `mkfs.btrfs` and the installed system mounted `/sysroot btrfs`. The desktop contract on the installed system and the pixel gate passed. | 52629199819 (2026-12-29) | A `luks-e2e.yml` dispatch on `main` at `116b0e37f` with `allow_btrfs=true`. A dev ISO built in the run (modified-canary evidence), not a promoted image. The run warned of 2 live-image smoke check failures, of `mksquashfs` rejecting the SELinux pseudo file (`malloc(): corrupted top size`), of missing packages `cosmic-store` and `cosmic-edit`, and of bootc lint findings. The live boot log shows `/usr is read-only`, DNS resolution and network connectivity as `not ok`, and `bootloader-update.service` failed to start. The host had no virgl: the `live-desktop`, `installed-login` and `installed-desktop` keyword checks did not match and were reported, not enforced. The `installed-session` and `tpm-autounlock` frames were not captured. The check for a `systemd-tpm2` token in the LUKS header failed after install; `fisherman-tpm2-enroll.service` finished on first boot. | A promoted image. TPM unlock. arm64. The installer window and a logged-in desktop on screen: the live picture shows only the wallpaper, and the installed one shows the login screen, which lists a `liveuser` account. |
| `wahoo:gnome` (amd64) | Stays on xfs: btrfs cannot work. The run failed with exit 3. The dev ISO booted, the probe chose btrfs and `mkfs.btrfs` passed on the LUKS device; then `mount -t btrfs` failed with `unknown filesystem type 'btrfs'` and fisherman stopped with `mount_failed`. Nothing was installed. | 52650008374 (2026-12-30, failed) | A `luks-e2e.yml` dispatch on `main` at `31e8ecfe9` with `allow_btrfs=true`. A dev ISO built in the run, not a promoted image. | LUKS unlock and installed boot: not reached. The initrd of an installed btrfs system: not reached, and the image has no btrfs module to put in it. arm64. |

Hummingbird and Wahoo were checked (tunaOS#6331). Hummingbird has btrfs. `hummingbird:gnome` (52088127155) and `hummingbird:cosmic` (52629199819) have a green `luks-e2e.yml` run with `allow_btrfs=true` (rows above). Wahoo cannot use btrfs: its image has no btrfs kernel module. `installer-recipe-backend.sh` now keeps `ID=eln` on xfs, and the installer catalog names xfs for wahoo.

| Base | Kernel in the pinned base image | btrfs in the kernel | btrfs-progs | Initrd |
|---|---|---|---|---|
| `hummingbird` | `7.3.10-200.fc44` (ARK) | `CONFIG_BTRFS_FS=y` (built in; in `modules.builtin`) | `7.3-1.hum1` in `public-hummingbird`; the base image ships no `mkfs.btrfs`, `10-base-packages.sh` installs it | Needs no module |
| `wahoo` | `7.5.0-0.rc0.261221g64d0b2eb8742.60.eln161` | `CONFIG_BTRFS_FS=m`, but no `btrfs.ko` in the pinned `eln-bootc` image: Koji ships it only in `kernel-modules-internal`, which no ELN repo publishes | `7.3-1.eln160` in ELN Extras | Cannot mount btrfs: the module is not in the image |

Runs 52088127155 (`hummingbird:gnome`) and 52629199819 (`hummingbird:cosmic`) each measured `btrfs-progs v7.3` in the dev ISO and an initrd mount of the btrfs root. `luks-e2e.yml` skips `base` and cells with `luks_e2e = false`, so `hummingbird:tuna` cannot be run there and stays xfs. `wahoo:cosmic`, `wahoo:kde` and `wahoo:tuna` use the same base kernel as `wahoo:gnome`; no btrfs run of them is recorded.

Sailfin (openSUSE Tumbleweed, composefs) is not in `btrfs_cells`. A cell enters that list only after a green `luks-e2e.yml` run with `allow_btrfs=true`, and the installer probe keeps a composefs image on ext4 unless its kernel release is 7.3.8 or later in 7.3, or 7.4-rc2 or later, the probe's threshold for fs-verity fix `254e15591ee4` (only 7.4-rc2 when the rows below were read). An older kernel may still carry the fix as a backport, which the probe does not check. `sailfin:gnome` below records a `luks-e2e.yml` run (51981757006); the other rows are read from the scan of 2026-11-25 in `installer-medium/evidence/images.json`, not from a run. Sailfin tracks rolling `opensuse/tumbleweed:latest`, so the kernel of the current image is not measured since that scan, and nothing here says what a `luks-e2e.yml` run now would select for the scan-only rows. `luks-e2e.yml` probes the dev ISO it builds, not the evidence file. `sailfin:tuna` has `luks_e2e = false` in `tunaos.toml`, so `luks-e2e.yml` cannot run it.

| Cell | Result | Run ids | What it was read from | Not proven |
|---|---|---|---|---|
| `sailfin:gnome` (amd64) | Stays on ext4. The `luks-e2e.yml` run with `allow_btrfs=true` passed (`TUNAOS_LUKS_E2E_PASS encrypted=1 passphrase_unlock=1 installed_boot=1`), so it proves the LUKS passphrase path on an ext4 root, not a btrfs root. The installed system booted kernel `7.3.10-1-default`, older than 7.4-rc2, the first release that the installer probe treats as having fs-verity fix `254e15591ee4`. Whether this openSUSE kernel carries the fix as a backport is unproven: the artifact holds no kernel package contents or changelog. The cell stays on ext4 because the installer probe fell back to ext4 on this kernel version. The installer logged `TUNAOS_LUKS_E2E_ROOT_FILESYSTEM ext4` and ran `mkfs.ext4 -F -L root -O verity`; the installed boot mounted `/sysroot ext4 ro,relatime`. | 51981757006 (2026-12-26) | A `luks-e2e.yml` dispatch on `main` at `65928aea8` with `allow_btrfs=true`. A dev ISO built in the run (modified-canary evidence), not a promoted image. The run warned of 1 screen checkpoint failure (`live-desktop`, "screen does not say the keywords"), live-image smoke failures (the logs show `/usr is read-only`, DNS resolution and network connectivity as `not ok`, and the branding check `boot.bls` as failed) and bootc lint findings (not in the artifact). The LUKS header had no `systemd-tpm2` token. | The initrd mounting btrfs on a root: the initrd only loaded the btrfs module (`Btrfs loaded`, `rd.driver.pre=btrfs`) and the root was ext4. `btrfs-progs` in the image: the logs do not show it. A kernel release at the probe's 7.4-rc2 threshold. Whether the kernel has fix `254e15591ee4` as a backport. A promoted image. arm64. |
| `sailfin:kde` (amd64) | Stays on ext4. The scan of 2026-11-25 saw a composefs image with kernel `7.3.5-1-default`, older than 7.4-rc2. Whether it carries fs-verity fix `254e15591ee4` as a backport is unproven: the scan holds no kernel package contents or changelog. The installer probe (`live-iso/common/src/installer-recipe-backend.sh`) gave ext4 for it (`probe.filesystem` is `ext4`). | None. No `luks-e2e.yml` run. | `ghcr.io/tuna-os/sailfin:kde` at digest `sha256:b21a90192237`, read on 2026-11-25. | The kernel of the current image: not measured since 2026-11-25. `btrfs-progs` in the image. The initrd mounting btrfs. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `sailfin:niri` (amd64) | Stays on ext4. The scan of 2026-11-25 saw a composefs image with kernel `7.3.5-1-default`, older than 7.4-rc2. Whether it carries fs-verity fix `254e15591ee4` as a backport is unproven: the scan holds no kernel package contents or changelog. The installer probe (`live-iso/common/src/installer-recipe-backend.sh`) gave ext4 for it (`probe.filesystem` is `ext4`). | None. No `luks-e2e.yml` run. | `ghcr.io/tuna-os/sailfin:niri` at digest `sha256:c83181f01f0d`, read on 2026-11-25. | The kernel of the current image: not measured since 2026-11-25. `btrfs-progs` in the image. The initrd mounting btrfs. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `sailfin:xfce` (amd64) | Stays on ext4. The scan of 2026-11-25 saw a composefs image with kernel `7.3.5-1-default`, older than 7.4-rc2. Whether it carries fs-verity fix `254e15591ee4` as a backport is unproven: the scan holds no kernel package contents or changelog. The installer probe (`live-iso/common/src/installer-recipe-backend.sh`) gave ext4 for it (`probe.filesystem` is `ext4`). | None. No `luks-e2e.yml` run. | `ghcr.io/tuna-os/sailfin:xfce` at digest `sha256:98c437dcb43c`, read on 2026-11-25. | The kernel of the current image: not measured since 2026-11-25. `btrfs-progs` in the image. The initrd mounting btrfs. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `sailfin:cosmic` (amd64) | Stays on ext4. The scan of 2026-11-25 saw a composefs image with kernel `7.3.5-1-default`, older than 7.4-rc2. Whether it carries fs-verity fix `254e15591ee4` as a backport is unproven: the scan holds no kernel package contents or changelog. The installer probe (`live-iso/common/src/installer-recipe-backend.sh`) gave ext4 for it (`probe.filesystem` is `ext4`). | None. No `luks-e2e.yml` run. | `ghcr.io/tuna-os/sailfin:cosmic` at digest `sha256:d3ee0e94a622`, read on 2026-11-25. | The kernel of the current image: not measured since 2026-11-25. `btrfs-progs` in the image. The initrd mounting btrfs. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `sailfin:tuna` (amd64) | Stays on ext4. The scan of 2026-11-25 saw a composefs image with kernel `7.3.5-1-default`, older than 7.4-rc2. Whether it carries fs-verity fix `254e15591ee4` as a backport is unproven: the scan holds no kernel package contents or changelog. The installer probe (`live-iso/common/src/installer-recipe-backend.sh`) gave ext4 for it (`probe.filesystem` is `ext4`). | None. `luks-e2e.yml` cannot run this cell: `luks_e2e = false` in `tunaos.toml`. | `ghcr.io/tuna-os/sailfin:tuna` at digest `sha256:6594a962e182`, read on 2026-11-25. | The kernel of the current image: not measured since 2026-11-25. `btrfs-progs` in the image. The initrd mounting btrfs. A LUKS E2E run: not possible while `luks_e2e = false`. |

Marlin (Arch, composefs) stays on ext4. `luks-e2e.yml` run 51977090826 passed with `allow_btrfs=true`, but the probe chose ext4: `luks-evidence.log` has `TUNAOS_LUKS_E2E_ROOT_FILESYSTEM ext4`, and the boot logs show kernel `7.3.11-arch1-2`. The probe then took 7.4-rc2 or later only. Stable 7.3.8 has fs-verity fix `254e15591ee4` too, and the probe now accepts it, so a new run would choose btrfs: `not run`. A test-only seed medium of `marlin:gnome` has a btrfs root: run 53068571703 (2027-01-01, unmerged tunaOS#6658, USB, TPM, no Secure Boot, without `fishermand`) moved the live system to an encrypted disk, started it with a TPM unlock, and passed a `bootc switch` and a rollback. Run 53076997948 on the same PR passed those and `bootc upgrade` with a rollback. Read from the job logs; the pictures were not opened. A green run alone does not prove btrfs: the workflow asserts encryption, passphrase unlock and boot, not the filesystem.

| Cell | Result | Run ids | What it was read from | Not proven |
|---|---|---|---|---|
| `marlin:kde` (amd64) | Stays on ext4. The probe (`live-iso/common/src/installer-recipe-backend.sh`) chose ext4 because its rule was 7.4-rc2 or later at that time (kernel `7.3.11-arch1-2`). The ext4 root on an encrypted disk was not proven by this run as a btrfs result. | 51977090826 (2026-12-26) | A `luks-e2e.yml` dispatch on `main` with `allow_btrfs=true`; artifact `luks-e2e-marlin-kde`. A dev ISO built in the run, not a promoted image. | btrfs on marlin. The other marlin cells (`gnome`, `xfce`, `pantheon`): not run. A promoted image. TPM unlock. arm64. |

Grouper (Ubuntu 26.04) and stingray (Ubuntu interim) are composefs and stay on ext4 (tunaOS#6328, 2026-12-29). This covers every desktop cell that either variant publishes under a bare tag. Each row was read from the files in the image layers on ghcr.io, without a boot. The installer probe (`live-iso/common/src/installer-recipe-backend.sh`), run on the files it reads from each image, gave `filesystem=ext4` with `TUNAOS_INSTALLER_ALLOW_BTRFS=1`, so a `luks-e2e.yml` run on these images would not test a btrfs root. Ubuntu's changelogs for [`7.0.0-27.27`](https://changelogs.ubuntu.com/changelogs/pool/main/l/linux/linux_7.0.0-27.27/changelog), [`7.0.0-48.48`](https://changelogs.ubuntu.com/changelogs/pool/main/l/linux/linux_7.0.0-48.48/changelog), [`7.0.0-56.56`](https://changelogs.ubuntu.com/changelogs/pool/main/l/linux/linux_7.0.0-56.56/changelog), [`7.3.0-11.12`](https://changelogs.ubuntu.com/changelogs/pool/main/l/linux/linux_7.3.0-11.12/changelog), [`7.3.0-15.15`](https://changelogs.ubuntu.com/changelogs/pool/main/l/linux/linux_7.3.0-15.15/changelog) and [`7.3.0-23.23`](https://changelogs.ubuntu.com/changelogs/pool/main/l/linux/linux_7.3.0-23.23/changelog) do not list fs-verity fix `254e15591ee4` (`btrfs: fix the fsverity callback where unexpected range is verified`). No changelog was found there for the `gnome-asahi` kernel (`linux-asahi-arm-7.3`), so a backport in it is not checked. The kernel source was not inspected for any cell. Each image in the two tables has `usr/sbin/mkfs.btrfs` from `btrfs-progs` (`6.17.1-1build1` on grouper, `7.1-1` on stingray). Each initrd has `btrfs.ko.zst`, the `btrfs` tool and `usr/bin/bash`, with `sh` linked to `bash`, so none is a dash-only initrd (#4818).

When an image kernel carries the fix, run `luks-e2e.yml` on its amd64 cells: `gnome`, `kde`, `cosmic` and `xfce` on both variants, and `grouper:gnome-zfs`. A backport to an older release also needs a probe change, which reads only the release number.

| Cell | Result | Run ids | What it was read from | Not proven |
|---|---|---|---|---|
| `grouper:gnome` (amd64) | Stays on ext4. Composefs, kernel `7.0.0-48-generic`, older than 7.4-rc2; the probe gives ext4. | None | `ghcr.io/tuna-os/grouper:gnome` at index digest `sha256:120237cd67b1`. | A btrfs root boot. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `grouper:kde` (amd64) | Stays on ext4. Composefs, kernel `7.0.0-56-generic`, older than 7.4-rc2; the probe gives ext4. | None | `ghcr.io/tuna-os/grouper:kde` at index digest `sha256:b435fd8beeb4`. | A btrfs root boot. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `grouper:cosmic` (amd64) | Stays on ext4. Composefs, kernel `7.0.0-56-generic`, older than 7.4-rc2; the probe gives ext4. | None | `ghcr.io/tuna-os/grouper:cosmic` at index digest `sha256:af605188c009`. | A btrfs root boot. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. |
| `grouper:xfce` (amd64) | Stays on ext4. Composefs, kernel `7.0.0-56-generic`, older than 7.4-rc2; the probe gives ext4. | None | `ghcr.io/tuna-os/grouper:xfce` at index digest `sha256:fd07fab4e78b`. | A btrfs root boot. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `grouper:gnome-zfs` (amd64) | Stays on ext4. Composefs, kernel `7.0.0-56-generic`, older than 7.4-rc2; the probe gives ext4. | None | `ghcr.io/tuna-os/grouper:gnome-zfs` at index digest `sha256:a775a3c951aa`. | A btrfs root boot. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `grouper:tuna` (amd64) | Stays on ext4. Composefs, kernel `7.0.0-56-generic`, older than 7.4-rc2; the probe gives ext4. | None | `ghcr.io/tuna-os/grouper:tuna` at index digest `sha256:f7b0a4061f5c`. | A btrfs root boot. `luks-e2e.yml` cannot run it (`luks_e2e = false`). |
| `grouper:gnome-asahi` (arm64) | Stays on ext4. Composefs, kernel `7.3.0-1001-asahi-arm`, older than 7.4-rc2; the probe gives ext4. | None | `ghcr.io/tuna-os/grouper:gnome-asahi` at index digest `sha256:0662061e583f`. | A btrfs root boot. `luks-e2e.yml` has no arm64 lane. A backport in this kernel. |

| Cell | Result | Run ids | What it was read from | Not proven |
|---|---|---|---|---|
| `stingray:gnome` (amd64) | Stays on ext4. Composefs, kernel `7.3.0-15-generic`, older than 7.4-rc2; the probe gives ext4. | None | `ghcr.io/tuna-os/stingray:gnome` at index digest `sha256:2c39edc412b4`. | A btrfs root boot. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `stingray:kde` (amd64) | Stays on ext4. Composefs, kernel `7.3.0-15-generic`, older than 7.4-rc2; the probe gives ext4. | None | `ghcr.io/tuna-os/stingray:kde` at index digest `sha256:1a4ab0a1748a`. | A btrfs root boot. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `stingray:cosmic` (amd64) | Stays on ext4. Composefs, kernel `7.3.0-23-generic`, older than 7.4-rc2; the probe gives ext4. | None | `ghcr.io/tuna-os/stingray:cosmic` at index digest `sha256:44fc6661900a`. | A btrfs root boot. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. |
| `stingray:xfce` (amd64) | Stays on ext4. Composefs, kernel `7.3.0-15-generic`, older than 7.4-rc2; the probe gives ext4. | None | `ghcr.io/tuna-os/stingray:xfce` at index digest `sha256:3c76760f0cd0`. | A btrfs root boot. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `stingray:tuna` (amd64) | Stays on ext4. Composefs, kernel `7.3.0-11-generic`, older than 7.4-rc2; the probe gives ext4. | None | `ghcr.io/tuna-os/stingray:tuna` at index digest `sha256:6851052d92ea`. | A btrfs root boot. `luks-e2e.yml` cannot run it (`luks_e2e = false`). |

`grouper:niri` is also still published (amd64, index digest `sha256:da4e1f499454`, created 2026-07-15), although `tunaos.toml` no longer declares it, so `luks-e2e.yml` does not run it. It is composefs with kernel `7.0.0-27-generic`, and the probe gives ext4. It has `mkfs.btrfs` (`btrfs-progs` `6.17.1-1build1`). Unlike the cells above, its initrd is dash-only: `sh` links to `dash` and there is no bash. It has `btrfs.ko.zst` and the `btrfs` tool; whether it mounts a btrfs root is unproven.

The issue also names gurnard. Gurnard was retired on 2026-12-04 (tunaOS#4731), so no gurnard cell is run.

All other cells are unproven for btrfs.

### Seed medium install through fishermand

This is the `btrfs_migrate` lane of `image-installer.yml` (tunaOS#6494), not the seven-stage installer test.

| Cell | Result | Run ids | What it ran on | Not proven |
|---|---|---|---|---|
| `bonito:gnome` (amd64) | Proven: `fishermand` moved the running system to an encrypted disk with no restart (same `boot_id`). After a restart without the medium, with a TPM unlock and no prompt: `tester` is in `wheel` and `unix_chkpwd` takes its password; host name `tunae2e`, `LANG=en_GB.UTF-8` and time zone `Europe/Berlin` are the chosen ones; the file saved in the live session belongs to `tester`; the checks found no `liveuser`. `bootc switch`, `bootc upgrade` and both rollbacks passed. | 53026017407 (2026-12-31; artifact `image-installer-bonito-gnome`, all nine pictures opened by an agent, not by a person) | `main`, `fisherman_ref` `34e1104b`, `-f fishermand_install=true`, USB in QEMU, Secure Boot off. Installed image digest `sha256:c9d42605e2f4`. | A typed passphrase, Secure Boot and CD: not run. An installer frontend on screen: not run (the harness made its calls). A login on the desktop: not run (the pictures after the restarts show the login screen with "Tester"). A promoted image: unproven. |

The same lane passed on tunaOS#6658 (unmerged, 2027-01-01), with at least three copy values between 0 and 100 on the progress bar: through `fishermand` from USB (run 53067832964), and without it from USB (run 53067830906) and as a CD (run 53075434464). Read from the job logs; the pictures were not opened. A CD through `fishermand` is not run: it needs tuna-os/fisherman#623.

### Seed medium removal of the live session, without fishermand

These runs also used the `btrfs_migrate` lane, but not `fishermand`: the
harness drove the migration and made no account (tunaOS#6496).

| Cell | Result | Run ids | What it ran on | Not proven |
|---|---|---|---|---|
| `bonito:kde` (amd64) | Proven: nothing of the live session was left after the restart from the migrated disk; TPM unlock; `bootc switch`, `bootc upgrade` and both rollbacks passed. The `seed-reboot` picture shows a login screen. | 53065574934 (2027-01-01; an agent, not a person, opened the pictures) | USB in QEMU, Secure Boot off. Installed image digest `sha256:373af1a0a89e`. | A login, Secure Boot and CD: not run. The `seed-switch` and `seed-upgrade` pictures are black. |
| `bonito:xfce` (amd64) | As for `bonito:kde`. | 53076325451 (2027-01-01; an agent opened the pictures) | USB in QEMU, Secure Boot off. Installed image digest `sha256:0a59c3745756`. | A login, Secure Boot and CD: not run. |
| `bonito:cosmic` (amd64) | As for `bonito:kde`. | 53084190059 (2027-01-01; an agent opened the pictures) | USB in QEMU, Secure Boot off. Installed image digest `sha256:c312cec85fbb`. | A login, Secure Boot and CD: not run. |
| `bonito:niri` (amd64) | As for `bonito:kde`. | 53091299302 (2027-01-01; an agent opened the pictures) | USB in QEMU, Secure Boot off. Installed image digest `sha256:9e62d590accf`. | A login, Secure Boot and CD: not run. Both rollback pictures are plain grey. |

Pantheon is `not run`: there is no btrfs GRUB Pantheon cell. The Pantheon check
stays open in #6496. #6497 needs only one composefs cell of any desktop, so it
does not cover Pantheon.

### A branded fork, from the config to an update

This is `branded-journey.yml` (tunaOS#3474). [Run the whole journey](FORK-DELIVERY.md#run-the-whole-journey) says what it does. The fork changes `tunaos.toml`, a splash and a wallpaper, and nothing else.

| Cell | Result | Run ids | What it ran on | Not proven |
|---|---|---|---|---|
| Fork of `yellowfin:gnome` (amd64) | 7/7 on USB. The homepage, splash, wallpaper and added package of the fork are right after the install, after `bootc upgrade` and after `bootc rollback`. Images: fork `sha256:87e359fd5568`, update `sha256:60fb032bc15a`. | 53092436936 (2027-01-01; artifact `branded-journey-rpm`; an agent opened the pictures of stages 1, 4, 6 and 7) | tunaOS#6669 at `e368c941`, merged with `main` in CI. QEMU, Secure Boot off, encrypted disk, passphrase typed. | See below the table. The separate visual receipt passed for the splash, wallpaper, About page and greeter, but its login check was `blocked`. |
| Fork of `grouper:gnome` (amd64) | 7/7 on USB, with the same checks. Images: fork `sha256:12d576058d80`, update `sha256:15388244d3f4`. | 53092436936 (artifact `branded-journey-apt`; pictures opened as above) | As above. | See below the table. No visual receipt ran. |

Not proven for either: CD, Secure Boot, a hosted registry, a signature, and a login on the screen after the update (the stage 7 pictures show the greeter). The fork kept the variant ids, so the installer, the greeter and the About page still say Yellowfin or Grouper. A fork with its own `publish_name` and lettermark was not run.

## The Tuna flavor on each variant

Tuna is the TunaOS-branded GNOME. The status per variant, from the runs of 2026-11-28 and 2026-11-29:

| Variant | Result | Run ids | Open problem |
|---|---|---|---|
| `bonito:tuna` | 7/7 on USB and CD | 46189487282 (pin `3e5ed00c`), 46098277835 | None known. |
| `albacore:tuna` | 7/7 on USB and CD | 46202635042 | The language page showed boxes for Chinese and Japanese text. The CJK font fix (#5171) needs a rebuilt image. |
| `skipjack:tuna` | 7/7 on USB and CD | 46213691137 | Same CJK note. |
| `grouper:tuna` | 7/7 on USB and CD | 46233709017 | The run used a fix branch. The live-locale fix (#5185) is on `main`. |
| `marlin:tuna` | Stages 1 to 3 pass. Stage 5 fails on both lanes. | 46211392105 | The installed initramfs had no TPM2 token plugin, so it asked for the passphrase (#5175). The fix (#5180) is on `main`, and run 51732845083 built and promoted a `marlin:tuna` image with it. The later run 51820131911 proves the Tuna greeter under GDM on amd64 (see the boot gate note below). No seven-stage run on that image is recorded here, so stage 5 is unproven for it. |
| `sailfin:tuna` | Stage 1 fails on both lanes | 46237406530 | The live session does not start the installer. Two fixes landed on `main` (#5181, #5184). The live session still shows no installer, and that cause is open (#5178). |
| `hummingbird:tuna` | Stages 1 to 6 pass on USB and CD (stages 4–5 proven by the harness: `tpm-unlock: pass`, `recovery-key-source: atspi`, `recovery-key-opens-the-disk: true`, no passphrase prompt on installed boot; SELinux `Enforcing`). Stage 7 (`switch-rollback`) fails on both lanes. Screenshots not reviewed by a person. | 52116840296 (2026-12-27, digest `sha256:0c52658b0ffaa69f62f7e0ebbf195d140d8e0dc4eb5f584e01f6f71330ec142c`, digest match), 46235546660 (old image) | Stage 7 (`switch-rollback`) still fails on both USB and CD (`bootc switch` fails with `Setting xattrs: fsetxattr(security.selinux): Invalid argument`), and `desktop-status` warned of failed `tunaos-branding-contract.service`. Screenshots have not been opened by a person. Earlier run 46235546660 failed stage 5 (no TPM2 token plugin before #5187) and had `recovery-key-source` `null` because `finish()` in `scripts/installer-e2e/run_e2e.py` calls `unlock_verdict(stage_results, None, None)` when a run stops before stage 6. |
| `yellowfin:tuna`, `flounder:tuna` | No run | None | None measured. |
| `gurnard:tuna`, `stingray:tuna`, `wahoo:tuna`, `flounder:tuna-sid`, `bonito:tuna-rawhide` | No run | None | The published images are older than the fixes. `wahoo` builds are enabled again since 2026-12-24 (#6064), but `wahoo:tuna` stays unproven: no image build after the hold is recorded here. |
| `guppy:tuna` | No image | None | The `:tuna` tag does not exist. |

`marlin:tuna` boot gate, run 51820131911 (2026-12-25, Build Marlin on `main`, commit `4aa4f2b5a`). This is not the seven-stage test, and it does not replace the row above.

- **Proven:** the Gate and Promote jobs passed for the amd64 image. The gate booted `ghcr.io/tuna-os/marlin@sha256:e6547100553f0b3e5dfca05b630baafbca4c49dccd6b7684a5f2befe750d386b` with a CI test layer on top.
- **Proven:** GDM draws the Tuna greeter on that amd64 image. `gdm-greeter-processes.txt` says `TUNAOS_GDM_GREETER=tuna`. It lists session 25 (`Class=greeter User=gdm-greeter State=active`, `gnome-session --session gnome-login`) and two processes of that user: `/usr/bin/tuna-compositor --greeter` and `/usr/bin/tuna-greeter`.
- **Proven:** login, lock and unlock passed. The artifact has `gdm-logged-in.png` and `gdm-unlocked.png`, and `scripts/gdm-login-gate.sh` takes the second only after the session reports it is unlocked. It has no login, lock or unlock failure picture. `gdm-locked.png` shows only "Display output is not active.", so it is not evidence of the lock by itself.
- **Not run:** this gate on arm64.

`gdm-greeter.png` shows the clock `Fri 17:48`, network and power icons, the user `tuna-ci-login`, "Not listed?", the Marlin logo and an accessibility button. `gdm-attempt-1.png` shows the password field for that user. `gdm-logged-in.png` and `gdm-unlocked.png` show the desktop with the Marlin wallpaper. An agent opened these pictures. No person has. They are in the run artifact `boot-gate-marlin-tuna`, which GitHub keeps for 7 days.

A rebuild publishes an image, so the owner approves it.

## Wolffish image evidence

`wolffish:tuna` starts the Tuna login screen under GDM (tunaOS#6260).

`wolffish:tuna` boot gate, run 52765765566 (2026-12-30, Build Wolffish on `main`, commit `55dd91a6f`). This is not the seven-stage installer test. The `wolffish:tuna` row below is from the older run 49616752054, which had GNOME Shell's greeter.

- **Proven:** the Gate and Promote jobs passed for the amd64 image. The gate booted `ghcr.io/tuna-os/wolffish@sha256:1aed4656c1fc06c573b5aa69466a3d9b7e68ee35f1ab9a86526f05d094df868a` with a CI test layer on top.
- **Proven:** GDM draws the Tuna greeter on that amd64 image. `gdm-greeter-processes.txt` says `TUNAOS_GDM_GREETER=tuna`. It lists session c2 (`Class=greeter User=gdm-greeter State=active`, `gnome-session --session gnome-login`) and two processes of that user: `/usr/bin/tuna-compositor --greeter` and `/usr/bin/tuna-greeter`.
- **Proven:** login, lock and unlock passed. The artifact has `gdm-logged-in.png` and `gdm-unlocked.png`, and `scripts/gdm-login-gate.sh` takes the second only after the session reports it is unlocked. It has no login, lock or unlock failure picture. `gdm-locked.png` shows only "Display output is not active.", so it is not evidence of the lock by itself.
- **Not run:** this gate on arm64.

`gdm-greeter.png` shows the clock `Wed 14:32`, network and power icons, the user `tuna-ci-login`, "Not listed?", the Wolffish logo and an accessibility button. `gdm-attempt-1.png` shows the password field for that user. `gdm-logged-in.png` shows the desktop overview. `gdm-unlocked.png` shows the wallpaper with an empty band at the top, with no clock or icons in it. An agent opened these pictures. No person has. They are in the run artifact `boot-gate-wolffish-tuna`, which GitHub keeps for 7 days.

`wolffish:xfce` installer run 52962383785 (`image-installer.yml`, amd64) did **not** pass the install. Stages 1 and 2 passed on USB and CD. Stage 3 failed on both: polkit denied fishermand's `ConfigureTarget` at the Install press, the target disk stayed empty, and the installer showed 0% until the harness stopped. The install and the installed XFCE session are unproven. The artifact records name no image digest. See `docs/ci-troubleshooting/failures/5352-wolffish-xfce-install-stays-at-0-percent-after-polkit-denies.md`.

`wolffish:xfce` installer run 52987549899 (`image-installer.yml` on `main` at `d844f0ea5`, amd64) did **not** pass the install either. Stage 3 failed on USB and CD: polkit denied `ConfigureTarget` again, with liveuser's desktop session of class `greeter`. Userspace had also restarted after the first Install press, and the cause of that restart is unknown. The install and the installed XFCE session are unproven.

`wolffish:xfce` installer run 53036475043 (`image-installer.yml`, amd64) did **not** pass the install. Stage 3 failed on USB and CD: the walk stopped on the account page with empty entries, a harness fault. Before that, the install started twice in each lane, and each time userspace restarted right after fishermand ran `fuser -km /dev/vda`. The cause of that restart is not confirmed. The install and the installed XFCE session are unproven.

`wolffish:gnome` installer run 52801542607 (2026-12-30, `image-installer.yml` on `main`, job success, commit `4c05f95a886e8ab12342f4ff35921c5b5c4e060d`, which GitHub reports as the head of the run; the artifact records name none), amd64. The artifact is `image-installer-wolffish-gnome`.

- **Stages, as the harness recorded them:**

  | Stage | USB | CD |
  |---|---|---|
  | 1. Live boot | pass | pass |
  | 2. Installer pages | pass | pass |
  | 3. Install | pass | pass |
  | 4. Recovery key and TPM unlock | pass; the key opens the disk | pass; the key opens the disk |
  | 5. First-boot setup | pass | pass |
  | 6. Desktop and `bootc status` | pass | pass |
  | 7. `bootc switch`, then rollback | pass | pass |

- **Run conditions:** offline install, `secure_boot: false`, TPM present (`tpm: true`, `tpm-unlock: pass`), `fisherman_ref` `4d101ccc`. Both lanes record `code: 0`, no warnings and no known failures. `a11y` is `not run`. The installed system records SELinux mode `Disabled`, and its LSM list has no `selinux`.
- **The medium was built from `:gnome`, so this run most likely did not test the promoted image.** `installer-medium/build-live-image.sh` builds `FROM` the ref that `resolve-cell-image.sh` prints, `ghcr.io/tuna-os/wolffish:gnome`. The installed system names that ref for the medium's own build, `sha256:0bdb08da6dfb…`. The records do not name the digest of the tag at build time. Read from GHCR on 2026-12-31, `:gnome` is index `sha256:f83eaf9693c6…`, and its amd64 image is `sha256:2ed625daab25…`, created 2026-12-15. The promoted amd64 digest in `docs/matrix-provenance.json` is `sha256:237471cebe32…`, created 2026-12-29. Unless the tag moved back after the run, the medium was built from the 2026-12-15 image.
- **Stage 7 switched to one image that has two index digests.** The baseline that the run was given (field `published`) is the `:gnome-testing` index, `sha256:980aff35758b…`. The candidate is the `:gnome-candidate` index, `sha256:72b3441861f7…`. GHCR shows the same amd64 image in both, `sha256:4c4a07f969b2…`, created 2026-12-30. Stage 7 switched from the medium's own build to that image and rolled back. It is not the promoted digest either.

The artifact has 30 pictures for each lane, with the same names after the `usb-` or `cdrom-` prefix:

| Pictures | What they show |
|---|---|
| `0-boot-01` | A black frame at the start of the boot. |
| `1-live-boot` | The live desktop with the tuna wallpaper. |
| `2-installer-pages`, `2-page-01` to `2-page-03` | Disk selection, Welcome (language), Keyboard Layout, and "Welcome Wolffish" with "Install Now". |
| `3-step-01` to `3-step-04`, `3-progress`, `3-install` | Disk selection, the "Begin Installation?" dialog, the progress bar, and the recovery key page. |
| `4-unlock`, `4-after-key`, `4-done` | The recovery key page before and after the check box, and "Installation Complete!". |
| `5-first-boot-setup`, `5-setup-*`, `5-session` | The wallpaper, then first-boot setup (language, typing, privacy, time zone, user, password, "All done!"), then the GNOME overview with a dock. |
| `6-desktop-status`, `6-desktop` | The GNOME overview, and the desktop with the wallpaper and top bar. |
| `7-switch`, `7-switch-rollback`, `unlock-probe` | The GDM login screen with the user "Tester" and the Wolffish logo. No session. |

No picture shows a broken session. An agent opened these pictures. No person has. Install is therefore **unproven** by a person, and this cell is not proven.

The session pictures of this run are `usb-5-session.png`, `usb-6-desktop-status.png`, `usb-6-desktop.png`, `cdrom-5-session.png`, `cdrom-6-desktop-status.png` and `cdrom-6-desktop.png`, in the artifact `image-installer-wolffish-gnome`. GitHub keeps it for 7 days. A person who reads them can judge only the image that the medium was built from, most likely the 2026-12-15 one. That does not meet tunaOS#5842, which asks for a pass on the promoted digest. That needs a new run on a medium built from the promoted digest, and a person must read the same six files from that run. A plain re-run builds from `:gnome` again, so `:gnome` must point at the promoted digest first.

Other Tuna bases with a published `tuna-desktop` that ships all four of `/usr/bin/tuna-greeter`, `/usr/bin/tuna-x11-frames`, `tuna-greeter.service` and `gnome-login.session.conf`. The package indexes and their file lists were read from GHCR on 2026-12-30. A published package is not a working login screen.

| Base | Published package with the four files | Index on GHCR | Tuna login screen |
|---|---|---|---|
| `marlin:tuna` (Arch) | `1.0.0beta.4-1`, x86_64 and aarch64 | `tunaos-repo/pacman-arch-x86_64` `sha256:00cd9ecc2a3ae96e1bbe64852d723c40d470ec3e613b3f3cdccdc924a6a90d55`, `pacman-arch-aarch64` `sha256:81864b367d97f92fa13679b7592742bdc9dd9c5cefe184799a0c7ca6e3da3ac2` | Proven on amd64 (boot gate run 51820131911 above). |
| `hummingbird:tuna` | `1.0.0~beta.4-1.bfin1`, x86_64 | `tunaos-packages:hummingbird-x86_64` `sha256:2b17863ab1fbbe6eb9b6556d146afe09a320642fd065f6211d73e79621a49a76` | Unproven. The image does not install this package. |
| `hummingbird:tuna` | `1.0.0~beta.4-1.bfin1`, aarch64 | `tunaos-packages:hummingbird-aarch64` `sha256:feea1d1578d2e1cbac29437f9e5c8855fb241b151553fdccf6f28cc1f95b83c1`, and the mirror `tunaos-repo/hummingbird-20251124-aarch64` `sha256:e56a9455a8c6e57d9bf34ad73b56afc70e6e6dce89c6c9fdc7aca7f171a882c9` | Not run. `hummingbird:tuna` is amd64 only. |

`[desktops.tuna.packages.hummingbird]` in `tunaos.toml` pins `tuna-desktop-1.0.0~beta.3-1.bfin1` from the mirror, and the x86_64 mirror stops at beta.3. This change does not move that base.

The other bases do not have such a package in the indexes that `tunaos.toml` names (Fedora, EL10, ELN, Rawhide, openSUSE, Ubuntu, Debian and Gentoo amd64). The newest version there is beta.3, or beta.2 in some aarch64 RPM indexes. The beta.3 packages for EL10, Fedora, ELN, Rawhide, openSUSE (all x86_64), the five DEB indexes and Gentoo amd64 ship none of the four files. `tunaos.toml` pins beta.3 for these bases.

Device firmware is one `linux-firmware` package from the tunaOS recipe in the pinned `wolfi-packages` repository (#5349, #6314); the base stage checks its layout at build time. Wolffish on physical hardware, and so this firmware, is unproven.

The table records image, CI boot-check, installer-test, and signature or promotion evidence. Source for image and CI boot-check status: `docs/matrix-provenance.json` (generated by `scripts/gen-matrix-status.py`). The rows below are a snapshot. After a rebuild, the JSON is right and these rows are stale.

| Cell | Image build | CI boot check | Seven-stage installer test | Signing and promotion |
|---|---|---|---|---|
| `wolffish:tuna` (amd64) | Proven: Build Wolffish run 49616752054 (2026-12-15). It tested `sha256:3823e9a842a7b1614427648e225e38a9cf590b2381f46272531b2039275aa4cf`. | Proven by the harness (same run, digest matches). Proven by a person: the operator read the boot screenshots from that run (#5351, issuecomment-7878834370). | Not run. ISO and qcow2 stay off until #5350 closes. | Proven: the stable tag `wolffish:tuna` is index `sha256:78def03c85536509706d7ae3acb0ab76f39676167a408818c363d8d8f2f2e7e5`, whose one amd64 child is the tested digest. The registry has a cosign signature for both digests. Promote Stable run 50812727994 (2026-12-21) passed with an empty plan, so it promoted nothing new. |
| `wolffish:gnome` (amd64) | Proven: run 52484892588 (2026-12-29). The digest is in `docs/matrix-provenance.json`. | Proven by the harness (same run, digest matches). | Harness pass, 7/7 on USB and CD: run 52801542607 (2026-12-30), see above. The medium was built from the `:gnome` tag, which most likely was not the promoted image. Unproven by a person. | Unproven. |
| `wolffish:niri` (amd64) | Proven: Build Wolffish run 49616777518 (2026-12-15). Desktop contract proven: run 50080025114 (2026-12-17). The digest is in `docs/matrix-provenance.json`. | Not run. | Proven by the harness: image-installer run 50590588339 (2026-12-20). Session proven by a person, on USB and CD: a maintainer read `usb-5-login.png`, `usb-6-desktop-status.png` and `cdrom-6-desktop-status.png` (#5353). | Unproven. Waits on #5353. |
| `wolffish:kde` (amd64) | Proven: Build Wolffish run 49211835474 (2026-12-14). Desktop contract proven: run 50494747404 (2026-12-19). The digest is in `docs/matrix-provenance.json`. | Proven by the harness (run 49211835474, digest matches). Unproven by a person: nobody has read the screenshot. | Not run. No ISO or qcow2 (`build_iso = false`, `build_qcow2 = false` in tunaos.toml). | Unproven. Awaits owner approval. |

## The siblings

The standard for Brussels, Tromsø, Athens, Icefish and Snapper is in [`installer-medium/docs/retire-path.md`](../installer-medium/docs/retire-path.md#the-same-standard-for-every-sibling).

| Image | What we can prove | Run ids | Not proven |
|---|---|---|---|
| Brussels (`brussels:xfce`, XFCE on GNOME OS) | The image `9e3a69947bac` is public, signed and XFCE only. With a TPM, stages 1 to 7 passed on USB and CD in an earlier run (50446897017). The later run 52637888595 failed stage 1 on both. | brussels run 46258987240 (build and signature), tunaOS run 46285672565 (stages 1 to 6), tunaOS run 50446897017 (stages 1 to 7), tunaOS run 52637888595 (`main`, 2026-12-29, stage 1 failed) | Live boot: unproven since run 52637888595, which wrote no readiness stamp on USB or CD (#6449). The screen reader (#5127). Without a TPM, stage 4 fails (installer#488 is unmerged). The boot gate before `latest` is not in place. |
| Tromsø (`tromso:kde`, KDE on BuildStream) | With a TPM, stages 1 to 7 pass on USB and CD for the image `176cf968442c`. That includes a `bootc switch` and a rollback. | tunaOS run 51093343123 (`main`). An earlier run, 50838111534, failed stage 7 on USB; #5795 fixed the cause. tunaOS run 52193493155 (stage 6 `mac` field). tunaOS run 52559969686 (`main`, 2026-12-29, pinned KDE frontend `f8b89f12`, Secure Boot off): stages 1 to 7 pass on USB and CD with a TPM, baseline `sha256:f0859d109c7b`, candidate `sha256:ead38c1f4e60`. | An install without a TPM. A check of the image signature from the registry (#5125). SELinux enforcement: the gate is not met, because stage 6 recorded `Disabled` on USB and CD (#5126). The screen reader: the gate is not met, because run 52559969686 recorded `a11y` as `not run` on USB and CD; the KDE frontend has no screen reader control (#5127). |
| Athens (`athens:pantheon`, Pantheon on GNOME OS) | The BuildStream graph checks. | None | An image. Athens is local-only. |
| Icefish (`icefish:<desktop>`, NixOS as a Nix-built bootc image) | Hosted CI, all six flavors: the published image installs with `bootc install --composefs-backend`, boots in plain QEMU, asks for the first account and shows its greeter. A test build keeps `/home`, `/etc`, users and the machine ID over a cold boot. The `gnome` job of Build Icefish run 51032076295 (`main`, 2026-12-22) passed the AppArmor enforce-mode gate. AppArmor is enabled with profiles loaded, `fishermand` and `gnome-setup` run in enforce mode, disk operations on a loop disk work under the `fishermand` profile, and neither profile has a `DENIED` event. | 46836375423 (tuna-os/icefish#2), tunaOS run 51032076295 (AppArmor gate) | A full install through the frontend under the AppArmor profiles: not run. The `mac` field of a stage 6 `image-installer.yml` run: not run. The niri display: niri does not draw on a virtual GPU without 3D. An installer medium (#5244). Automatic rollback: the composefs backend has none (#5245). |
| Snapper (`snapper:<desktop>`, Ubuntu Core Desktop snaps as a bootc image) | The spike image installs with `bootc install --composefs-backend` and boots. snapd seeds the snaps, and the GNOME and KDE sessions start, with AppArmor in enforce mode. For `snapper:gnome` with a TPM, the installer medium of the published image `df77a0e80404` passes stages 1 to 7 on USB and CD: the installer makes the account, no first-boot wizard runs, and a `bootc switch` and a rollback pass. On a release image of a pull request written with `bootc install`, the first-boot wizard makes an account, that account gets a desktop session, and the desktop has a network tile. | 46966325294 (spike, PR #5336), tunaOS run 52116840296 (`snapper:gnome`, stages 1 to 7), tunaOS run 52939629567 (first-boot wizard) | The signature of `df77a0e80404`. The first-boot wizard of a published release image. A password login after the wizard. `bootc upgrade`. The installer medium, switch and rollback of the other desktops. An install without a TPM. |
| Hybrid installer medium (`yellowfin:gnome`, `albacore:gnome`, `marlin:gnome`, `brussels:xfce`) | In run 50487720334, the CD-ROM and USB lanes passed all seven stages, for two GRUB cells and two systemd-boot cells. The scheduled `image-installer.yml` run on `main` at `d12a9bc6b393` used `BOOT=both`. On `yellowfin:gnome`, booted as a USB disk under QEMU, Ventoy ISO mode reaches the installer page and the `PARTUUID`s resolve. Media written with `bmaptool` and `caligula` do the same. That is a dispatched run on `main` from 2026-12-25. Ventoy GRUB2 mode on `yellowfin:gnome` also reaches the installer page and the `PARTUUID`s resolve. That run was on the head `119735e77` of PR #6290, not on `main`. The medium padded to 2048 bytes boots as a CD: in run 52662493287 on `main`, `yellowfin:gnome` under QEMU (Secure Boot off) passed stages 1 to 6 on the CD-ROM lane. Stage 7 failed in `bootc switch` (`fsetxattr(security.selinux): Invalid argument`), so this run is not a seven-stage pass. Its visual receipt is `failed` (About and greeter). It ran no USB lane. | 50487720334, 52662493287 (CD boot of the padded medium), 51861539515 (Ventoy ISO mode, `bmaptool`, `caligula`), 51895347639 (Ventoy GRUB2 mode, PR head) | `brussels:xfce` live boot: the later run 52637888595 failed stage 1 on the CD-ROM and USB lanes (#6449). Systemd-boot cells have no Ventoy GRUB2 mode path. Ventoy ISO mode on the systemd-boot cells: unproven. That the installer's disk list leaves out the Ventoy disk: unproven. Fedora Media Writer and balenaEtcher: not run. |
| Visual receipt of installed `yellowfin:gnome` (#4103), class `modified-canary` | In qualification run 52942411227, on the CD-ROM and USB lanes, the wallpaper, About (name and mark), greeter, splash, cleanup and image binding were proven. | 52942411227 | Not proof of a shipped image: the medium's live layer was built from the pinned `:gnome-testing` digest. Wallpaper: the harness's test account only. Login from the greeter: not run. Existing-user behaviour: not run. Other variants, desktops and arm64: not run. Details: `docs/INSTALL-PIPELINE-CHECKPOINTS.md`. |

## Everything else that is open

- The progress bar of the installer stays near its first value during the copy (#5167). The fix is installer#518, and no medium has run it.
- COSMIC, niri and Brussels need a render node. The runs above used the hosted GPU path. [IMAGE-INSTALLER.md](IMAGE-INSTALLER.md) describes it.
- The test of the screen reader passed only on COSMIC (run 46200071843) and, in an older run, on XFCE (45826184478). GNOME passes in part. KDE is unproven: run 52559969686 (`tromso:kde`) recorded `status: not run`, `pressed: false` on USB and CD, because the pinned frontend has no screen reader control (#5127). For niri, the cause sits upstream.
- Images that were built before a fix stay broken until the next build. The EL10 KDE cells and the stale Tuna images are the known cases.
- `rpak` and FlatPark: the `rpak` runtime part is proven on one image only (#4115). `rpak-smoke.yml` run 51834603973 on `main` passed on `ghcr.io/tuna-os/yellowfin:gnome-testing`; [FLATPAK-DECLARATIONS.md](FLATPAK-DECLARATIONS.md#runtime-smoke-test) lists what it tested. Limitation: after cleanup, a `--no-pull` redeploy of an extra-data ref failed and left the ref not installed. `image-installer.yml` run 52745536006 (`yellowfin:gnome`, amd64, CD-ROM and USB, offline) FAILED, so it is no evidence for promotion. Stages 1 to 6 (`live-boot`, `installer-pages`, `install`, `unlock`, `first-boot-setup`, `desktop-status`) passed on both media; stage 7 `switch-rollback` failed on both (`fsetxattr(security.selinux): Invalid argument`, #6284), so switch and rollback are unproven. Its live sessions had Flatpak 1.18.4 and the `flathub` and `flatpark` system remotes, but no `rpak` command and no contract file: live ISO contents are unproven. The image on the medium reports commit `2e9eb48`, which predates the `rpak` merge `8dcb27067`. Offline install is proven for that cell, on a medium without `rpak`; a `--no-pull` app redeploy is not covered. GUI stores and automatic updates are unchanged and unproven. arm64 is not run.
- The release step of the standard has no evidence yet. It needs a signed installer image from `main`, a verified signature and a nightly run for each cell.

## Check it yourself

```bash
gh run view 46202635042 -R tuna-os/tunaOS
```

The artifact `image-installer-<cell>` holds the screenshots and the stage records, until GitHub expires it.
To start a new run, dispatch `image-installer.yml` with a cell name and `publish=false`. [IMAGE-INSTALLER.md](IMAGE-INSTALLER.md) has the inputs.
