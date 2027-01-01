# ADR 0018: Image-based installer suite, and conditional retirement of the fisherman recipe path and bootc-installer

- Status: accepted. The image-based medium is the default install path. The
  exit criteria below are follow-up work, not a gate.
- Date: 2026-11-22
- Approval: the maintainer made the decisions in this ADR on 2026-11-22 and
  asked for this record. The epic records the decisions:
  [#4905](https://github.com/tuna-os/tunaOS/issues/4905).
- Issue: [#4905](https://github.com/tuna-os/tunaOS/issues/4905)
- Amended: 2026-12-17, on what is the default. See
  [Amendment](#amendment-2026-12-17-the-medium-is-the-default).
- Amended: 2026-12-31, on which frontend each desktop uses. See
  [Amendment](#amendment-2026-12-31-frontends-on-rune).
- Amended: 2026-12-31, on which apps keep the recipe pipeline. See
  [Amendment](#amendment-2026-12-31-escape-hatch-apps-and-the-recipe-pipeline).
- Related: Utah ADR-0001 (image-based installer,
  [projectbluefin/utah#1403](https://github.com/projectbluefin/utah/issues/1403)),
  [projectbluefin/utah#1437](https://github.com/projectbluefin/utah/pull/1437),
  [projectbluefin/dakota#1920](https://github.com/projectbluefin/dakota/pull/1920)

## Context

Today a tunaOS install boots a live ISO and runs a frontend that writes a
`recipe.json`. Then fisherman runs `bootc install` from an OCI image that the
ISO carries. After the install, the machine must reboot.

- There are five frontends.
  - GNOME uses upstream bootc-installer.
  - KDE, COSMIC, Niri and XFCE use separate forks in
    [tuna-os/bootc-installer](https://github.com/tuna-os/bootc-installer),
    written in four languages.
  - [INSTALLER-FRONTENDS.md](../INSTALLER-FRONTENDS.md) calls feature drift
    "the default failure mode".
- fisherman is a backend that only tunaOS maintains. No upstream project
  shares it.
- Project Bluefin's Utah and Dakota now test a different design:
  - The medium is a raw disk image. The user writes it to a USB stick with
    `dd`.
  - [systemd-sysinstall](https://github.com/systemd/systemd) installs it over
    Varlink (`io.systemd.SysInstall`). systemd-repart and systemd-cryptenroll
    do the disk work.
  - GNOME's STF-funded [gnome-setup](https://gitlab.gnome.org/Teams/STF/setup)
    is the GNOME frontend.
  - On btrfs, a seed/migrate step moves the live root onto the target disk,
    and the live session becomes the installed system without a reboot.

## Decision

1. **Adopt the image-based installer suite** for every tunaOS desktop:
   - a hybrid ISO medium. The same file boots as a CD or ISO, and from a USB
     stick that the user writes with `dd`
     ([#4913](https://github.com/tuna-os/tunaOS/issues/4913));
   - a medium-only systemd-sysinstall backend;
   - a prepared OCI image of the installer on ghcr.io. CI builds the medium once,
     boots the exact bytes, then publishes them signed. The browser ISO
     builder, TunaOS Media Writer and `tacklebox` only fetch, verify and
     write it ([tacklebox#511](https://github.com/tuna-os/tacklebox/issues/511),
     [iso-builder#664](https://github.com/tuna-os/iso-builder/issues/664),
     [iso-builder#665](https://github.com/tuna-os/iso-builder/issues/665));
   - a native frontend for each desktop;
   - an install that needs no reboot.

   Sub-issues of [#4905](https://github.com/tuna-os/tunaOS/issues/4905) track
   the work.
2. **Native frontend per desktop** (amended 2026-12-31).
   - GNOME, Pantheon, KDE, COSMIC, Niri and XFCE use the frontends on Rune of
     [tuna-os/installer](https://github.com/tuna-os/installer). One shared core
     holds the pages and the words, and each desktop draws them with its own
     kit. gnome-setup is the model for the flow and the features.
   - Tuna Desktop uses gnome-setup. We share the branch with Utah and send
     patches upstream.
   - All frontends use one backend contract, one mock daemon and one screen
     contract
     ([bootc-installer#442](https://github.com/tuna-os/bootc-installer/issues/442)).
3. **btrfs root on every non-EL base.** EL10 has no btrfs, so it stays on xfs.
   - btrfs bases: the seed/migrate install. The session survives the install.
   - EL10: a block copy, then `systemctl soft-reboot` into the copy. A spike
     must prove this path
     ([#4909](https://github.com/tuna-os/tunaOS/issues/4909)).
4. **Repurpose fisherman as the installer daemon.** It keeps its name and
   its job, which is to change the disk. It gets a Varlink API that
   is compatible with `io.systemd.SysInstall`, so gnome-setup works with no
   change. It adds `io.tunaos.Fisherman` for the native frontends
   ([fisherman#512](https://github.com/tuna-os/fisherman/issues/512)).
5. **Retire the old path when the suite succeeds.** (The
   [amendment of 2026-12-17](#amendment-2026-12-17-the-medium-is-the-default)
   replaces the default and the gate in this item.) The old path is the recipe
   pipeline that runs `bootc install to-filesystem`, and upstream
   bootc-installer. Until then, the ISO, the recipe pipeline and
   bootc-installer stay the default. They also stay the only path that a
   required check gates. The recipe pipeline also stays until both apps in
   [tuna-os/escape-hatch](https://github.com/tuna-os/escape-hatch) have moved
   off it: Windows (formerly wootc) and the Mac bootstrap. The replacement for
   both is to call `bootc install` directly, not `fishermand`
   ([escape-hatch#952](https://github.com/tuna-os/escape-hatch/issues/952)).

## Exit criteria

These were the gate of the first decision. Since the
[amendment of 2026-12-17](#amendment-2026-12-17-the-medium-is-the-default)
they are follow-up work on [#4905](https://github.com/tuna-os/tunaOS/issues/4905).
The suite succeeds when all of these are true at the same time:

- **CI.** The parallel image-installer track
  ([#4910](https://github.com/tuna-os/tunaOS/issues/4910)) passes all seven
  stages for every promoted cell, on 14 consecutive nightly runs:
  1. live boot;
  2. installer pages;
  3. install;
  4. TPM unlock or recovery key;
  5. first-boot setup;
  6. desktop and `bootc status`;
  7. `bootc switch` and rollback.
- **ISO.** Each promoted cell's medium boots as a CD-ROM and as a USB disk.
  All seven stages pass from both.
- **Builders.** The browser builder, Media Writer and `tacklebox` write the
  installer image. The bytes they write hash to the digest that CI qualified.
  `bootc install` runs only in CI.
- **Flatpaks.** Each desktop's medium carries a fixed Flatpak set. The set
  works offline from the live session and after the install.
- **No R2.** Nothing stores or serves the medium in R2. CI keeps evidence as
  GitHub Actions artifacts. The installer image lives on ghcr.io.
- **Frontends.** Each native frontend, and gnome-setup where a cell uses it,
  passes the shared screen contract. The contract includes the recovery-key and no-reboot screens.
- **No reboot.**
  - btrfs cells: a file that the user writes in the live session is still
    there after the install.
  - EL10 cells: the soft reboot reaches the installed login screen, SELinux
    is Enforcing, and no units fail.

  If the soft-reboot spike fails, EL10 keeps a normal reboot. That result
  does not block retirement.
- **Security.**
  - Secure Boot works.
  - The TPM2 PCR 7 unlock needs no prompt.
  - The recovery key unlocks the disk without the TPM.
  - After the install, fs-verity is on for the objects of each composefs cell.
- **No regression against the ISO path** for the same digest:
  - the medium download is not larger;
  - the install is not slower;
  - each stage that passes on the ISO path also passes on the new path.
- **Hardware.** One EL10 cell and one btrfs cell install on real machines.
  The evidence goes on #4905.
- **Upstream.** systemd merges the sysinstall toggles
  ([systemd/systemd#44968](https://github.com/systemd/systemd/pull/44968)),
  or we record that we carry the patch.

## Retirement sequence

1. The new suite becomes the default medium. The ISO and recipe path stays
   available as a fallback for two `:stable` promotions
   ([ADR 0016](0016-testing-and-stable-image-rings.md)). The
   [amendment of 2026-12-17](#amendment-2026-12-17-the-medium-is-the-default) says how to count them.
2. We remove the ISO and recipe path from CI, the release workflows, the
   docs and the image pins. That includes `live-iso/`, the fisherman bats and
   regression tests, `scripts/iso-e2e.sh`, `scripts/check-installer-fisherman-pins.py`,
   and the `image-versions.yaml` and Renovate entries.
3. We move the four native frontends out of tuna-os/bootc-installer into an
   installer repository that we name at that time. Then we archive
   tuna-os/bootc-installer. fisherman stays, as the daemon. Its recipe
   pipeline goes only after both apps in tuna-os/escape-hatch, Windows
   (formerly wootc) and the Mac bootstrap, have moved off it to call
   `bootc install` directly, not `fishermand`
   ([escape-hatch#952](https://github.com/tuna-os/escape-hatch/issues/952)).

## If the suite does not succeed

The suite stays an experimental track. The recipe path and bootc-installer
stay the default. We do not retire anything. The fisherman daemon can still
ship, because it adds a new interface and keeps the old one. We record the failed criteria on #4905 and
update this ADR.

## Alternatives considered

- **gnome-setup on every desktop.** One codebase and no drift. The
  maintainer rejected it, because each desktop must keep its native look.
- **xfs or ext4 on non-EL bases.** This keeps one filesystem everywhere, but
  it removes the seed/migrate install. The maintainer rejected it.
- **Keep fisherman unchanged as the backend.** It would duplicate
  systemd-sysinstall, and only tunaOS would maintain it. Instead, fisherman
  wraps the systemd tools and keeps only what they lack.
- **Let each frontend call systemd-sysinstall.** Each toolkit would repeat
  the tunaOS steps. These are the migrate, the soft reboot and the
  post-install fixups. A single daemon owns these steps instead.

## Consequences

- Three ISO parts keep an `.iso` file:
  - the live ISO pipeline;
  - the browser ISO builder ([ADR 0002](0002-browser-iso-builder.md));
  - the provenance contract for ISO media
    ([ADR 0014](0014-iso-media-provenance-contract.md)).

  Their input changes from the fisherman ISO to the hybrid medium.
- The Varlink sysinstall API starts at systemd 262. Encrypted-root support
  is on systemd main, but not in v262.2. The medium ships its own build from
  main, pinned by commit, until a release has both.
- The browser builds nothing, so it needs no btrfs writer. Memory use drops
  to the size of one chunk.
- Each desktop has a fixed Flatpak set, which CI bakes into the medium. The
  medium takes no per-user customisation. Users add apps from Flathub after
  the install. The suite retires the old customise flow.
- ghcr.io storage grows by one signed image per published cell. Retention
  keeps five dated media for each cell and never deletes the digest of the
  undated tag ([IMAGE-INSTALLER.md](../IMAGE-INSTALLER.md#publish)).
- The medium's ESP must hold the live kernel, because a CD boot cannot read
  a separate `/boot`.

## Amendment, 2026-12-17: the medium is the default

- **The maintainer decided, on 2026-12-17:** the image-based medium is the
  default install path for every supported cell. This overrides the gate of
  decision item 5. Each exit criterion that is still open is follow-up work.
- **The maintainer decided, on 2026-12-22:** TunaOS publishes no ISO and no disk
  image to download. People make install media in Escape Hatch or in the
  browser builder, which write the signed medium from ghcr.io.
- **The fallback** is the old live ISO, which the browser builder makes on the
  user's own computer. It is for a cell that has no published medium. It is not
  a download.
- **Counting the fallback window.** Claude proposed this rule, and the
  maintainer has not ruled on it. `:stable` promotions are per cell, so the
  window is too. It starts when CI publishes the first medium of that cell with
  the installer that this ADR names for its desktop. It ends after two
  promotions of that cell. A cell with no such medium keeps its fallback.
- **Publishing.** The Sunday run of `image-installer.yml` publishes the medium
  of each cell that passes all seven stages from USB and CD, while the
  repository variable `INSTALLER_MEDIUM_PUBLISH` is `true`. The owner sets that
  variable. Without it, only a dispatch that the owner approved publishes.
- **What does not change:** the retirement steps, and the recipe pipeline that
  the apps in tuna-os/escape-hatch still use.

## Amendment, 2026-12-31: frontends on Rune

Decision item 2 first said that GNOME and Pantheon use gnome-setup, and that
KDE, COSMIC, Niri and XFCE keep native frontends.

- **The maintainer decided, on 2026-12-31:** tunaOS GNOME gets our own
  installer on Rune, which drives `fishermand`. It is modelled on gnome-setup,
  with improvements. On the same day the maintainer asked that the other
  frontends follow on Rune, with as much shared code as possible, while each
  still feels native to its desktop.
- **Pantheon** moves to the frontend on Rune too. Claude proposed this while it
  coordinated that work. The maintainer has not ruled on Pantheon media.
- **Tuna Desktop** is not part of this amendment.
- **The maintainer added, the same day:** stop improving the old installers and
  move to the new one.

The medium builds the frontends on Rune for these six desktops from one pin,
`installer-medium/frontends/rune/PIN`. tuna-os/installer has
[its own record of this decision](https://github.com/tuna-os/installer/blob/dev/docs/decisions/rune-frontends.md).

## Amendment, 2026-12-31: escape-hatch apps and the recipe pipeline

Decision item 5 and retirement step 3 first named only wootc, which is now the
Windows app in tuna-os/escape-hatch. The Mac bootstrap image there also installs
through a recipe file, and pins its fisherman revision in
`macos/bootstrap-image/fisherman.rev`. Both apps now hold the recipe pipeline
([#6506](https://github.com/tuna-os/tunaOS/issues/6506)).
