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

- At the status date, `main` still built `fishermand` from `tuna-os/fisherman` at `4968eaae` (`fisherman_ref` in `tunaos.toml` names the pin of today). GitHub marks that repository `archived`. The newer daemon lives in `tuna-os/installer`.
  The installer pull requests 495, 517 and 518 wait for the owner, and so does tunaOS#5135, the pin move. The owner must merge the installer pull requests as merge commits. A squash drops the pinned commit.
- Every run after 2026-11-27 in the tables below ran on a temporary branch. The branch held `main`, plus the `fishermand` pin from `tuna-os/installer`, plus the open fixes that the row names.
  A row that names `main` is an exception, for example the Secure Boot runs 51318804315, 51487071813 and 51590463938.
  A dispatch from plain `main` did not reproduce the other results at the status date. Run 46053696855 is an example: `main` failed stage 3 for the sector-size bug that the pin fixes.
- The test branches for KDE and COSMIC also carried a `frontend_ref` change. CI built those frontends from commits that `tuna-os/installer` has not merged. The owner must first unblock its Actions. So no run proves a published frontend for those two. (Earlier niri test runs 46185028574 and 46194175531 also used test frontend `5f57eae4`; run 51796566060 on `main` used the pinned frontend `f8b89f12`.)
- Ten cells carry the status `promoted` in `tunaos.toml`. That means "in the nightly set". It does not mean "proven". The `e2e (bonito:gnome)` job of run 51093343123 (`main`) passed; that cell has no row below yet.
- The nightly schedule of `image-installer.yml` is on since 2026-12-01. It tests the grid cells (`matrix.py --grid`) and never publishes. ADR 0018 asks for 14 green nightlies before it retires the old installer path. We have none yet.

## Desktops

Each row is one cell. `USB` and `CD` are the two boot lanes.

| Cell | Result | Run ids | What it ran on | Not proven |
|---|---|---|---|---|
| `albacore:gnome` (EL10, xfs, GRUB) | 7/7 on USB and CD, with Secure Boot on. `SecureBoot` is 1 in the live and the installed system on both lanes. Stage 7 shows two digests. | 46083821418 (pin `02b22d1a`), 46182189725 (pin `3e5ed00c`, 52 pictures read), 51590463938 (Secure Boot on, 2026-12-24) | Temporary branch with the installer pin. Run 51590463938: `main` (the records name no commit), pin `4d101ccc`, QEMU with OVMF. An agent opened its 56 pictures; no person has. Both rollback pictures show the login screen. | Real hardware: not run. Run 51318804315 (2026-12-23) is history: its USB rollback picture showed only the boot splash. |
| `albacore:kde` (EL10) | 7/7 on USB and CD | 46176146745 (rebuilt image), 46185991965 (pin `3e5ed00c`) | Test frontend `7c35490a`. The image needed the wallpaper fix of #5159, or the desktop was black. | A published KDE frontend. The progress bar does not move during the copy (#5167). The other EL10 KDE cells have no run. |
| `bonito:kde` (Fedora) | 7 stages on USB and CD | 45836370728 | The older daemon pin `4968eaae`. Test frontend `82fe10ae`. | A run on the newer pins. |
| `bonito:cosmic` | USB 7/7, CD 7/7 | 46200071843 (USB), 46204562342 (CD) | Pin `3e5ed00c`. Test frontend `53b5d0f3`. The screen reader step passed. | A published frontend. The second first-run wizard still shows after the install (#5012, unmerged). |
| `bonito:xfce` | 7/7 on USB and CD | 46215623415 (rebuilt image, pin `a3b8697b`) | The published frontend. | The stage 7 pictures: nobody opened them. The no-TPM lane passed earlier (45904649718, older pin, unmerged frontend). |
| `bonito:niri` | TPM: 7/7 on USB and CD (`code: 0`), TPM unlock passed and the recovery key opens the disk on both lanes, SELinux `Enforcing` in the installed system. Earlier no-TPM USB: 7/7. | 52116840296 (2026-12-27, pinned), 51796566060 (2026-12-25, pinned), 46185028574 (TPM, old test), 46194175531 (no TPM, old test) | Run 52116840296: `main`, `fisherman_ref` `4d101ccc`, `org.tunaos.InstallerNiri` (`pin.env` on `main` then named `f8b89f12`; the artifact records no frontend commit), tested amd64 `sha256:1af2914a8bdf` (offline, `secure_boot: false`, OCR input). Hosted runner with `virgl` over `vgem` (`virtio-vga-gl`, `egl-headless`, `/dev/dri/renderD128`) and OVMF variables in RAM. Stage 7 switched to the published candidate and rolled back. An agent opened all 60 PNGs (30 CD, 30 USB); each has visible content: firmware or GRUB boot, 9 distinct wizard pages (Welcome, Session, Source, Disk, Encryption, Account, Confirm, Installing, Recovery key), boot splash, DMS greeter and Niri desktop. The Keyboard field on the Session page is empty. The Confirm page says filesystem `xfs`, but the installed root is `btrfs` on LUKS on both lanes. | A match with the current promoted image: the run matched when first recorded, but `docs/matrix-provenance.json` now says `digest-mismatch` (promoted amd64 `sha256:b5e7c8b0ba6f`), so `docs/MATRIX-STATUS.md` shows `⬜`. No person has opened the screenshots of run 52116840296. A screenshot of every frontend page: tunaOS#5879 counts 18, and this run captured 9. The counter reads `of 11` on the recovery key page, and no later page (done, reboot) has a screenshot (`done-by: handoff reboot`). The cause of the `xfs`/`btrfs` difference. Secure Boot, `a11y` (`not run`), online install, no-TPM CD lane, and real hardware. |
| `flounder:kde` (Debian 13, ext4, systemd-boot) | 7/7 on USB and CD, with Secure Boot on. `SecureBoot` is 1 in the live and the installed system on both lanes. | 51487071813 (2026-12-24) | Plain `main` at `8d1b4d88c`, pin `4d101ccc`, QEMU with OVMF. An agent opened its 46 pictures; no person has. Three failed units are known (#5976). | Real hardware: not run. With Secure Boot on, only this cell and `albacore:gnome` are proven. AppArmor was in permissive mode. |
| `gurnard:pantheon` (Ubuntu 24.04) | 7/7 on USB and CD | 46170085570 (image of build 46164859591) | Pin `4c1b07b0`, plus tunaOS#5144, which is still open | Plain `main`: without #5144, run 46192996083 leaves stage 5 unverified, and stages 6 and 7 fail. Gala crashed on the disk page in some earlier runs, and not in the last four lanes. |

Cells that this table does not name have no complete run that we can cite.

## Cells built to get their first boot

| Cell | Result | Run ids | What it ran on | Not proven |
|---|---|---|---|---|
| `albacore:gnome-nvidia-hwe` (EL10, fc44 kernel) | Unproven. The cell builds again (`build_image = true`) as the trial of tunaOS#2518. | None | Not run | The Gate boot past `sysroot.mount`. Until it passes, `yellowfin:gnome-nvidia-hwe` and `skipjack:gnome-nvidia-hwe` stay `build_image: false`. |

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

Hummingbird and Wahoo were checked statically (tunaOS#6331, 2026-12-26). Neither base lacks btrfs. `installer-recipe-backend.sh` used to keep xfs for both, because their `ID_LIKE` has `rhel`; with the opt-in it now treats `ID=hummingbird` and `ID=eln` as Fedora-like. `hummingbird:gnome` has a green `luks-e2e.yml` run with `allow_btrfs=true` (52088127155, row above). `hummingbird:cosmic`, `wahoo:gnome`, `wahoo:cosmic` and `wahoo:kde` have no such run recorded here and stay unproven:

| Base | Kernel in the pinned base image | btrfs in the kernel | btrfs-progs | Initrd |
|---|---|---|---|---|
| `hummingbird` | `7.3.10-200.fc44` (ARK) | `CONFIG_BTRFS_FS=y` (built in; in `modules.builtin`) | `7.3-1.hum1` in `public-hummingbird`; the base image ships no `mkfs.btrfs`, `10-base-packages.sh` installs it | Needs no module |
| `wahoo` | `7.5.0-0.rc0.261221g64d0b2eb8742.60.eln161` | `CONFIG_BTRFS_FS=m`, module in the image | `7.3-1.eln160` in ELN Extras | Built by `Containerfile.el10` in `26-packages-post.sh` (`dracut --no-hostonly`), not `dracut-config.sh`; btrfs in it is unmeasured |

Run 52088127155 measured `btrfs-progs v7.3` in the `hummingbird:gnome` dev ISO and an initrd mount of its btrfs root. Neither is measured for the other cells. `luks-e2e.yml` skips `base` and cells with `luks_e2e = false`, so `hummingbird:tuna` and `wahoo:tuna` cannot be run there and stay xfs. The cells left to run are `hummingbird:cosmic`, `wahoo:gnome`, `wahoo:cosmic` and `wahoo:kde`. Run `gh workflow run luks-e2e.yml --ref main -f variant=<variant> -f flavor=<flavor> -f allow_btrfs=true` one cell at a time, add a row above for each green run, then add the cell to `btrfs_cells`. `installer-medium/docs/cells.md` shows the probe result under the opt-in (btrfs); `btrfs_cells` still gates the default.

Sailfin (openSUSE Tumbleweed, composefs) is not in `btrfs_cells`. A cell enters that list only after a green `luks-e2e.yml` run with `allow_btrfs=true`, and the installer probe keeps a composefs image on ext4 unless its kernel release is 7.4-rc2 or later, the probe's threshold for fs-verity fix `254e15591ee4`. An older kernel may still carry the fix as a backport, which the probe does not check. `sailfin:gnome` below records a `luks-e2e.yml` run (51981757006); the other rows are read from the scan of 2026-11-25 in `installer-medium/evidence/images.json`, not from a run. Sailfin tracks rolling `opensuse/tumbleweed:latest`, so the kernel of the current image is not measured since that scan, and nothing here says what a `luks-e2e.yml` run now would select for the scan-only rows. `luks-e2e.yml` probes the dev ISO it builds, not the evidence file. `sailfin:tuna` has `luks_e2e = false` in `tunaos.toml`, so `luks-e2e.yml` cannot run it.

| Cell | Result | Run ids | What it was read from | Not proven |
|---|---|---|---|---|
| `sailfin:gnome` (amd64) | Stays on ext4. The `luks-e2e.yml` run with `allow_btrfs=true` passed (`TUNAOS_LUKS_E2E_PASS encrypted=1 passphrase_unlock=1 installed_boot=1`), so it proves the LUKS passphrase path on an ext4 root, not a btrfs root. The installed system booted kernel `7.3.10-1-default`, older than 7.4-rc2, the first release that the installer probe treats as having fs-verity fix `254e15591ee4`. Whether this openSUSE kernel carries the fix as a backport is unproven: the artifact holds no kernel package contents or changelog. The cell stays on ext4 because the installer probe fell back to ext4 on this kernel version. The installer logged `TUNAOS_LUKS_E2E_ROOT_FILESYSTEM ext4` and ran `mkfs.ext4 -F -L root -O verity`; the installed boot mounted `/sysroot ext4 ro,relatime`. | 51981757006 (2026-12-26) | A `luks-e2e.yml` dispatch on `main` at `65928aea8` with `allow_btrfs=true`. A dev ISO built in the run (modified-canary evidence), not a promoted image. The run warned of 1 screen checkpoint failure (`live-desktop`, "screen does not say the keywords"), live-image smoke failures (the logs show `/usr is read-only`, DNS resolution and network connectivity as `not ok`, and the branding check `boot.bls` as failed) and bootc lint findings (not in the artifact). The LUKS header had no `systemd-tpm2` token. | The initrd mounting btrfs on a root: the initrd only loaded the btrfs module (`Btrfs loaded`, `rd.driver.pre=btrfs`) and the root was ext4. `btrfs-progs` in the image: the logs do not show it. A kernel release at the probe's 7.4-rc2 threshold. Whether the kernel has fix `254e15591ee4` as a backport. A promoted image. arm64. |
| `sailfin:kde` (amd64) | Stays on ext4. The scan of 2026-11-25 saw a composefs image with kernel `7.3.5-1-default`, older than 7.4-rc2. Whether it carries fs-verity fix `254e15591ee4` as a backport is unproven: the scan holds no kernel package contents or changelog. The installer probe (`live-iso/common/src/installer-recipe-backend.sh`) gave ext4 for it (`probe.filesystem` is `ext4`). | None. No `luks-e2e.yml` run. | `ghcr.io/tuna-os/sailfin:kde` at digest `sha256:b21a90192237`, read on 2026-11-25. | The kernel of the current image: not measured since 2026-11-25. `btrfs-progs` in the image. The initrd mounting btrfs. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `sailfin:niri` (amd64) | Stays on ext4. The scan of 2026-11-25 saw a composefs image with kernel `7.3.5-1-default`, older than 7.4-rc2. Whether it carries fs-verity fix `254e15591ee4` as a backport is unproven: the scan holds no kernel package contents or changelog. The installer probe (`live-iso/common/src/installer-recipe-backend.sh`) gave ext4 for it (`probe.filesystem` is `ext4`). | None. No `luks-e2e.yml` run. | `ghcr.io/tuna-os/sailfin:niri` at digest `sha256:c83181f01f0d`, read on 2026-11-25. | The kernel of the current image: not measured since 2026-11-25. `btrfs-progs` in the image. The initrd mounting btrfs. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `sailfin:xfce` (amd64) | Stays on ext4. The scan of 2026-11-25 saw a composefs image with kernel `7.3.5-1-default`, older than 7.4-rc2. Whether it carries fs-verity fix `254e15591ee4` as a backport is unproven: the scan holds no kernel package contents or changelog. The installer probe (`live-iso/common/src/installer-recipe-backend.sh`) gave ext4 for it (`probe.filesystem` is `ext4`). | None. No `luks-e2e.yml` run. | `ghcr.io/tuna-os/sailfin:xfce` at digest `sha256:98c437dcb43c`, read on 2026-11-25. | The kernel of the current image: not measured since 2026-11-25. `btrfs-progs` in the image. The initrd mounting btrfs. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `sailfin:cosmic` (amd64) | Stays on ext4. The scan of 2026-11-25 saw a composefs image with kernel `7.3.5-1-default`, older than 7.4-rc2. Whether it carries fs-verity fix `254e15591ee4` as a backport is unproven: the scan holds no kernel package contents or changelog. The installer probe (`live-iso/common/src/installer-recipe-backend.sh`) gave ext4 for it (`probe.filesystem` is `ext4`). | None. No `luks-e2e.yml` run. | `ghcr.io/tuna-os/sailfin:cosmic` at digest `sha256:d3ee0e94a622`, read on 2026-11-25. | The kernel of the current image: not measured since 2026-11-25. `btrfs-progs` in the image. The initrd mounting btrfs. A `luks-e2e.yml` run with `allow_btrfs=true`: not run. arm64. |
| `sailfin:tuna` (amd64) | Stays on ext4. The scan of 2026-11-25 saw a composefs image with kernel `7.3.5-1-default`, older than 7.4-rc2. Whether it carries fs-verity fix `254e15591ee4` as a backport is unproven: the scan holds no kernel package contents or changelog. The installer probe (`live-iso/common/src/installer-recipe-backend.sh`) gave ext4 for it (`probe.filesystem` is `ext4`). | None. `luks-e2e.yml` cannot run this cell: `luks_e2e = false` in `tunaos.toml`. | `ghcr.io/tuna-os/sailfin:tuna` at digest `sha256:6594a962e182`, read on 2026-11-25. | The kernel of the current image: not measured since 2026-11-25. `btrfs-progs` in the image. The initrd mounting btrfs. A LUKS E2E run: not possible while `luks_e2e = false`. |

Marlin (Arch, composefs) stays on ext4. `luks-e2e.yml` run 51977090826 passed with `allow_btrfs=true`, but the probe chose ext4: `luks-evidence.log` has `TUNAOS_LUKS_E2E_ROOT_FILESYSTEM ext4`, and the boot logs show kernel `7.3.11-arch1-2`, older than 7.4-rc2, so it lacks fs-verity fix `254e15591ee4`. A green run alone does not prove btrfs: the workflow asserts encryption, passphrase unlock and boot, not the filesystem.

| Cell | Result | Run ids | What it was read from | Not proven |
|---|---|---|---|---|
| `marlin:kde` (amd64) | Stays on ext4. The probe (`live-iso/common/src/installer-recipe-backend.sh`) chose ext4 because the kernel `7.3.11-arch1-2` is older than 7.4-rc2. The ext4 root on an encrypted disk was not proven by this run as a btrfs result. | 51977090826 (2026-12-26) | A `luks-e2e.yml` dispatch on `main` with `allow_btrfs=true`; artifact `luks-e2e-marlin-kde`. A dev ISO built in the run, not a promoted image. | btrfs on marlin. The other marlin cells (`gnome`, `xfce`, `pantheon`): not run. A promoted image. TPM unlock. arm64. |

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

Device firmware is one `linux-firmware` package from the tunaOS recipe in the pinned `wolfi-packages` repository (#5349, #6314); the base stage checks its layout at build time. Wolffish on physical hardware, and so this firmware, is unproven.

The table records image, CI boot-check, installer-test, and signature or promotion evidence. Source for image and CI boot-check status: `docs/matrix-provenance.json` (generated by `scripts/gen-matrix-status.py`). The rows below are a snapshot. After a rebuild, the JSON is right and these rows are stale.

| Cell | Image build | CI boot check | Seven-stage installer test | Signing and promotion |
|---|---|---|---|---|
| `wolffish:tuna` (amd64) | Proven: Build Wolffish run 49616752054 (2026-12-15). The digest is in `docs/matrix-provenance.json`. | Proven by the harness (same run, digest matches). Unproven by a person: nobody has read the screenshot. | Not run. ISO and qcow2 stay off until #5350 closes. | Unproven. Waits for the owner (#5351). |
| `wolffish:niri` (amd64) | Proven: Build Wolffish run 49616777518 (2026-12-15). Desktop contract proven: run 50080025114 (2026-12-17). The digest is in `docs/matrix-provenance.json`. | Not run. | Proven by the harness: image-installer run 50590588339 (2026-12-20). Session proven by a person, on USB and CD: a maintainer read `usb-5-login.png`, `usb-6-desktop-status.png` and `cdrom-6-desktop-status.png` (#5353). | Unproven. Waits for the owner (#5351). |
| `wolffish:kde` (amd64) | Proven: Build Wolffish run 49211835474 (2026-12-14). Desktop contract proven: run 50494747404 (2026-12-19). The digest is in `docs/matrix-provenance.json`. | Proven by the harness (run 49211835474, digest matches). Unproven by a person: nobody has read the screenshot. | Not run. No ISO or qcow2 (`build_iso = false`, `build_qcow2 = false` in tunaos.toml). | Unproven. Awaits owner approval. |

## The siblings

The standard for Brussels, Tromsø, Athens, Icefish and Snapper is in [`installer-medium/docs/retire-path.md`](../installer-medium/docs/retire-path.md#the-same-standard-for-every-sibling).

| Image | What we can prove | Run ids | Not proven |
|---|---|---|---|
| Brussels (`brussels:xfce`, XFCE on GNOME OS) | The image `9e3a69947bac` is public, signed and XFCE only. With a TPM, stages 1 to 7 pass on USB and CD. | brussels run 46258987240 (build and signature), tunaOS run 46285672565 (stages 1 to 6), tunaOS run 50446897017 (stages 1 to 7) | Without a TPM, stage 4 fails (installer#488 is unmerged). The boot gate before `latest` is not in place. |
| Tromsø (`tromso:kde`, KDE on BuildStream) | With a TPM, stages 1 to 7 pass on USB and CD for the image `176cf968442c`. That includes a `bootc switch` and a rollback. | tunaOS run 51093343123 (`main`). An earlier run, 50838111534, failed stage 7 on USB; #5795 fixed the cause. tunaOS run 52193493155 (stage 6 `mac` field). | An install without a TPM. A check of the image signature from the registry (#5125). SELinux enforcement: the gate is not met, because stage 6 recorded `Disabled` on USB and CD (#5126). |
| Athens (`athens:pantheon`, Pantheon on GNOME OS) | The BuildStream graph checks. | None | An image. Athens is local-only. |
| Icefish (`icefish:<desktop>`, NixOS as a Nix-built bootc image) | Hosted CI, all six flavors: the published image installs with `bootc install --composefs-backend`, boots in plain QEMU, asks for the first account and shows its greeter. A test build keeps `/home`, `/etc`, users and the machine ID over a cold boot. The `gnome` job of Build Icefish run 51032076295 (`main`, 2026-12-22) passed the AppArmor enforce-mode gate. AppArmor is enabled with profiles loaded, `fishermand` and `gnome-setup` run in enforce mode, disk operations on a loop disk work under the `fishermand` profile, and neither profile has a `DENIED` event. | 46836375423 (tuna-os/icefish#2), tunaOS run 51032076295 (AppArmor gate) | A full install through the frontend under the AppArmor profiles: not run. The `mac` field of a stage 6 `image-installer.yml` run: not run. The niri display: niri does not draw on a virtual GPU without 3D. An installer medium (#5244). Automatic rollback: the composefs backend has none (#5245). |
| Snapper (`snapper:<desktop>`, Ubuntu Core Desktop snaps as a bootc image) | The spike image installs with `bootc install --composefs-backend` and boots. snapd seeds the snaps, and the GNOME and KDE sessions start, with AppArmor in enforce mode. For `snapper:gnome` with a TPM, the installer medium of the published image `df77a0e80404` passes stages 1 to 7 on USB and CD: the installer makes the account, no first-boot wizard runs, and a `bootc switch` and a rollback pass. | 46966325294 (spike, PR #5336), tunaOS run 52116840296 (`snapper:gnome`, stages 1 to 7) | The signature of `df77a0e80404`. The first-boot wizard of a release image written with `bootc install`. `bootc upgrade`. The installer medium, switch and rollback of the other desktops. An install without a TPM. |
| Hybrid installer medium (`yellowfin:gnome`, `albacore:gnome`, `marlin:gnome`, `brussels:xfce`) | The CD-ROM and USB lanes pass all seven stages, for two GRUB cells and two systemd-boot cells. The scheduled `image-installer.yml` run on `main` at `d12a9bc6b393` used `BOOT=both`. On `yellowfin:gnome`, booted as a USB disk under QEMU, Ventoy ISO mode reaches the installer page and the `PARTUUID`s resolve. Media written with `bmaptool` and `caligula` do the same. That is a dispatched run on `main` from 2026-12-25. Ventoy GRUB2 mode on `yellowfin:gnome` also reaches the installer page and the `PARTUUID`s resolve. That run was on the head `119735e77` of PR #6290, not on `main`. | 50487720334, 51861539515 (Ventoy ISO mode, `bmaptool`, `caligula`), 51895347639 (Ventoy GRUB2 mode, PR head) | Systemd-boot cells have no Ventoy GRUB2 mode path. Ventoy ISO mode on the systemd-boot cells: unproven. A CD-ROM boot of the medium padded to 2048 bytes: unproven. That the installer's disk list leaves out the Ventoy disk: unproven. Fedora Media Writer and balenaEtcher: not run. |

## Everything else that is open

- The progress bar of the installer stays near its first value during the copy (#5167). The fix is installer#518, and no medium has run it.
- COSMIC, niri and Brussels need a render node. The runs above used the hosted GPU path. [IMAGE-INSTALLER.md](IMAGE-INSTALLER.md) describes it.
- The test of the screen reader passed only on COSMIC (run 46200071843) and, in an older run, on XFCE (45826184478). GNOME passes in part. KDE has no record. For niri, the cause sits upstream.
- Images that were built before a fix stay broken until the next build. The EL10 KDE cells and the stale Tuna images are the known cases.
- `rpak` and FlatPark: the `rpak` runtime part is proven on one image only (#4115). `rpak-smoke.yml` run 51834603973 on `main` passed on `ghcr.io/tuna-os/yellowfin:gnome-testing`; [FLATPAK-DECLARATIONS.md](FLATPAK-DECLARATIONS.md#runtime-smoke-test) lists what it tested. Limitation: after cleanup, a `--no-pull` redeploy of an extra-data ref failed and left the ref not installed. `image-installer.yml` run 51865366275 (`yellowfin:gnome`, amd64, CD-ROM and USB, offline) FAILED at stage 7 `switch-rollback` on both media (no greeter after the switch), so it is no evidence for promotion. Its live sessions had Flatpak 1.18.4 and the `flathub` and `flatpark` system remotes, but no `rpak`: live ISO contents are unproven. Its `install` stage passed on both, so offline install is proven for that cell, on a medium without `rpak`; a `--no-pull` app redeploy is not covered. GUI stores and automatic updates are unchanged and unproven. arm64 is not run.
- The release step of the standard has no evidence yet. It needs a signed installer image from `main`, a verified signature and a nightly run for each cell.

## Check it yourself

```bash
gh run view 46202635042 -R tuna-os/tunaOS
```

The artifact `image-installer-<cell>` holds the screenshots and the stage records, until GitHub expires it.
To start a new run, dispatch `image-installer.yml` with a cell name and `publish=false`. [IMAGE-INSTALLER.md](IMAGE-INSTALLER.md) has the inputs.
