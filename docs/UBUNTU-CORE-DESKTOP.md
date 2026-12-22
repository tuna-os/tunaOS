# Ubuntu Core Desktop as a TunaOS variant

Status: investigation with one boot test. Read on 2026-11-26.
Issue: [#4930](https://github.com/tuna-os/tunaOS/issues/4930).
Source: [canonical/ubuntu-core-desktop](https://github.com/canonical/ubuntu-core-desktop)
at commit `7a1e8b2b`.

## Answer

- Ubuntu Core Desktop is not a base for the TunaOS OCI pipeline.
- It is a separate kind of system, and it works today. It can be a variant of
  its own, built and tested with the practices in this document.

## What was tested

The `gnome-latest` release of Canonical's repository is a raw disk image.

| Item | Value |
| :--- | :--- |
| Download | `ubuntu-core-desktop-gnome.img.zst`, 1994 MiB |
| SHA-256 | `a1cb05479dfc55c91293314b0024149423f45dfc46f8c7cf7f169e7dd0d4af7c`, checked against the published `SHA256SUMS` |
| Built | 2026-11-26 18:38 UTC, commit `7a1e8b2b`, snap versions in `manifest.txt` |
| Test machine | QEMU 8.2.2 with KVM, OVMF, 4 vCPU, 4 GiB, no network forward |
| Result | The image reached the GNOME first-boot wizard ("Welcome to Ubuntu", 11 steps) in about 3 minutes |
| Kernel | `7.0.0-44-generic`; the log shows the Canonical Secure Boot signing key |

Evidence: a screenshot of the wizard and the serial log, kept in the
program evidence folder (`evidence/ucd-gnome-latest`).
The test did not run the wizard, did not run `snap refresh`, and did not
run a rollback.

## Where it stands (2026-11-29)

- The README has a row for Ubuntu Core Desktop, a disk-image variant with
  GNOME and KDE. The record is `[[disk_images]]` in `tunaos.toml`.
- TunaOS CI builds the image from Canonical's upstream at a pinned commit. It
  boots a throwaway copy twice, and the gate waits for the session process.
  The workflow is `ubuntu-core-desktop-image.yml`, and a person starts it.
  GNOME and KDE passed (runs 45935173447 and 45935184347).
- The owner decided to publish (option C below, 2026-12-02, #5130).
  `ubuntu-core-desktop-publish.yml` takes a passed, gated build run and pushes
  its image to `ghcr.io/tuna-os/ubuntu-core-desktop:<desktop>` as an OCI
  artifact. cosign signs the digest. The build workflow still publishes
  nothing. There is no Snap Store upload.
- No installer medium exists for it, and the TunaOS installer does not install
  it. A TunaOS brand and installer are stage 3, and nobody started them.
- Not proven: the first-boot wizard of the image that we keep, `snap refresh`
  and rollback. See [What we can prove](WHAT-WE-CAN-PROVE.md).

## Why it is not an OCI base

| | TunaOS (`Containerfile.ubuntu`) | Ubuntu Core Desktop |
| :--- | :--- | :--- |
| Unit of build | OCI image, `FROM ubuntu:<release>` | Signed model assertion plus snaps |
| Packages | `apt` | Snaps: base, gadget, kernel, `snapd`, session |
| Image tool | `podman build`, then `bootc` | `ubuntu-image` writes `pc.img` |
| Updates | `bootc upgrade` from a registry | `snapd` refreshes from the Snap Store |
| Boot chain | systemd-boot and composefs | Ubuntu Core initramfs and its own run mode |

- Ubuntu Core has no OCI base image, so a `FROM` line has nothing to name.
- Our variants install deb packages. On Core every payload is a snap.
- Both systems own `/usr`, the boot chain and the update path. A hybrid would
  make them fight over each.

## What changed since the first investigation

The first version of this document (PR #4999) said that the Canonical build
chain does not work. That is wrong today.

- The workflow `build-image.yaml` assembles an image from the release snaps of
  thirteen repositories. It then builds a second, throwaway image with a gate
  account, boots it, and fails the run unless `gnome-shell` runs. Only then
  does it publish.
- Canonical publishes `gnome-latest`, `kde-latest` and `gnome-arm64-latest`
  releases, dated 20261126.
- The image has no preset user or password. The first-boot wizard makes the
  account.
- The model has `grade: dangerous`. A local `test` key signs it, and the
  public account key is in `ci/`. A `dangerous` image does not need a Canonical
  brand key.

Limits that remain, from the repository's own notes:

- The images use unasserted, locally built snaps. They never get a Snap Store
  refresh, so they get no security updates.
- The base snap `core26-desktop` is deliberately not store-published.
- A `signed` grade model needs every snap in the Snap Store and a brand account
  that signs the model. Canonical's infrastructure team signs the release model.
- There is no installer. The user writes the image with `dd`.
  The write copies all the padding of the image (issue `20261111`).
- Refresh and rollback of the snap paths in the base were never tested
  (issue `20261108`).

## Practices checked against TunaOS

The first version of this section did not check each practice against this
repository. This version does. Checked on 2026-11-27; the disk cache and PNG
rows on 2026-12-22.

| Practice | TunaOS today | Verdict |
| :--- | :--- | :--- |
| Boot a throwaway image before publish | Every bootc cell boots in the Gate job of `reusable-build-image.yml` (`scripts/corral-boot-gate.sh`) before it is promoted. The BuildStream siblings do not: Brussels and Tromsø publish `latest` without a boot. | Gap for the siblings. The first Brussels boot test found four faults (session, network, SSH key, CD root). |
| Gate the installer medium every night | `image-installer.yml` runs every night on the grid cells (`matrix.py --grid`), test only. | Partial. The nightly runs, but most cells are not green yet. |
| Two boots for a slow first boot | The corral gate and the e2e harness wait with long timeouts. | No change. |
| Check the real mode, not the command line | The harness reads the root device of the installed system (`INSTALLED_PROBE`). | Done. |
| Disposable images: `cache=unsafe`, four vCPUs | The harness sets `-smp 4` and has an opt-in `--disk-cache` flag. | Cache measured: `unsafe` was not faster in one pair of runs, so the default stays ([numbers](IMAGE-INSTALLER.md#stage-timing-and---disk-cache-tunaos5089)). Four vCPUs: done. |
| PNG screendumps | The harness asks QEMU for PNG and falls back to PPM. QEMU 10.2.1 shears PPM when the width is not divisible by 4. | Done. |
| One manifest with each release | `docs/matrix-provenance.json` and the SBOM attestation. | Done. |
| Land fixes in git | `AGENTS.md` has the rule. | Done. |

Ideas from their issue list, not yet in TunaOS:

- **A block map for USB writes.** Their install wrote 21.5 GB, and only 4.8 GB
  held data (issue `20261111`). Our medium is a hybrid disk image
  that a person writes to a USB drive. A `.bmap` file, made in CI, lets a tool
  skip the empty blocks.
- **A network install.** Their image carries snaps that the first update
  replaces (issue `20261116`). Our medium carries a full image for an offline
  install, and `bootc upgrade` then fetches a newer one. A smaller medium that
  pulls the image at install time is a choice to make.
- **The keyboard layout at the unlock prompt.** An unusual layout can lock a
  person out of an encrypted disk (issue `20260930`). A TunaOS install
  without a TPM asks for the passphrase at every boot. Check that the layout
  from the installer reaches the initramfs prompt.
  Status: unproven. The installer e2e record now lists `rd.vconsole.*` from the
  kernel command line and the keymap files inside the initramfs (tunaOS#5090).
  A picture of the prompt typed with a non-US layout is still needed.

Already done here: one script with per-desktop functions
(`manifests/desktops/*.yaml`), and the display manager of each desktop
(`display_manager` in every manifest).

## Variant plan

Stage 1 lists the upstream images in the TunaOS image matrix as a disk-image
variant. The record points to the Canonical release and reports its latest
build. We do not build the image.

Stage 2 builds the image in TunaOS CI. It reuses the Canonical release snaps,
the `build.sh` flow and the boot gate. It publishes nothing. See
[Stage 2: the CI build](#stage-2-the-ci-build).

Stage 3 would add the TunaOS brand and the TunaOS installer. That needs a model
and snaps that we control. It also needs a decision on the brand account in
the Snap Store.

Revisit the OCI question only if Canonical ships an OCI form of
`core26-desktop`.

## Stage 2: the CI build

Status: built and boot-gated for GNOME and KDE on 2026-11-27. The workflow
publishes nothing.

The workflow is `.github/workflows/ubuntu-core-desktop-image.yml`. A person
starts it from the Actions tab or with `gh workflow run`. It has no schedule
and no other trigger.

Inputs:

- `desktop`: `gnome` or `kde`.
- `upstream_ref`: a full 40-character commit of `canonical/ubuntu-core-desktop`.
  The snaps are the moving `desktop-26-latest` assets. With an old commit, the
  seed of these snaps can stop (failure catalog row 130). Renovate moves the
  default to the head of `desktop/26` once a day. The same PR moves `UCD_REF` in
  `build-snapper.yml`. The PR merges only after the Snapper boot gate passes
  on it (`renovate-gated-automerge.yml`).
- `gate`: `true` by default. With `false` the run skips the boot gate.

Steps:

1. Check out `canonical/ubuntu-core-desktop` at `upstream_ref`.
2. Download the `desktop-26-latest` release snaps, as upstream does.
3. Build a throwaway gate image with a `gate` account.
4. Boot it under QEMU with KVM twice. Hold one SSH session open. The cold boot
   waits for `snapd.seeded`. The warm boot waits for the session process:
   `gnome-shell` or `plasmashell`.
5. Take screenshots over QMP as PNG.
6. Build the image that is kept, with no baked credentials.

Outputs:

- Artifact `ubuntu-core-desktop-<desktop>-image`: the `.img.zst` file,
  `SHA256SUMS` and `manifest.txt`. Actions keeps it for one day. The image is
  about 2 GB and the repository has 0.5 GB of Actions storage.
- Artifact `ubuntu-core-desktop-<desktop>-evidence`: the screenshots, the
  gate report, the serial logs, `manifest.txt` and `SHA256SUMS`. Actions keeps
  it for 14 days. It exists when the gate fails.

`manifest.txt` holds the upstream commit, the workflow commit, the run URL and
the version and SHA-256 of every snap.

The workflow has `contents: read`. It has no release, registry push, Snap
Store upload or secret. `tests/test_ubuntu_core_desktop_image_workflow.py`
fails when a change adds one.

What this does not do:

- It does not test the first-boot wizard of the kept image. The gate image has
  an account and skips the wizard.
- It does not test `snap refresh` or rollback.
- It does not make the image safe to ship. The snaps have no Snap Store
  assertions. A test key signs the model.
- It does not run on our ARC runners. They have no `snapd` and no KVM, so the
  job uses GitHub-hosted `ubuntu-26.04`.
- It does not prove that the first-boot failure below is gone. Five runs are
  too few.

### What the runs showed

Date: 2026-11-27. All runs used `7a1e8b2b` and the `desktop-26-latest` snaps
that were on the releases that day. The program evidence folder
`evidence/ucd-ci-build` keeps the screenshots and logs of every run.

| Run | Desktop | Result |
| :--- | :--- | :--- |
| [45928752151](https://github.com/tuna-os/tunaOS/actions/runs/45928752151) | GNOME | Gate failed. `snap change 1` ("Initialize system state") ended in Error 3 minutes into the cold boot. The VM then stopped answering SSH. The run did not record why. |
| [45932296713](https://github.com/tuna-os/tunaOS/actions/runs/45932296713) | GNOME | Green. Same code, plus diagnostics. The gate took 4.7 minutes. |
| [45934043254](https://github.com/tuna-os/tunaOS/actions/runs/45934043254) | KDE | Gate failed. The `snapd` journal says: `Start snap "plasma-desktop-session" (x1) services failed: some user services failed to start`. |
| [45935173447](https://github.com/tuna-os/tunaOS/actions/runs/45935173447) | GNOME | Green, with the fix below. |
| [45935184347](https://github.com/tuna-os/tunaOS/actions/runs/45935184347) | KDE | Green, with the fix below. |

The cause is a theory. The gate polls over SSH every 10 seconds. Each poll
opened and closed the only login session of the `gate` user. Then
`systemd --user` for that user started and stopped while `snapd` ran its first
boot. The gate now holds one SSH session open for the whole boot.

Before the change, GNOME passed 1 of 2 runs and KDE passed 0 of 1. After it,
both passed. That is a correlation, not a proof. Upstream's gate polls the same
way. This work did not test if upstream has the same risk.

What the green runs proved:

- The cold boot reaches `snapd.seeded`. The warm boot starts `gnome-shell` or
  `plasmashell`, with a session on `seat0` and no failed `systemd` unit.
- The screenshots show a GNOME desktop (Ubuntu dock, "Resolute Raccoon"
  wallpaper) and a Plasma desktop. The KDE picture at 45 seconds shows the
  Plasma splash. The picture at 75 seconds shows the desktop.
- The GNOME artifact of run 45932296713 passed `sha256sum -c` and `zstd -t`.
  It expands to 21.5 GB.
- The artifacts are 2.1 GB (GNOME) and 2.7 GB (KDE).

What they did not prove:

- The cold-boot screenshot (`cold-seeded.png`) shows the stale text console,
  not a desktop. Use `warm-session-*.png`.
- The gate passes when the session process exists. A person reads the pictures
  to see that the desktop painted.
- The kept image did not boot in these runs. Only the gate image did.

A new `workflow_dispatch` workflow cannot run until it exists on `main`.
`gh workflow run --ref <branch>` returns HTTP 404 before that. The first run
therefore came after the workflow merged.

## Publish, signing, MAC and installer analogue

Status: the publish workflow and the image signature are built. The MAC record, the kept-image wizard
and update with rollback are not. Issue
[#5130](https://github.com/tuna-os/tunaOS/issues/5130). The sibling standard says each sibling meets
the same gates as the matrix desktops (see
[retire-path.md](../installer-medium/docs/retire-path.md)). This section maps
each gate to a disk image and names what the owner must decide.

### Decision for the owner: publish or not

| Option | What it means | Cost |
| :--- | :--- | :--- |
| A. Keep dispatch only | The image stays a CI proof. No gate below applies. | None. The sibling row stays "unproven" for good. |
| B. Publish a GitHub Release asset | A release holds `.img.zst`, `SHA256SUMS`, `manifest.txt` and a signature. | A 2 GB asset per desktop per release. The image is `grade: dangerous` and gets no store refresh, so the release needs a plain warning. |
| C. Publish to a registry | An OCI artifact holds the image. | Needs new tooling. Not a bootc image, so no `bootc upgrade`. |

Decision (2026-12-02): C. The owner chose a registry. An OCI artifact has a
manifest digest, so `cosign sign` works on it as on the OCI images. It is
still not a bootc image: `bootc upgrade` does not apply. The first-boot wizard,
`snap refresh` and rollback on the kept image stay unproven. The name of the
variant is still open (stage 3).

### Signature scheme for a disk image

Built as `ubuntu-core-desktop-publish.yml`. Option C was the choice of the owner. The
image is an OCI artifact and has a manifest digest. That makes the scheme
simpler than the `sign-blob` plan this section first proposed:

1. The workflow pushes the zstd image, `SHA256SUMS` and `manifest.txt` with
   `oras push`, then runs `cosign sign` on the manifest digest. The identity is
   the workflow on `refs/heads/main` (keyless, GitHub OIDC).
2. The same job runs `cosign verify` on the digest before it ends.
3. `manifest.txt` is a layer of the signed artifact, so the signature binds the
   upstream commit and every snap hash.
4. The run that you publish must be a `main` dispatch of the build workflow
   whose boot gate step passed.

A user verifies with:

```
cosign verify ghcr.io/tuna-os/ubuntu-core-desktop@<digest> \
  --certificate-identity https://github.com/tuna-os/tunaOS/.github/workflows/ubuntu-core-desktop-publish.yml@refs/heads/main \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

This signs what CI built. It does not make the snaps trusted. A local test key
still signs the model (see the limits above). Open: `cosign attest` for an SBOM.

### Mandatory access control

The gate is that stage 6 records the documented module. For this image the
module is AppArmor, as `snapd` confines every snap with it.

- Record `aa-status` (or `/sys/kernel/security/apparmor/profiles`) and
  `snap list` in the gate report after the warm boot.
- Pass when AppArmor is enabled and the `snap.*` profiles run in
  enforce mode. Fail on a missing module.
- Known gap: upstream has open AppArmor backlogs for both desktops (issues
  `20261109` and `20260918`), and KDE needed several `snapd` fork commits. So
  some profiles may run in complain mode. Report the count, do not hide it.

### Installer analogue: the 7 stages for a disk image

The installer proof boots a live medium, installs, reboots and updates. A disk
image has no installer, so the analogue writes the image and then proves the
installed system. Mapping:

| Stage (installer test) | Disk-image analogue | Status |
| :--- | :--- | :--- |
| 1 Medium starts the installer | `oras pull`, `cosign verify`, then `zstd -d` and write the image to a virtual disk, as `dd` does. | Not built |
| 2 to 3 Install steps | None. The image is the installed system. Record `todo: n/a, no installer`. | n/a |
| 4 Disk encryption | Not offered by the image. Record `n/a`. | n/a |
| 5 First boot reaches the desktop | The cold and warm boots of the gate, on the kept image. | Gate image only |
| 6 Session, user and security module | The first-boot wizard creates a user. Log in and read the MAC state. | Not built |
| 7 Update and rollback | `snap refresh`, then `snap revert`. | Not built (upstream issue `20261108`) |

The first work item is to boot the kept image (not the gate image) and drive
the wizard. Until then the cell stays "unproven".

### Work breakdown

| Step | Done when |
| :--- | :--- |
| 1 Owner decision | Done. Option C, 2026-12-02. |
| 2 Kept-image boot | Not done. A run boots the kept image to the wizard and finishes it. |
| 3 MAC record | Not done. The gate report holds the AppArmor state. |
| 4 Sign | Done. The publish job signs the digest and verifies it. Published and verified for KDE and GNOME. |
| 5 Update and rollback | Not done. One run passes `snap refresh` and `snap revert`. |

## Pantheon on Ubuntu Core Desktop

Status: investigation with a build probe. Read on 2026-11-27.
Source: [canonical/ubuntu-core-desktop](https://github.com/canonical/ubuntu-core-desktop)
at commit `df928ff`, and its component repositories on branch `desktop/26`.
The owner asked: "Could we put Pantheon on Ubuntu Core Desktop?"

### Verdict

- Yes, it is possible. No law of the platform forbids it. Both existing
  sessions are ordinary snaps, and the build tools take a list of them.
- It is not cheap. A Pantheon session is a new set of snaps, a new model and
  a new block of image glue. It is about the size of the KDE work, with less
  prior art.
- Nobody has built it. The upstream tools know two desktops: `gnome` and `kde`.
- Nothing here boots. The probe below proves that the shell compiles and that
  `snapcraft` can pack a `core26` snap. It does not prove a session.
- Upstream would need to accept a third desktop, or TunaOS carries a patch on
  top of a pinned checkout. The second path needs no one's permission.

### How the GNOME and KDE sessions are packaged

All facts come from the repositories at the commit above.

| Item | GNOME | KDE |
| :--- | :--- | :--- |
| Model | `ubuntu-core-desktop-26-amd64-dangerous.json` | `ubuntu-core-desktop-kde-26-amd64-dangerous.json` |
| Session snap | `ubuntu-desktop-session`, base `core26`, 1997 lines of `snapcraft.yaml`, 72 apps | `plasma-desktop-session`, base `core26-desktop`, 934 lines, 19 apps |
| Runtime snaps | `gnome-desktop-runtime` (content snap with mutter, GNOME Shell, `gsd`, GDM) | `kf6-core26` (Qt 6, KDE Frameworks) and `plasma-core26-desktop` (Plasma) |
| Helper snaps | `accountsservice`, `provd`, `fprintd`, `bolt`, `geoclue`, `ubuntu-desktop-a11y`, `pipewire` | none of those; the model lists `udisks2`, `avahi`, `bluez` |
| Display manager | GDM, part of the `core26-desktop` base (variant `desktop`) | SDDM, shipped inside the session snap and wired into the image by `kde_sddm_integration` in `build.sh` |
| Session entry | a `wayland-sessions` file that starts `core-desktop-session-wrapper.sh` | the same wrapper, other arguments: `plasma-desktop-session KDE` |
| Plug wiring | `gnome_gadget_connections` in `build.sh`, written into `gadget.yaml` | `kde_gadget_connections`, a shorter list |
| First boot | `ubuntu-desktop-init`, started by GDM initial setup | `plasma-setup`, started by a unit that `build.sh` installs |
| Fork of `snapd` | interfaces such as `systemd-user-control`, `desktop-launch`, `login-session-*`, `gdm-session-control` | at least five more commits for KDE (`kde-kauth`, `pam-unix-chkpwd`, KWin session environment, XDG directories) |
| Source repositories | `canonical/*` | `chris-bainbridge/*` forks of KDE Neon Core |
| Build | each repository builds its snap in CI and updates a rolling `desktop-26-latest` release; the image workflow downloads them | the same |

How the tools choose a desktop:

- `build-snaps.sh` reads a table with one row per component: name, repository,
  release tag, asset, local name, `gnome`, `kde` or `both`, branch.
- `build.sh` has a `case` on `--desktop` for the model and the wrapper
  arguments. It calls one function for the gadget. For KDE it calls a second
  function for the display manager.
- The image is one `ubuntu-image` run on a signed `grade: dangerous` model.
  Local snaps replace the store snaps that the model names.

Cost evidence from the git history of `canonical/ubuntu-core-desktop`:

| Date | Event |
| :--- | :--- |
| 2026-10-06 | The KDE model and the SDDM integration land. |
| 2026-10-13 | CI builds and publishes a KDE image. |
| 2026-10-16 to 2026-11-07 | The first-boot wizard, PAM services, `kauth` and XKB fixes land. |
| 2026-11-27 | KDE still has open AppArmor issues and no `arm64` image. |

The KDE snaps were not new work. They started as `core24` packages from the Neon project of KDE. Pantheon has no such base. This is an estimate, not a measure:
expect more than the first week.

### What Pantheon needs

Facts about Pantheon come from the `elementary/*` repositories and from the
Athens recipe (`tuna-os/athens`), which already builds Pantheon on a GNOME OS
runtime.

| Piece | What it does | Where it comes from on core26 |
| :--- | :--- | :--- |
| `gala` | Compositor and window manager, built on libmutter | Source. Release 8.6.2 builds against Ubuntu 26.04 (probe). The elementary PPA has a `resolute` package of `gala`, but not of the rest. |
| `wingpanel` and indicators | Top panel | Source. Release 8.0.4 does not configure against mutter 50. `main` does not compile with the `gtk4` Vala bindings of 26.04 (probe). |
| `io.elementary.dock` | Dock | Source. Release 8.3.3 builds (probe). |
| `io.elementary.settings` (Switchboard) and plugs | System settings | Source. Release 8.0.3 builds (probe). The plugs are about 20 more repositories. |
| `io.elementary.settings-daemon` | Pantheon's own settings daemon | Source. Release 8.5.0 builds (probe). |
| `io.elementary.greeter` | Login screen for LightDM | Source. `main` needs the LightDM Vala binding, which 26.04 does not ship (probe). Athens builds LightDM from source. |
| `granite` 6, 7 | Toolkit. Version 6 is GTK 3 and `gala` and the greeter still need it. | Version 7 is in the Ubuntu archive (7.8.0). Version 6 is source only (6.2.0 builds, probe). |
| `pantheon-wayland` | Wayland helper library for the shell | Source. Release 1.1.0 builds (probe). The PPA has a `resolute` package. |
| Session files | `gala@wayland.service`, `gala.target`, `io.elementary.desktop.wm.shell`, session settings | In the `gala` and `session-settings` repositories. They are `systemd` user units that start the GNOME Settings Daemon units too. |
| Portals, polkit agent, notifications | Shell integration | `io.elementary.portals`, `pantheon-agent-polkit`, `io.elementary.notifications`. All build (probe). |

Library versions in the Ubuntu 26.04 (`resolute`) archive, from the Launchpad API:

| Package | Version |
| :--- | :--- |
| `mutter` | 50.1 |
| `gtk4` | 4.22.4 |
| `libadwaita-1` | 1.9.1 |
| `vala` | 0.56.18 |
| `granite-7` | 7.8.0 |
| `gnome-settings-daemon` | 50.0 |
| `lightdm` | 1.32.0 |

`gala` main accepts mutter 50 and 51.

The stable PPA of elementary has only seven sources for `resolute` today:
`gala`, `io.elementary.settings`, `granite7`, `elementary-icon-theme`,
`livechart2`, `pantheon-wayland-1` and `vala-language-server`. It publishes 84
for `noble`. This changes the note in `tunaos.toml`, which says that the PPA
has nothing for `resolute`.

### Design choices

| Question | Options | Lean |
| :--- | :--- | :--- |
| Display manager | GDM from the base, or LightDM with `io.elementary.greeter` | Start with GDM. The base ships it and the session needs one `wayland-sessions` entry. LightDM costs a block like `kde_sddm_integration`, about 500 lines of rootfs glue, and the Vala binding gap. |
| Runtime | Reuse `gnome-desktop-runtime` for mutter, GTK 4 and `gsd`, or ship a Pantheon runtime | Reuse first. `gala` links libmutter 18, and the content snap already carries it. Add a small Pantheon content snap for granite, stylesheet and icons. |
| Session start | Wrapper script as KDE does | Same. Note that GDM starts a literal `gnome-session`. Pantheon's session also uses it. The thin base re-homes this to `gnome-content-launch`. A Pantheon session must use the same hook. |
| First boot | `ubuntu-desktop-init` (shared) or Pantheon initial setup | Shared snap first. It is the same for GNOME and KDE images. |
| Release pins | Release tags or `main` | `main`, pinned by commit. Two release tags do not build on mutter 50. Athens already pins `main`. |
| Upstream or patch | Ask Canonical for a third desktop, or carry a patch | Carry a patch. A patch on a pinned commit needs no other party. Never post to Canonical from this repository. |

### Work breakdown

Sizes are estimates, not measures.

| Step | Work | Done when | Size |
| :--- | :--- | :--- | :--- |
| 0 | This probe | The shell compiles on 26.04 and `snapcraft` packs it | Done |
| 1 | Pantheon content snap | Granite 6 and 7, stylesheet, icons, wallpapers and fonts in one snap with a content slot | Days |
| 2 | Session snap | `gala`, `wingpanel`, dock, notifications, portals, polkit agent and `dconf` as apps, with slots, plugs and a launcher | One to two weeks |
| 3 | Image glue | A `pantheon` branch in `build.sh` and `build-snaps.sh`, a model file, `pantheon_gadget_connections`, the session entry | Days |
| 4 | Fork of `snapd` | Complain-mode run, then the missing AppArmor rules. KDE needed at least five commits. | One to three weeks |
| 5 | Settings | Switchboard and the plugs that work without root-only services | Days to weeks |
| 6 | TunaOS gate | `desktop: pantheon` in `ubuntu-core-desktop-image.yml`, gate on a `gala` process, screenshots | Days |
| 7 | Login screen | LightDM and the greeter, if GDM is not enough | One to two weeks |

### Risks

- **Releases lag libmutter.** `wingpanel` 8.0.4 and `greeter` 8.1.2 fail.
  The mutter of 26.04 is too new for them.
- **Main needs newer tools.** `wingpanel` main needs a newer `gtk4` Vala
  binding than 26.04 has. `greeter` main needs the LightDM Vala binding.
  Athens builds both toolchains from source. A snap must do the same.
- **No stable base.** The archive has no Pantheon. The PPA has seven sources
  for `resolute`. Each part is a source build that we own.
- **GNOME underneath.** Pantheon uses `gnome-session`, `gsd` units,
  `gnome-keyring` and a GNOME portal stack. Each one runs confined here, and
  the GNOME session needed 72 apps to do it.
- **Confinement debugging is slow.** Upstream still has open AppArmor
  backlogs for both desktops (issues `20261109` and `20260918`).
- **One desktop per image.** Upstream notes that two sessions on one image
  are not supported (issue `20260922`).
- **Grade and updates.** The same limits as GNOME and KDE apply. The image is
  `dangerous` and gets no store refresh.
- **Names.** "Pantheon" and "elementary" are the names of other projects.
  A TunaOS product name for this image is an owner decision.

### The minimal experiment

The workflow `.github/workflows/ucd-pantheon-probe.yml` runs by hand. It has
`contents: read` and publishes nothing. It has two jobs.

1. `libs` compiles each Pantheon component in an `ubuntu:26.04` container. It
   tries the newest release tag, then `main`.
2. `snap` packs `experiments/ucd-pantheon/snap/snapcraft.yaml` with
   `snapcraft` on the `ubuntu-26.04` runner. The snap has base `core26` and
   builds granite 6, `pantheon-wayland`, `gala` and the settings daemon.

Result of run [46065468620](https://github.com/tuna-os/tunaOS/actions/runs/46065468620)
on 2026-11-27 (both jobs green; the workflow ran from a pull request trigger
that the merged version no longer has):

| Component | Release tag | Tag builds | `main` builds |
| :--- | :--- | :--- | :--- |
| granite | 6.2.0 | yes | not tried |
| pantheon-wayland | 1.1.0 | yes | not tried |
| gala | 8.6.2 | yes | not tried |
| wingpanel | 8.0.4 | no: no supported mutter library | no: `gtk4` Vala binding lacks `gtk_interface_color_scheme` |
| greeter | 8.1.2 | no: no supported mutter library | no: Vala binding `liblightdm-gobject-1` missing |
| settings (Switchboard) | 8.0.3 | yes | not tried |
| settings-daemon | 8.5.0 | yes | not tried |
| notifications | 8.1.2 | yes | not tried |
| portals | 8.2.0 | yes | not tried |
| pantheon-agent-polkit | 8.1.0 | yes | not tried |
| dock | 8.3.3 | yes | not tried |
| stylesheet | 8.2.2 | yes | not tried |
| default-settings | 8.1.1 | yes | not tried |
| session-settings | 8.1.0 | no: needs the files of `gnome-settings-daemon` | yes |

The probe builds granite 6, `pantheon-wayland` and `gala` first and installs
them. The probe container does not hold `gnome-settings-daemon`, so the
`session-settings` result at the release tag is a gap of the probe.

The `snap` job packed `pantheon-desktop-session_experiment_amd64.snap`
(4.3 MiB, base `core26`, `devmode`). It holds `gala`, `gala-daemon`,
`gala-daemon-gtk3`, `libgala` and `io.elementary.settings-daemon`. The
first run failed on the missing `meson-deps` part. Later runs failed on
`desktop-file-utils`, on the Vala search path for the staged `granite`, and
on a stage package that `snapcraft` could not find. Each fix is in the
workflow history. So the lessons for a real snap are these: stage parts need
`XDG_DATA_DIRS` set for `valac`, and runtime libraries need a separate step.

What the probe does not show:

- It does not start a session. No picture exists, because nothing boots.
- It does not use confinement. The snap uses `devmode`.
- It does not test the greeter, `wingpanel` or Switchboard in a snap.

The next experiment is a session snap that starts `gala` on a GDM seat. A
patched `build.sh` puts it into an image. A gate waits for a `gala` process,
as the GNOME and KDE gates do. That needs steps 1 to 3 and part of step 4.

## Snapper: the snaps as a bootc image

Snapper is the name of the modified image (epic #5317, spike #5315). It makes
a bootc composefs image from the snaps of Ubuntu Core Desktop. The sibling
record is `snapper` in `tunaos.toml`. The workflow is `build-snapper.yml`, and
the stages are in `snapper/ci.sh`.

Status: the GNOME and KDE sessions start on the installed disk. Proven in the
spike run 46966325294, with pictures and `snap list` in its evidence
artifacts. The image is not a cell of the installer medium.

### The workflow

- The `snapper` record in `tunaos.toml` sets the desktops and the image. The
  `resolve` job reads the record with `scripts/sibling-flavors.py`. Each
  desktop of the record is one tag. To add a desktop, add it to the record and
  give it its snap inputs in `desktop_specs` of `snapper/ci.sh`.
- Each run builds a gate image with a test account that logs in
  automatically. `bootc install` writes it to a disk, and QEMU boots the disk.
  The run fails if the session of the account does not start.
- After the gate, the lifecycle test boots the same disk again. It runs
  `bootc switch` to a next image from a local registry, reboots and checks
  the image. Then it runs `bootc rollback`, reboots and checks again.
- The live test boots the same disk with `tunaos.live`, as the installer
  medium does. The root then has a RAM overlay, and the live account logs in.
  A second boot without `tunaos.live` must show no change on the disk. The
  medium parts come from `installer-medium/live` and go into the initramfs
  of Snapper.
- A pull request stops after these tests and does not push.
- On `main`, the `publish` job also builds the release image. The release
  image has no account: the first boot starts the setup wizard. The job pushes
  `<image>:<desktop>` (the `image` of the record) and a dated tag, signs the digest with
  `cosign` (keyless) and verifies the signature.
- The snapd changes are the patch files in `snapper/snapd/`.

### How it is built

1. Upstream `build.sh` patches the `core26-desktop` base and the gadget. A
   stub replaces `ubuntu-image`, because Snapper needs the patched snaps and
   not a Core disk.
2. The patched base is the root file system. The `pc-kernel` snap gives
   `vmlinuz` (the `.linux` section of `kernel.efi`) and the modules. `dracut`
   with the bootc module makes the initramfs for that kernel.
3. snapd seeds the desktop snaps in classic mode, with the `generic-classic`
   model. A unit makes the gadget connections after the seed.
4. `bootc install to-disk --composefs-backend --bootloader systemd` writes the
   disk. QEMU boots it, and a timer writes the state to the serial console.

### What a Core base needs on a bootc root

| Problem (run) | Change |
| :--- | :--- |
| The base `fstab` binds paths from `/writable`. Emergency mode (46889440657). | Empty `fstab`. Copy the factory files into `/etc` and `/var` at build time. |
| The snapd snap binaries load `ld.so` from `/snap/snapd/current` (46904372294). | Set the interpreter of the classic copies to the base loader. |
| The seed stops: `experimental.user-daemons` is off (46913043234). | Apply the gadget `defaults: system:` before the seed. |
| A store snap declaration blocks `polkit` and `dbus` plugs on the `generic` brand (46928918989). | Seed local rebuilds of the snaps, without assertions. |
| `snap-confine` does not accept a symbolic link for `/home` or `/root` (46921277769, 46928918989). | Real directories, with the `/var` copies bind-mounted on them. |
| `snap-confine` thinks a root with `/meta/snap.yaml` is Core (46936233034). | Remove `/meta` and `/writable` from the root. |
| The base makes NetworkManager the netplan renderer (since 2026-12-11), and the image has no `network-manager` snap: no address, no DNS, no SSH (50970512346). | Remove `00-default-nm-renderer.yaml` when the seed has no `network-manager` snap. networkd then does DHCP. |
| The snapd fork has the session slots (`systemd-user-control`, `gdm-session-control`, `polkit-agent` and others) only on Core (46956505249). | Build the daemon from the same fork commit, with these slots on classic too. |
| The base names NetworkManager as the netplan renderer. The wizard and the network menu also need it (#6008). | Seed the `network-manager` snap from the store. A system that was installed without it keeps networkd (`snapper-network-renderer.service`). |
| On classic, snapd lets a plug talk only to the NetworkManager of the host. | `0002-network-manager-snap-on-classic.patch`: the peer is the snap that has the slot. |
| On classic, snapd offers its own slots for `wayland` and `x11`. The session snap offers them too, so a store app has two candidates and snapd connects none (#6005). | `0003-session-snap-display-slots.patch` removes the slots of snapd: no display server runs on the host. It also skips the GNOME session snap on an image with a session of its own, where that snap serves the greeter only. |
| The base links `/run/user/<uid>/wayland-0` to a socket of that name in the directory of the session snap. KWin, cosmic-comp and Niri make `wayland-1`, and Tuna makes `tuna-nested-<pid>`, so no store app opens (#6005, 51158370060). | `snapper-link-wayland` waits for the socket of the session and links it. The Tuna session starts its compositor with `--socket wayland-0`. |
| labwc (Xfce) sends its keymap in `/dev/shm/wlroots-*`. AppArmor does not let a store app read it, and the app loses its display (#6005, 51158370060). | `0004-wlroots-shared-memory.patch`: read-only access to these files for an app that is connected to the slot of a session snap. |
| `payload.sh` brings back a D-Bus policy that the base removed. The keyboard page of the wizard never finishes (#6008). | Remove `org.freedesktop.locale1.read-only.conf`. |
| Since 2026-12-17 the base links `/etc/subuid` and `/etc/subgid` to `/var/lib/extrausers`. The stock `useradd` does not follow links there, so it makes no account (#6008). | `snapper/build-shadow.sh` builds `useradd`, `usermod`, `userdel` and `newusers` with the patch that the base has for `newuidmap`, and with one that writes next to the link target: `/etc` and `/var` are two mounts on a booted system, and a rename does not cross them (51116713942). The build then makes an account in a throwaway container with the same split. |
| The first start seeds the snaps for some minutes, and the screen shows nothing (#6008). | `snapper-first-start.service` shows the progress on the screen until the display manager starts. |

### Gaps

- The snapd change is local to Snapper. Canonical owns the fork. The upstream
  request is a draft that the owner keeps.
- The Ubuntu marks. `snapper/branding.py` makes the marks of Snapper from the
  config at build time. It reads `[project]`, `[defaults.branding]` and the
  `branding` row of the `snapper` sibling record. It finds the wallpaper and
  the logo with `branding_assets()` in `scripts/lib/tunaos_config.py`. GNOME
  gets the wallpaper, the accent colour and the logo of the login screen. The
  logo also replaces the Ubuntu logo on the dock button. KDE gets the accent
  colour. A fork changes these items in `tunaos.toml` only. Other marks need
  a rebuild of a snap. They are the rest of the Yaru icons, the wizard text
  ("Welcome to Ubuntu") and the session name `ubuntu`.
- Core manages the kernel and boot assets through the model. On Snapper,
  `bootc upgrade` replaces them.
- Not run: the first-boot wizard of the release image and the installer
  medium.

### In-house session snaps (#5428)

Upstream builds session snaps for GNOME and KDE only. No session snap exists
for Xfce, COSMIC, Niri, Tuna or Pantheon. TunaOS CI builds these snaps itself.
It never uploads a snap to the Snap Store.

The design:

| Item | Choice |
| :--- | :--- |
| Recipes | `snapper/snaps/<name>/snap/snapcraft.yaml`, one directory per snap, with the launcher scripts beside it. |
| Model | The two upstream session snaps: `canonical/ubuntu-desktop-session-snap` (branch `desktop/26`) and the KDE neon `plasma-desktop-session`. |
| Record | The header of each recipe names its sources (URL and commit or package version) and each change from them, with the reason. |
| Build | The `snaps` stage of `snapper/ci.sh` runs `snapcraft pack --destructive-mode` on the `ubuntu-26.04` runner. |
| Into the image | `seed_overlay` adds the snap to the classic seed as a local snap. |
| Package sources | Each recipe names the Ubuntu 26.04 archive as a package repository. In `--destructive-mode`, `snapcraft` does not read the deb822 sources of the runner (run 48212053295). The repository of the project comes from `tunaos.toml`: `snapper/ci.sh` writes its URL and key into the recipe. |
| Upstream recipes | `snapper/snaps/<name>/upstream.env` names the repository, the commit and the build command of an upstream session snap. The `snaps` stage builds it in LXD with `snapcraft` from the edge channel, as its upstream CI does. `fetch` then uses that snap and does not download the release asset. |
| Selection | The `desktop_specs` table of `snapper/ci.sh`: `LOCAL_SNAPS`, `SESSION` and `SESSION_PROCESS` for each desktop. The list of desktops is the `snapper` record in `tunaos.toml`. |
| Session start | `bootcify.sh` points the session shim of the base (`/usr/bin/gnome-session`) at the wrapper of the base, `core-desktop-session-wrapper.sh <snap> <type>`. The GDM session file keeps the name `ubuntu.desktop`, because GDM falls back to that name for an account without a session (run 48222990351). The session does not register with GDM, so `gdm-wayland-session` registers it. The image adds two rules to the `gdm` AppArmor profile of the base for that call (run 48302589823). |
| Gate | The boot and live gates wait for `SESSION_PROCESS`, the process of this desktop only. A fall back to another desktop fails the gate. |

Why `--destructive-mode` on the runner:

- The `core26` base is Ubuntu 26.04, and the hosted runner is Ubuntu 26.04.
  So the runner is the build environment. LXD and Multipass are not necessary.
- The Pantheon probe packed a `core26` snap in this way (run 46065468620).

Why the seed takes local snaps without assertions:

- Snapper already seeds every snap without assertions. The `unasserted`
  step of `snapper/ci.sh` repacks the downloaded snaps, because the store
  declarations block their plugs on the `generic` brand (run 46928918989).
- The model is `generic-classic`. `snap prepare-image --classic` accepts local
  snaps for it, and snapd installs them in the `--dangerous` way.
- A local snap gets no store refresh. The image is the unit of update:
  `bootc upgrade` replaces it, and `cosign` signs it. So the trust boundary
  is the signed image, not a store assertion.
- The downstream snapd patch (`snapper/snapd/`) is not necessary for this.
  It gives the session slots on classic. It does not change how snaps are
  installed.

What needs a Snap Store account: nothing in this design. A store account is
necessary only to publish the snaps for other systems, and that is not a goal.

Status of each desktop:

| Desktop | Snap | Payload | Status |
| :--- | :--- | :--- | :--- |
| Xfce | `xfce-desktop-session` | Xfce 4.20 and `labwc` from the Ubuntu 26.04 archive | Proven: the boot gate, the lifecycle test and the live boot pass (run 48433508870). The picture shows the panel, the desktop icons and the dock. There is no wallpaper. |
| Niri | `niri-desktop-session` | niri 26.04, built with `cargo` from the upstream tag (Ubuntu 26.04 does not ship it), and `waybar`, `fuzzel` and `foot` from the archive | The boot gate, the lifecycle test and the live boot pass (run 48433508870). They check the compositor process. niri skips software EGL renderers, so a runner without a GPU shows no display, as in the Icefish job without a GPU. Display: unproven. |
| COSMIC | `cosmic-desktop-session` | COSMIC 1.12, the packages that System76 builds for Ubuntu 26.04 from the pop-os `debian/` packaging (`apt.pop-os.org/release`, suite `resolute`) | Proven: the boot gate, the lifecycle test and the live boot pass (runs 48401106450 and 48433508870). The picture shows the panel and the dock. |
| Tuna | `tuna-desktop-session` | `tuna-desktop` 1.0.0~beta.3, which the package factory builds for Ubuntu 26.04 (the `ubuntu` apt repository of the `tuna` desktop in `tunaos.toml`) | Proven: the boot gate, the lifecycle test and the live boot pass (runs 48401106450 and 48433508870). The picture shows the shell overview. |
| Pantheon | `pantheon-desktop-session` | `gala`, `wingpanel` and the dock, which the package factory builds for Ubuntu 26.04 (the same repository), and mutter 50 from the archive | The boot gate, the lifecycle test and the live boot pass (runs 48401106450 and 48433508870), and the `wingpanel` process runs. The picture shows only the dock button, with no top panel and no wallpaper. Display: unproven. |
| GNOME, KDE | `ubuntu-desktop-session`, `plasma-desktop-session` | The upstream recipes, unchanged, at the commits in `snapper/snaps/<name>/upstream.env` | Built by TunaOS CI in LXD, as upstream CI builds them (#5626). Proven: the GNOME and KDE gates pass with these builds (run 48556081520). |

Limits of the first in-house snaps:

- Their confinement is `devmode`. Nobody has written the interface sets for
  strict sessions of these desktops yet (#5608).
- The login screen is GDM from the GNOME snap set, and the first-boot wizard
  is the GNOME wizard. These images seed the GNOME snaps for them.
- Each session runs on a private session bus. The user bus of the host does not
  see the services in the session snap.
