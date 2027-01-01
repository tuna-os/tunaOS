# Retire path: old installer adapters and their replacements

ADR 0018 retires the ISO, fisherman and bootc-installer path only after the
suite of the image installer meets its exit criteria. This page is the
record for that step. It deletes nothing. Each row names an old part, the part of
`installer-medium/` that replaces it, and what the replacement does not do
yet. [`cells.md`](cells.md) lists the status of every cell.

## Live-session adapters

`live-iso/common/src/customize-live.sh` sources one adapter for each desktop.
The medium replaces each adapter with a frontend directory and the shared
`medium-live-setup`.

| Old adapter | What it does | Replacement | Still missing |
|---|---|---|---|
| `desktop-gnome.sh` | GDM autologin in `/etc/gdm` and `/etc/gdm3`, dock favorites, no suspend, installer in front of the overview | `frontends/gnome/install.sh` (the installer, overview extension, power settings) and `medium-live-setup` (GDM autologin, both paths) | Dock favorites: not ported, the live session shows only the installer. |
| `desktop-gnome.sh` on `tuna` flavors | The same adapter: Tuna Desktop runs gnome-shell behind GDM | `frontends/tuna/install.sh`, which runs the GNOME frontend under the name `tuna` | Four Tuna cells pass all seven stages (`bonito`, `albacore`, `skipjack`, `grouper`). [What we can prove](../../docs/WHAT-WE-CAN-PROVE.md#the-tuna-flavor-on-each-variant) has the rest. The portal check of the apt variants is blocked (`[tuna_rollout]`). |
| `desktop-pantheon.sh` | LightDM autologin, X11 session first | `frontends/pantheon/install.sh` (our installer on Rune and the LightDM hook) | `gurnard:pantheon` passes all seven stages (run 46170085570). The installed system needs a LightDM drop-in with `user-session=pantheon` (tunaOS#5147), because the Pantheon Wayland session ends at once without a GPU. |
| `desktop-kde.sh` | SDDM autologin to Plasma, no screen lock, suspend targets masked | `frontends/kde/install.sh` and `medium-live-setup` (SDDM and Plasma Login autologin, no lock screen, no suspend) | Nothing known. |
| `desktop-cosmic.sh` | greetd autologin to cosmic-session, `cosmic-greeter.service` masked, no lock, no suspend | `frontends/cosmic/install.sh` and its `live-setup` hook (greetd autologin) | Nothing known. |
| `desktop-niri.sh` | greetd autologin (dms-greeter or `niri-session`), no lock, no suspend | `frontends/niri/install.sh` (`spawn-at-startup` line) and its `live-setup` hook (greetd autologin) | Nothing known. |
| `desktop-xfce.sh` | greetd autologin on the Wayland session, LightDM or GDM on X11 bases, installer autostart, no suspend | `frontends/xfce/install.sh` and its `live-setup` hook (LightDM or greetd autologin) | Nothing known. |

The `live-setup` hook of each of these frontends writes the autologin of
its greeter. The helpers are in `frontends/live-greeter.sh` (greetd and
LightDM). `medium-live-setup` writes GDM, SDDM and Plasma Login. A helper
stops the boot setup when it does not know the display manager, because a
guess gives a black screen. The result of each cell on a real boot is in
[What we can prove](../../docs/WHAT-WE-CAN-PROVE.md).

## Installer frontends

| Old frontend | Old backend | Replacement | Still missing |
|---|---|---|---|
| GNOME: `org.bootcinstaller.Installer` (upstream bootc-installer) | Its own disk backend | our installer on Rune (`gnome-rune/`); gnome-setup from `frontends/gnome-setup/` for `tuna`, Snapper and Icefish | `bonito:gnome` passed all seven stages in runs 52941496555, 53021490982 (TPM and Secure Boot) and 53025873113 (an account typed in the installer), all on an older pin, and in run 53081160243 on the pin of today; `marlin:pantheon` did in run 53081162495. Nobody opened the pictures. The gnome-setup patch series is not upstream (`frontends/gnome-setup/upstream-drafts/`). |
| KDE: `org.tunaos.InstallerKde` | fisherman through `recipe.json` | our installer on Rune (`kde-rune/`) | `bonito:kde` (run 53081156311) and `albacore:kde` (run 53081158222) passed all seven stages on the pin of today (USB, a TPM, Secure Boot off, an account typed in the installer, the recovery key opens the disk); nobody opened the pictures. From CD and with Secure Boot on: unproven. |
| COSMIC: `org.tunaos.InstallerCosmic` | fisherman through `recipe.json` | our installer on Rune (`cosmic-rune/`) | `bonito:cosmic` (run 53081166613) passed all seven stages on the pin of today (USB, a TPM, Secure Boot off, an account typed in the installer, the recovery key opens the disk); nobody opened the pictures. From CD and with Secure Boot on: unproven. |
| Niri: `org.tunaos.InstallerNiri` | fisherman through `recipe.json` | our installer on Rune (`niri-rune/`) | `bonito:niri` (run 53081168685) passed all seven stages on the pin of today (USB, a TPM, Secure Boot off, an account typed in the installer, the recovery key opens the disk); nobody opened the pictures. From CD and with Secure Boot on: unproven. |
| XFCE: `org.tunaos.InstallerXfce` | fisherman through `recipe.json` | our installer on Rune (`xfce-rune/`) | `bonito:xfce` (run 53081164519) passed all seven stages on the pin of today (USB, a TPM, Secure Boot off, an account typed in the installer, the recovery key opens the disk); nobody opened the pictures. From CD and with Secure Boot on: unproven. |

## Recipe and backend

| Old part | Replacement | Still missing |
|---|---|---|
| `installer-recipe-backend.sh` called at ISO build time to fill `recipe.json` (`bootloader`, `composeFsBackend`, `filesystem`) | The same script, run by `evidence/scan-images.py` on the published image and by `verify-cell-layout.sh` at build time. `scripts/lib/installer_medium.py` resolves each cell from the result. | Keep the script when `live-iso/` goes: move it to `installer-medium/`. |
| `recipe_payload.py` and the fisherman `recipe.json` | `fishermand` behind four Varlink sockets, started by `fishermand.service`. Its source is `tuna-os/fisherman`. | EL10 soft reboot (#4908, #4909). Unencrypted installs: the daemon supports encrypted installs only. |
| `fetch-installer-bundle.sh` (Flatpak bundle from a release) | `frontends/rune/PIN` (one commit, built with the medium) | Nothing. |
| `/usr/local/bin/fisherman` and its polkit rule in the live root | `daemon/build-fishermand.sh` and `live/usr/share/polkit-1/` | Nothing. |

## Legacy install lanes in CI

Keep-or-retire decision for each workflow that builds the live ISO and tests
it (tunaOS#5966). `live-initramfs.yml` has no row: it builds an ISO only to
publish its initramfs. Nothing is deleted yet: ADR 0018 keeps the ISO path as
the default until the suite meets its exit criteria, and then as a fallback
for two `:stable` promotions. So each lane stays while that ISO exists.
`image-installer.yml` tests the installer medium, not this ISO. Its Sunday
run takes the amd64 grid cells (Monday to Saturday it takes the promoted
cells): plain desktops only, so no `-nvidia`, `-hwe`
or other hardware flavor.

| Lane | Decision | What only this lane covers | Before it can go |
|---|---|---|---|
| `luks-e2e.yml` | **Keep** until the ISO path is removed | Encrypted install from the ISO through the fisherman recipe, on each amd64 graphical image with `build_image` and without `luks_e2e = false`, hardware flavors included. Also: the `allow_btrfs` qualification of a cell, the `visual_journey` input, the `virgl` input, the `checkpoint_strict` screen gate, and the base-desktop timelapse gallery on `pages-assets`. It is the gate of the `install` criterion. | Point the `install` gate in `.github/green-criteria.yml` at `image-installer.yml`. Move or remove the *LUKS E2E* board section (`scripts/gen-matrix-status.py`), its parser in `scripts/matrix_snapshot.py`, the source of the `install` axis in `scripts/matrix_evaluator.py`, and the tests that read this workflow. Change the default of `dead-gate-report.yml`. Test the hardware flavors in the new lane, or record that they stay untested. Move or drop the btrfs qualification, visual journey, virgl, checkpoints and gallery. |
| `post-build-luks-e2e.yml` | **Keep**, and retire with `luks-e2e.yml` (it calls that workflow) | An install test of `marlin:kde` after each Marlin nightly build, and a weekly run of the five Marlin desktops. | The same as `luks-e2e.yml`. |
| `installer-smoke.yml` | **Keep** until the ISO path is removed | It runs by hand only (its schedule is off). On the live ISO of gnome, kde, cosmic, niri and xfce it fails unless the desktop's installer Flatpak runs and reports a window (for cosmic, `first-frame` shows only that frames are drawn). It rejects the RAM, CPU and UEFI refusal windows, and runs the walkthrough with `--strict`. No other ISO lane fails on this for all five. With `require_branded_hostname` it fails on an unbranded proposed hostname (#5533). It publishes the `smoke-<flavor>` pictures ([SCREENSHOT-RELEASE.md](../../docs/SCREENSHOT-RELEASE.md)). It fills the *Installer smoke* board section. | Move the hostname check and the pictures to `image-installer.yml`. Remove the board section, its parser in `scripts/matrix_snapshot.py`, the source of the `iso` axis in `scripts/matrix_evaluator.py`, and the tests that read this workflow. |
| `installer-rune-xfce.yml` | **Temporary**, retire when XFCE has switched (tuna-os/installer#802) | By hand only, publishes nothing. Builds a test ISO of one XFCE cell with the Rune XFCE installer Flatpak, installs through that frontend and boots the installed disk (#6612). Proven for `bonito:xfce` on amd64 only ([run 53070447790](https://github.com/tuna-os/tunaOS/actions/runs/53070447790)): the live ISO booted, the Rune installer (tuna-os/installer `c6a3798fa505a4951668ea61c9c5bc5c6304e12d`) finished the install, and the installed disk booted to the login screen with 17 of 17 install checks passing. Signing in to the XFCE session on the installed disk was not run. The other XFCE cells are not run. The media was a CI test ISO built by `tacklebox build`, with an unpublished Rune Flatpak built in tunaOS CI: it is not evidence for a promotion. `rune_walk.py` removes `/etc/bootc-installer/live-iso-mode` when there is no `media-input.json` receipt, so an install with that marker in place is unproven. | Remove it with `scripts/installer-e2e/rune_walk.py` and the `TUNAOS_INSTALLER_TEST_BUNDLE` override. |
| `installer-screenshots.yml` | **Keep** until the ISO path is removed | Weekly. Drives the installer GUI of `skipjack:gnome` and `skipjack:cosmic` through an install from the ISO, then boots the installed disk (advisory). It publishes the `installer` pictures ([INSTALLER_SCREENSHOTS.md](../../docs/INSTALLER_SCREENSHOTS.md)). | Take those pictures from `image-installer.yml`, and update `scripts/gen-screenshot-gallery.sh` and the pages that show them. |
| `iso-e2e.yml` | **Keep** until the ISO path is removed | A boot test on a pull request that changes the ISO harness, each week, and by dispatch for any variant and flavor. The only run of `scripts/check-offline-store-verify.sh` (#6107). It is the declared gate of the `iso` criterion. | Point the `iso` gate at `image-installer.yml`. Move the offline-store check. Replace the fallback for the ISO column in `scripts/generate-boot-report.py`. Remove or replace the step `Compare with the ISO/fisherman path` of `image-installer.yml`, which downloads `iso-e2e-<variant>-<flavor>` as its baseline. That artifact has no `install-result.json` today, so the step records no baseline. The ADR 0018 criterion "No regression against the ISO path" needs a baseline from another source, such as the `luks-e2e.yml` artifact. |
| `reusable-build-artifacts.yml` | **Keep** until the ISO path is removed | Called by `build-variant.yml` for each cell with `build_iso`, on the weekly ISO day, amd64 and arm64. It builds the ISO from the published image, boot-gates it (hardware profiles with their own marker), signs its checksum, and uploads the boot evidence with an advisory installer walkthrough. | Remove the `build_artifacts_*` jobs of `build-variant.yml`. Give the ISO column of `scripts/generate-boot-report.py` another source. Record that the arm64 and hardware-profile ISOs lose their boot test, or add those cells to `image-installer.yml`. Remove the tests that read this workflow. |
| `live-iso-bootc.yml` | **Keep** until the ISO path is removed | Builds an ISO and runs the media preflight, with no boot, on a pull request that changes `live-iso/**` or `scripts/build-iso-tacklebox.sh`. | Remove it with `live-iso/`, and the tests that read it. |

The image installer already covers the TPM unlock with no passphrase: a lane
with a TPM that asks for one fails. So the quarterly `tpm_autounlock` run of
`luks-e2e.yml` is unique only for the fisherman recipe path.

The `install` and `lifecycle` criteria stay advisory. A maintainer moves them
to blocking through the graduation rule in `.github/green-criteria.yml`.

## What each variant still needs

The generated table gives the status of each cell. This list gives the
reason behind each group that is not `promoted`.

| Variants | State | Needed before promotion |
|---|---|---|
| `yellowfin`, `albacore`, `skipjack` (EL10) | Supported on xfs with GRUB and ostree | The EL10 handoff (#4908, #4909). One green end-to-end run for each desktop. `albacore:gnome`, `albacore:kde`, `albacore:tuna` and `skipjack:tuna` have one. |
| Redfin (RHEL 10) | No row: the variant is not in `tunaos.toml` and its image is local-build only | A matrix entry, then a local `scan-images.py` run or a declared row. xfs by policy. |
| `hummingbird` | The probe gives btrfs under the opt-in (`ID=hummingbird` is treated as Fedora, #6331). `hummingbird:gnome` (`luks-e2e.yml` run 52088127155) and `hummingbird:cosmic` (run 52629199819) default to btrfs; `hummingbird:tuna` stays xfs | `luks-e2e.yml` cannot run `hummingbird:tuna` (`luks_e2e = false`). The image ships no desktop packages of its own. |
| `wahoo` (Fedora ELN) | Stays on xfs. The kernel ships `btrfs.ko` only in `kernel-modules-internal`, which no ELN repo publishes (`luks-e2e.yml` run 52650008374, #6331) | ELN publishing the btrfs module in an installable package. `wahoo` cells cannot join `btrfs_cells` before that. |
| `bonito`, `bonito-rawhide` | Supported; six `bonito` cells promoted (`gnome`, `tuna`, `kde`, `cosmic`, `niri`, `xfce`) | End-to-end runs for the hardware flavors. `bonito:gnome` has no run. `bonito:tuna`, `bonito:cosmic`, `bonito:niri` and `bonito:xfce` have one each. |
| `marlin`, `sailfin`, `guppy` | See `cells.md` | A green end-to-end run. The last end-to-end run of `marlin:tuna` (46211392105) stopped at stage 5: the TPM2 token plugin was missing from the initramfs (#5175). Run 51732845083 rebuilt and promoted the image with the fix, but no end-to-end run on it is recorded. `sailfin:tuna` stops at stage 1 (#5178). `guppy` has no run. |
| `grouper`, `gurnard`, `stingray`, `flounder`, `flounder-sid` (apt) | See `cells.md` | A green end-to-end run. `grouper:tuna`, `gurnard:pantheon` and `flounder:kde` have one. `hummingbird:tuna` stops at stage 5, and `flounder:tuna` has no run. `cells.md` names the flavors with no published image and the flavors that are not built. |
| arm64-only flavors (`gnome-asahi`, `gnome-x13s`) | Evidence read from the arm64 image | An arm64 lane for these cells: `matrix.py --cell` refuses them. An `arm64` dispatch input exists for `marlin:gnome` only (#6221). Its medium build is proven (run 52440686121, 2026-12-29, `publish=false`, without `org.tunaos.compass`, `org.tunaos.decks`, `org.tunaos.tables` and `org.tunaos.letters`, which have no aarch64 build). Its seven e2e stages and the other five marlin desktops are not run. |

## BuildStream variants (other repositories)

Tromsø, Brussels (the repository was `xfce-linux`) and Athens build in their
own repositories with BuildStream. They are `[[sibling_images]]` in
`tunaos.toml`, not matrix variants, so the resolver has no rule for them.
`tunaos.toml` declares the cells `tromso:kde`, `brussels:xfce`, `ohio:tuna`, `snapper:gnome` and `icefish:gnome`;
`xfce-linux:xfce` is a deprecated alias. A sibling publishes `latest` and
`stable`, not one tag per desktop: `installer_tag` in the sibling record
names the tag that the medium reads.

| Repository | Cell | State | What the repository must provide |
|---|---|---|---|
| tuna-os/tromso | `tromso:kde` (ext4, systemd-boot, composefs, `tunaos-key`) | Image `sha256:2b89f634081f` read from `ghcr.io/tuna-os/tromso:latest` on 2026-11-26: kernel 6.19.11, no signed systemd-boot. The later image `sha256:176cf968442c` passed the VM runs in the status table below. | A kernel at 7.4-rc2 or later before the cell can use btrfs. The tunaOS signature on systemd-boot and the kernel, and the files of `/usr/lib/tunaos/secure-boot/` (tuna-os/tromso#516). |
| tuna-os/brussels | `brussels:xfce` (ext4, systemd-boot, composefs, `tunaos-key`) | Image `sha256:9e3a69947bac` read from `ghcr.io/tuna-os/brussels:latest` on 2026-11-29: the same layout, `systemd-bootx64.efi.signed` present, one session (xfwl4), no image user. The build on `main` is green and signed (tuna-os/brussels run 46258987240). `os-release` still says `ID=org.gnome.os`, so the installer says "GNOME OS 50"; a draft pull request in tuna-os/brussels changes it and nobody has built it. VM runs: see the status table below. | Stage 4 without TPM (needs installer#488) and the `os-release` identity of the image. |
| tuna-os/athens | `athens:pantheon` (not declared) | Local-only today. | A public image. Then a declared row; the `pantheon` frontend applies. |
| tuna-os/tunaOS, `snapper/` (in-tree) | `snapper:<desktop>`, all seven (ext4, systemd-boot, composefs, `tunaos-key`) | Snapper is built in this repository (`build-snapper.yml`). It publishes one tag for each desktop. The image has dracut and `/usr/lib/modules`, but its root is a Core base with no package manager, so a `Containerfile.live` layer cannot add the live payload. The image carries it (`live_payload = "image"`). VM runs: see the status table below. Only `snapper:gnome` has any. | An installer run of each other desktop. |
| tuna-os/tunaOS, `icefish/` (in-tree) | `icefish:gnome` (ext4, systemd-boot, composefs, `tunaos-key`, `live_payload = "image"`) | Icefish is a Nix flake, not BuildStream. It publishes and signs one tag for each desktop (`build-icefish.yml`). The `:gnome` image carries fishermand, gnome-setup, the live units and the `medium-sr0` loop attach (`icefish/modules/medium-live.nix`), so the medium adds no layer and skips the probe. nixos-bootc installs ext4, the only root file system in its initrd. The image does not sign systemd-boot or the UKI. | A green 7-stage run on `image-installer.yml` (`publish=false`) for `icefish:gnome`, and a cell for each other desktop when Icefish packages its frontend. |

Each of those repositories can run
`live-iso/common/src/installer-recipe-backend.sh` on its image with
`TUNAOS_INSTALLER_ALLOW_BTRFS=1` to get the three values for its row.

A sibling repository does not copy the build scripts or the harness. Its
workflow calls `.github/workflows/image-installer.yml` of this repository
with `workflow_call`, at a pinned commit. The call names the cell, the same
commit as `tunaos_ref`, and the registry path for the installer image.

The baseline for stage 6 is the digest of the `installer_tag` image. Stage 7
switches to the `candidate` digest of the caller. With no `candidate`, it
switches to a `nightly-YYYYMMDD` tag that is newer than the baseline, or else
to the baseline digest itself (`scripts/installer-e2e/sibling_candidate.py`,
#5378). The installed system boots the medium's own build of the baseline, so
that is a real switch. It never switches to an older nightly: that is a bootc
downgrade, and brussels:xfce stopped in emergency mode after one (run
47394151031).

The cell has `secure_boot = "tunaos-key"`. The step that stages shim and the
key bundle on the medium is in tuna-os/tunaOS#4958. The harness can boot with
Secure Boot on (`secure_boot` input,
[SECURE-BOOT.md](SECURE-BOOT.md#the-e2e-run-with-secure-boot-on)), but it
refuses a `tunaos-key` cell, because CI does not sign the medium for that mode
yet. So a run today proves this cell with Secure Boot off only. Each
`tunaos-key` cell, so each sibling, is unproven with Secure Boot on. Of the
`distro-chain` cells, `flounder:kde` (run 51487071813) and `albacore:gnome`
(run 51590463938) are proven with Secure Boot on, both on 2026-12-24. An agent
opened the pictures, 46 and 56 of them. Real hardware: not run.

### Onboarding checklist

A sibling is complete when all eight lines are true. Each
line needs evidence: a file in this repository, or a run id. A line without
evidence stays open, and the table above says so.

1. **Record.** `[[sibling_images]]` in `tunaos.toml` has the fields `id`,
   `emoji`, `description`, `repo`, `desktops`, `mark` and `availability`. Omit
   `mark` when there is no published logo with a clear license. The
   repository is `tuna-os/<id>`. An in-tree sibling has `path` and no `repo`:
   this repository builds it from the directory `path`, and its `branding`
   row (as a variant's) sets its accent and boot splash. A published image also has `image`
   (`ghcr.io/tuna-os/<id>`), `workflow` and `installer_tag`. When the
   workflow runs on a branch other than `main`, `branch` names it, so the
   README reads the build verdict there. An image with
   one tag for each desktop has `tag_per_desktop` set to true and no
   `installer_tag`. The medium of each cell then reads the tag of that cell.
   A sibling that this repository builds (Snapper) has a `branding` row, as a
   variant does. Its build reads the colours from that row. A BuildStream
   sibling has a `branding` row too. Its repository renders its brand from
   the row with `scripts/branding/render-sibling-branding.py`. An optional
   `name` is the name the image shows, when the name is not the `id` with a
   capital letter (Tromsø).
   An unpublished sibling has `target` and none of those three.
2. **README.** The sibling has one row in "Choose your image" and one row in
   the BuildStream family table. Both rows use the name and the mark of the
   record. The Availability text says what is true. An unpublished sibling
   says that it has no public image. Never write a green mark without a run
   id. The generator fills the build column from the latest conclusive run
   on `main`.
3. **Cell.** `[[installer_medium.cells]]` declares `<id>:<desktop>` with
   `filesystem`, `bootloader`, `backend`, `reason` and `secure_boot`. Run
   `scan-images.py --cell <id>:<desktop>` on the published image, so that
   `evidence/images.json` holds the digest that the layout comes from.
   Run `gen-installer-medium-cells.py` after that.
4. **Secure Boot.** The CI of tunaOS signs systemd-boot with the `tunaos-key`.
   The image carries the files of `/usr/lib/tunaos/secure-boot/`.
   `secure-boot/image/verify-image.sh` passes on the published digest. Record
   the run id of the run that signed it.
5. **Public image.** An anonymous pull of the `installer_tag` image works,
   and the digest has a keyless cosign signature. Only the owner of the
   organization sets the visibility of a package.
6. **Build.** The workflow of the record has a green run on `main`. The README
   row links to it.
7. **Proof.** One dispatch of `image-installer.yml` for the cell, with
   `publish=false`, passes all seven stages from USB and from CD. The security
   module of the image reports `Enforcing`: SELinux on an SELinux image,
   AppArmor on an AppArmor image. `none` also covers loaded complain-only
   AppArmor profiles. Icefish's GNOME flavor ships medium profiles in enforce
   mode. The `gnome` job of Build Icefish run 51032076295 (`main`, 2026-12-22)
   passed the AppArmor enforce-mode gate. The stage 6 record and a full install
   under the profiles are not run. Its other flavors have no medium payload and
   record `none`. Check the `lsm` field to distinguish AppArmor from its
   absence. An image with neither records `none`, and its status row says so.
   A person has opened the pictures of each stage. The run id is
   in the table above. Only then does the cell get `promoted = true` and enter
   the nightly.
8. **Names.** Every file uses the current name. The old name appears only as
   a declared alias. `tests/test_sibling_images_are_reported.py` passes.

### The same standard for every sibling

A sibling meets the same gates as a matrix desktop. The standard for
desktops is in [`DESKTOP-STANDARD.md`](../../docs/program/DESKTOP-STANDARD.md). For a sibling, a
gate with no bootc mechanism has an equivalent. A skipped gate is never
silent: the table below says `unproven` or names the issue.

| Gate | Brussels, Tromsø | Athens |
|---|---|---|
| Stages 1 to 5 (live boot, pages, install, recovery key, first boot) | The same stages, USB and CD, on `image-installer.yml` with the cell `<id>:<desktop>`. A person reads the pictures. | The same, once it has a cell. |
| Stage 6 | `bootc status` names the booted digest. | The update status of the image, such as `updatectl` or `snap changes`. Record it. |
| Stage 7 | Switch to a second published digest, then roll back to the baseline with `bootc rollback`. The caller passes the digest as `candidate`, or the workflow takes the newest other `nightly-YYYYMMDD` tag (#5378). It must differ from the baseline and pull anonymously. The status table records both digests and the run id. When no newer nightly exists, the baseline digest is a valid candidate, because the installed system boots the medium's own build (see `scripts/installer-e2e/sibling_candidate.py`). With no candidate at all, write `todo: needs 2 digests` (#5128). | The real A/B or `snap revert` rollback of the image, or the same `todo`. |
| Signature | An anonymous pull, then `cosign verify` against the workflow identity (#5125). `.github/workflows/verify-sibling-signatures.yml` runs `scripts/verify-sibling-signature.sh` on a schedule and dispatch for `tromso` and `brussels`. Record the run id or the date. | The same once published. |
| Public image | Anonymous pull of `installer_tag` works. Only the owner sets visibility. | Athens: none today (#5129). |
| Security module | Stage 6 records the module and mode in `mac` (#5126). The expected value is `Enforcing` for SELinux or AppArmor. `none` means either no module or loaded complain-only AppArmor profiles; the `lsm` field distinguishes them. Icefish's GNOME flavor ships medium profiles in enforce mode. The `gnome` job of Build Icefish run 51032076295 (`main`, 2026-12-22) passed the AppArmor enforce-mode gate. A full install under the profiles is not run. Other Icefish flavors have no profiles. `tromso:kde`, image-installer run 52193493155: USB records module `selinux`, mode `Disabled`; CD records module `selinux`, mode `Disabled`. The `lsm` list is `capability,landlock,selinux,bpf,ima` on both. Stage 6 passed, but `Disabled` is not `Enforcing`, so this gate is not met for Tromsø. `brussels:xfce` is unproven. Image-installer run 52637888595 failed at live-boot on USB and CD, before stage 6, so no `mac` field was recorded. | The same rule, in the same `mac` field (#5126). Same: no run id yet. |
| Boot gate | The sibling CI boots the image before it publishes `latest` (#5087). | The same (#5129). |
| Screen reader | The image ships one and the setting reaches the installed system (#5127). The harness records `a11y` in the stage evidence: `orca-installed`, `orca-running`, the setting and the first-login marker, with the picture `6-screen-reader`. `tromso:kde`: unproven. In image-installer run 52559969686 both lanes, USB and CD, recorded `a11y` as `status: not run`, `pressed: false`, with no `6-screen-reader` picture, and the job was green: the `a11y` record never changes the verdict. The pinned KDE frontend (tuna-os/installer `f8b89f12`) has no screen reader control. So `orca-installed`, `orca-running`, the setting and the carry-over were not measured. The CD serial log of the installed system shows `orca.service` ("Orca Screen Reader") stopping in the user's manager at the stage 7 reboot, after 6 min 15 s: the image has Orca and the service ran. That does not show that it speaks or that a setting reached the system. The USB serial log has no such line. `brussels:xfce`: unproven. Image-installer run 52637888595 (`main`, 2026-12-29) failed stage 1 (live boot) on USB and CD with `no readiness stamp below $XDG_RUNTIME_DIR` (#6449). It reached no stage 5 or 6, and `a11y` is `not run`. | The same (#5127). |

### Status of each sibling cell

**Boot gate decision for Tromsø and Brussels (#5087).** Maintainer ruling,
2026-12: `build-final` in tuna-os/tromso and tuna-os/brussels pushes a
`:candidate` tag. It boots the tag with `scripts/corral-boot-gate.sh`, the
harness of the Gate job in `reusable-build-image.yml`, and moves `latest` only
when the boot passes. Brussels boots on a hosted KVM runner up to the GNOME OS
session. The xfwl4 session needs a render node, so it runs on the
`tuna-iso-gpu` scale set (QEMU `-device virtio-vga-gl -display
egl-headless,rendernode=/dev/dri/renderD128`). Until that step lands, no gate
boots xfwl4 and the "Boot gate" column below says `No (#5087)`. The workflow
change belongs in the sibling repositories.

`unproven` means that no run on a current image shows the gate. Run ids are
runs of tuna-os/tunaOS, unless the cell says otherwise.

| Cell | Published | Signed | Boot gate | Installer cell | Stages 1 to 7, USB and CD | Owner | Next gate |
|---|---|---|---|---|---|---|---|
| `tromso:kde` | Yes, `ghcr.io/tuna-os/tromso:latest` | Unproven: `tromso` `build-tromso-multirunner.yml` run 48988627668 signed `:latest`; pending `verify-sibling-signatures.yml` run on `main` (#5125) | No (#5087) | Declared, promoted | With a TPM, run 51093343123 (`main` at `6147b77fd855`): stages 1 to 7 pass on USB and CD. Stage 7 switched from the medium's build (baseline `sha256:494e7cb934e0`) to the candidate `sha256:176cf968442c`, then rolled back. Before that, run 50838111534 (baseline `sha256:09f6fde801e7`, the same candidate) passed stage 7 on CD and failed it on USB: the root did not unlock after the switch. Two units raced for the disk. #5795 fixed it: `fishermand` now writes `rd.luks.name=<uuid>=root` (#5927). Security module gate not met (#5126): in image-installer run 52193493155, stage 6 recorded SELinux `Disabled` on USB and CD. Run 52559969686 (`image-installer.yml` on `main`, with a TPM): stages 1 to 7 pass on USB and CD, baseline and booted `sha256:f0859d109c7b`, candidate `sha256:ead38c1f4e60`, the published digest. Screen reader unproven on both lanes (#5127): `a11y` is `not run`, `pressed: false`, because the KDE frontend has no screen reader control. An agent, not a person, opened all 52 pictures of the run (26 per lane). The installer pictures show steps 1 to 3 and 5 to 10 (of 11), and none shows a screen reader control. Steps 4 and 11 have no picture. There is no `6-screen-reader` picture. | SigningBrussels, TromsoOgc | First `verify-sibling-signatures.yml` run on `main`; SELinux `Enforcing` in the stage 6 `mac` field (#5126); a screen reader control in the KDE frontend, then `a11y` `pass` (#5127) |
| `brussels:xfce` | Yes, public `sha256:9e3a69947bac` (XFCE only: one xfwl4 session, no image user) | Yes: brussels run 46258987240 signed it, and cosign verify passed on 2026-11-29 (#5125); pending `verify-sibling-signatures.yml` run on `main` | No (#5087) | Declared, not promoted | With a TPM, run 46285672565, USB and CD: stages 1 to 6 pass, with an XFCE session of the installed user. Run 50446897017 (`image-installer.yml` on `main`, `publish=false`, with a TPM, `boot=both`) passed stages 1 to 7 on USB and CD. Stage 7 is a `bootc switch` to the candidate, then a rollback to the installed build. The candidate came from `scripts/installer-e2e/sibling_candidate.py`: a newer nightly if one exists, else the published baseline digest. The installed system boots the medium's own build, so a switch to the baseline is a real switch. The baseline and candidate digests are in the run's `image-installer-brussels-xfce` artifact (`*-stages.json`). Without a TPM, run 46278794214: stages 1 to 3 pass and stage 4 fails. An earlier run (46229607390) shows `CryptEnroll.PasswordIncorrect`. The fix is installer#488, and it is unmerged. The earlier stage 6 failure came from the harness, which typed the password into the user list of GDM (fixed in #5191). The passes above are history. The later run 52637888595 (`main`, 2026-12-29) failed stage 1 on USB and CD: `no readiness stamp below $XDG_RUNTIME_DIR` (#6449). Its artifact records no image digest. The live XFCE session restarted in a loop with no compositor (#5126). Stages 2 to 7 did not run, so the MAC state is unproven. The launcher fix has no VM run yet. | XfceDesktop | A run of the current image with the fixed launcher: stage 1 (#6449) and the stage 6 `mac` field (#5126), then the screen reader: `a11y` `pass` in stage 5/6 (#5127); stage 4 without TPM, and the installer text ("GNOME OS 50") |
| `ohio:tuna` | Yes, `ghcr.io/tuna-os/ohio:latest` (build-ohio.yml on `testing`) | Yes: build-ohio.yml signs each pushed digest with keyless cosign and the tuna-os key | No | Declared, not promoted | Unproven: no run | IsoToGhcr (tuna-os/ohio#70) | The seven stages on USB and CD (tuna-os/ohio `image-installer.yml`, `publish=false`), then a publish to `ghcr.io/tuna-os/ohio-installer` |
| `athens:pantheon` | No | No | No (#5129) | Not declared | Unproven: no run | PantheonOnboard (tuna-os/athens#12) | An image build and a boot gate (#5129) |
| `snapper:gnome` | Yes, `ghcr.io/tuna-os/snapper:gnome` (publish run 47158474983) | Yes: keyless cosign sign and verify in the same run | Yes, every build (session, `bootc switch` and rollback, live boot with the frontend: run 47234898630) | Declared, not promoted; the image carries the live payload | With a TPM, scheduled run 52116840296: stages 1 to 7 pass on USB and CD, booted `sha256:df77a0e804041b8826d31f04598e118def07f873517754aad645a138b6b85713` (the published digest). Stage 6 recorded AppArmor `Enforcing`. Stage 7 switched to `sha256:c86a0a6ab5c5`, then rolled back. Warning on both: the installed system does not get the live session's X11 layout `af`. In the pictures, the keyboard page preselects Dari (layout `af`), and the account page shows a missing-image icon. Screen reader: not run (#5127). | Snapper (#5317) | A person reads the pictures; the screen reader (#5127); then `promoted = true` |
| `snapper:kde` | Yes, `ghcr.io/tuna-os/snapper:kde`, but no published image carries the installer yet | By the same job as `snapper:gnome` | Yes, every build (session, `bootc switch` and rollback, live boot with the frontend) | Declared, not promoted; the image carries the live payload with the installer on Rune | Not run | Snapper (#5317) | A published image with the installer, then the seven stages on USB and CD (`image-installer.yml`, `publish=false`) |
| `snapper:xfce` | Yes, `ghcr.io/tuna-os/snapper:xfce`, but no published image carries the installer yet | By the same job as `snapper:gnome` | Yes, every build (session, `bootc switch` and rollback, live boot with the frontend) | Declared, not promoted; the image carries the live payload with the installer on Rune | Not run | Snapper (#5317) | A published image with the installer, then the seven stages on USB and CD (`image-installer.yml`, `publish=false`) |
| `snapper:cosmic` | Yes, `ghcr.io/tuna-os/snapper:cosmic`, but no published image carries the installer yet | By the same job as `snapper:gnome` | Yes, every build (session, `bootc switch` and rollback, live boot with the frontend) | Declared, not promoted; the image carries the live payload with the installer on Rune | Not run | Snapper (#5317) | A published image with the installer, then the seven stages on USB and CD (`image-installer.yml`, `publish=false`) |
| `snapper:niri` | Yes, `ghcr.io/tuna-os/snapper:niri`, but no published image carries the installer yet | By the same job as `snapper:gnome` | Yes, every build (session, `bootc switch` and rollback, live boot with the frontend) | Declared, not promoted; the image carries the live payload with the installer on Rune | Not run | Snapper (#5317) | A published image with the installer, then the seven stages on USB and CD (`image-installer.yml`, `publish=false`) |
| `snapper:tuna` | Yes, `ghcr.io/tuna-os/snapper:tuna`, but no published image carries the installer yet | By the same job as `snapper:gnome` | Yes, every build (session, `bootc switch` and rollback, live boot with the frontend) | Declared, not promoted; the image carries the live payload with gnome-setup | Not run | Snapper (#5317) | A published image with the installer, then the seven stages on USB and CD (`image-installer.yml`, `publish=false`) |
| `snapper:pantheon` | Yes, `ghcr.io/tuna-os/snapper:pantheon`, but no published image carries the installer yet | By the same job as `snapper:gnome` | Yes, every build (session, `bootc switch` and rollback, live boot with the frontend) | Declared, not promoted; the image carries the live payload with the installer on Rune | Not run | Snapper (#5317) | A published image with the installer, then the seven stages on USB and CD (`image-installer.yml`, `publish=false`) |
| `icefish:gnome` | Yes, `ghcr.io/tuna-os/icefish:gnome` (`build-icefish.yml` run 48989463059) | Yes (`cosign sign` in `build-icefish.yml`; systemd-boot and UKI are unsigned) | Yes, every build (`published-boot` and `install-boot` in `build-icefish.yml`) | Declared, not promoted; the image carries the live payload | Unproven: run 53092916417 (2027-01-01, USB and CD) built the medium and failed stage 1 on both, because the installer did not start in the live session. The fix needs a new published `:gnome` | Icefish (#5291) | A green seven-stage run on USB and CD (`image-installer.yml`, `publish=false`) |
