# ADR 0018: Image-based installer suite, and conditional retirement of the fisherman recipe path and bootc-installer

- Status: accepted; amended 2026-12-17. The image-based medium is the
  default install path for every supported cell. The ISO and recipe path is
  the fallback for two `:stable` promotions, then retires. See
  [Decision update (2026-12-17)](#decision-update-2026-12-17).
- Date: 2026-11-22 (amended 2026-12-17)
- Approval: the maintainer made the decisions in this ADR on 2026-11-22 and
  asked for this record. The epic records the decisions:
  [#4905](https://github.com/tuna-os/tunaOS/issues/4905).
- Issue: [#4905](https://github.com/tuna-os/tunaOS/issues/4905)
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
2. **Native frontend per desktop.**
   - GNOME and Pantheon use gnome-setup. We share the branch with Utah and
     send patches upstream.
   - KDE, COSMIC, Niri and XFCE keep their native frontends. They become
     full ports, not skins. gnome-setup is the reference for the flow and the
     features. Each frontend follows the design and the conventions of its
     own toolkit.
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
5. **Retire the old path when the suite succeeds.** The
   [decision update of 2026-12-17](#decision-update-2026-12-17) supersedes
   this item. The medium is the default now. The exit criteria are not a
   gate. The old path is the recipe
   pipeline that runs `bootc install to-filesystem`, and upstream
   bootc-installer. Until then, the ISO, the recipe pipeline and
   bootc-installer stay the default. They also stay the only path that a
   required check gates. wootc uses the recipe pipeline, so it stays until
   wootc has moved.

## Decision update (2026-12-17)

- Approval: the maintainer (GitHub `hanthor`) decided this on 2026-12-17.
- What changes:
  1. **The image-based medium is the default install path now**, for every
     supported cell of [`cells.md`](../../installer-medium/docs/cells.md),
     not only the promoted cells. The download pages and the install docs
     offer the medium first.
  2. **The exit criteria below are no longer a gate.** The decision
     overrides them. Each criterion that is still open becomes follow-up
     work on [#4905](https://github.com/tuna-os/tunaOS/issues/4905).
  3. **The ISO and recipe path is the fallback for two `:stable`
     promotions** ([ADR 0016](0016-testing-and-stable-image-rings.md)). It
     stays published, and the docs label it as the fallback. A promotion
     counts when `promote-stable.yml` moves the bare tag of a cell. On
     2026-12-17 `promote-stable.yml` is still a dry run (ADR 0016 phase 2),
     so no promotion has counted yet. When the second promotion lands, steps
     2 and 3 of the [retirement sequence](#retirement-sequence) start, and
     this section records the date.
  4. **CI publishes the medium on a schedule.** The nightly of
     `image-installer.yml` publishes the medium of each cell that passes all
     seven stages. It publishes from the job that built and booted the
     medium, so it publishes the bytes that passed. Each cell has a dated tag
     and an undated tag that moves to the newest qualified digest
     ([IMAGE-INSTALLER.md](../IMAGE-INSTALLER.md#publish)). A cell that fails
     publishes nothing, and its undated tag stays on the last digest that
     passed. A cell with no qualified digest has no medium to download: the
     ISO stays its install path.
- What does not change:
  - the retirement sequence below;
  - wootc keeps the recipe pipeline until wootc moves;
  - `bootc install` runs only in CI.

### Exit criteria on 2026-12-17

"Open" means follow-up work, not a gate.

| Criterion | State on 2026-12-17 |
|---|---|
| CI: 14 consecutive green nightlies | Open. Nightly run 49858859852 (2026-12-16): 71 of 76 grid cells pass, 5 fail at the end-to-end step (`yellowfin:kde`, `yellowfin:niri`, `skipjack:niri`, `tromso:kde`, `snapper:gnome`). No streak of green nightlies exists. |
| ISO: every promoted cell passes from CD and USB | Open for the cells that fail above. The harness boots each medium both ways in each run. |
| Builders | Partly met. `tacklebox write-medium` writes the image ([tacklebox#511](https://github.com/tuna-os/tacklebox/issues/511), closed 2026-12-17). The browser builder ([iso-builder#664](https://github.com/tuna-os/iso-builder/issues/664)) and Media Writer ([iso-builder#665](https://github.com/tuna-os/iso-builder/issues/665)) are open. |
| Flatpaks offline | Open: no run records the offline Flatpak check. |
| No R2 | Met for the medium: it is on ghcr.io only. The ISO path still uses R2 until retirement step 2 ([r2-exit.md](../r2-exit.md)). |
| Frontends pass the screen contract | Open. The KDE, COSMIC and Niri pins need the fixes; the gnome-setup patches are not upstream ([retire-path.md](../../installer-medium/docs/retire-path.md)). |
| No reboot | Open: [#4908](https://github.com/tuna-os/tunaOS/issues/4908), [#4909](https://github.com/tuna-os/tunaOS/issues/4909). |
| Security | Open: the harness has no Secure Boot firmware, so Secure Boot is unproven. |
| No regression against the ISO path | Open: `compare_paths.py` records each run; no summary over the cells exists. |
| Hardware | Open: no real-machine evidence on #4905. |
| Upstream | Open: [systemd/systemd#44968](https://github.com/systemd/systemd/pull/44968) is not merged, so the medium carries the patch. |

## Exit criteria

These were the gate of the original decision. Since 2026-12-17 they are
follow-up work (see above). The suite succeeds when all of these are true at
the same time:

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
- **Frontends.** gnome-setup and each native frontend pass the shared screen
  contract. The contract includes the recovery-key and no-reboot screens.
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
   ([ADR 0016](0016-testing-and-stable-image-rings.md)). The decision update
   did this on 2026-12-17. The fallback window starts then.
2. We remove the ISO and recipe path from CI, the release workflows, the
   docs and the image pins. That includes `live-iso/`, the fisherman bats and
   regression tests, `scripts/iso-e2e.sh`, `scripts/check-installer-fisherman-pins.py`,
   and the `image-versions.yaml` and Renovate entries.
3. We move the four native frontends out of tuna-os/bootc-installer into an
   installer repository that we name at that time. Then we archive
   tuna-os/bootc-installer. fisherman stays, as the daemon. Its recipe
   pipeline goes only after wootc has moved.

## If the suite does not succeed

(Written for the original, gated decision. After the 2026-12-17 update, a
cell whose medium fails keeps the ISO as its install path until it passes.)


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
- ghcr.io storage grows by one signed image per supported cell and ring.
  Retention keeps five dated media for each cell
  ([IMAGE-INSTALLER.md](../IMAGE-INSTALLER.md#publish)). It never deletes the digest of
  the undated tag. That is about 2.7 TB for 133 cells at about 4 GB each.
- The nightly runs about 105 cells: every grid cell, and one half of the
  hardware cells, which alternate by day. The arm64-only cells have no lane
  and no published medium.
- The medium's ESP must hold the live kernel, because a CD boot cannot read
  a separate `/boot`.
