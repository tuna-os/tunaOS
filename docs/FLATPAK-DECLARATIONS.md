# Primary Flatpak declarations

`tunaos.toml` owns the image's intended Flatpak list in `flatpak_preinstall`.
Its schema version is 1. `common` is an ordered list of app declarations;
`desktop_additions` maps a desktop ID to more declarations.

Each declaration has an app ID and a branch. It can also name a `remote`:

| Remote | Source | Branches |
|---|---|---|
| `flathub` (default) | `https://dl.flathub.org/repo/` | `stable` |
| `flatpark` | `[flatpak_remotes.flatpark]`, FlatPark (`https://dl.flatpark.org/`), pinned to one signing key | `stable` |
| `tuna-os` | `[flatpak_preinstall] remote_url`, a project's own remote. TunaOS sets none. | `master`, or `stable` for an app published that way |

A `.preinstall` file has no `Remote=` key. `flatpak preinstall` installs a ref
from whichever configured remote holds it. The `remote` field names the remote
that holds the ref. The recipe does not write it into the `.preinstall` file.
The generated policy keeps it, and the installer medium bakes each app from that
remote.

An app on `flatpark` needs the `[flatpak_remotes.flatpark]` table. An app
on `tuna-os` needs a `remote_url` that is not empty.

Each remote must be signed. Its `.flatpakrepo` file needs a `GPGKey`, and a
file with `Url=oci+...` also needs a `SignatureLookaside`. The image build fails
without them (`build_scripts/checks/verify-flatpak-remotes.sh`).

TunaOS uses no `tuna-os` remote. FlatPark publishes its own apps. On installed
systems, interactive `flatpak install` and `update` run through `rpak`;
`flatpak-preinstall.service`, GUI stores and offline medium builds call
`/usr/bin/flatpak` directly. Icefish (NixOS) has no `rpak`; its desktop flavors
register Flathub and FlatPark and declare the same apps (`flake.nix`).

Unknown fields and duplicate IDs are invalid. Each desktop must exist in the primary configuration. An empty policy
stays empty. There is no stock fallback.

Run `python3 scripts/config.py generate-flatpak-policy` after an edit. This writes
`build_scripts/desktop/flatpak-preinstall.tsv`, which has the columns scope, app ID,
branch and remote. The recipe reads this generated
adapter and installs the effective desktop policy at
`/usr/share/flatpak/tunaos-preinstall-policy.tsv`. The image verifier reads that
file. Independent tests assert the declarations from the previous recipe. These tests
catch an error shared by the generator and its consumers.

Every desktop declares Bazaar and Firefox from Flathub. It also declares Letters,
Tables and Decks of the Office Suite from FlatPark
(`org.tunaos.letters`, `org.tunaos.tables` and `org.tunaos.decks`, branch `stable`).
GNOME also gets Extension Manager.

GNOME, KDE, COSMIC, niri and Tuna Desktop get Compass (`org.tunaos.compass`,
branch `stable`, from FlatPark). Compass runs only in a Wayland session, so XFCE and Pantheon,
which start X11 sessions, do not get it. Tuna Desktop also gets Agents
(`org.tunaos.Agents`, branch `stable`, from FlatPark). Agents runs Oh My Pi (`omp`) on
the host, and only the Tuna images ship it (`build_scripts/desktop/tuna-omp.sh`,
329 MB installed). Neither does anything until the person picks an agent. The
Icefish Tuna flavor declares both but ships no `omp`, so Agents has nothing to run
there. Lifafa, the mail client of the suite,
joins the list when FlatPark publishes it. The KCM script does not write a
duplicate Bazaar declaration.

### Size of the TunaOS apps

The sizes below were read from the OCI index of the earlier `tuna-os` remote
(x86_64). FlatPark repackages the same release builds.
Bazaar and Extension Manager use the GNOME 51 runtime. The suite uses GNOME 50 and
Compass uses Freedesktop 26.08, so an image downloads two more runtimes.

| Item | Download | Installed |
|---|---|---|
| Letters | 61 MiB | 145 MiB |
| Tables | 24 MiB | 58 MiB |
| Decks | 4 MiB | 8 MiB |
| Compass | 53 MiB | 144 MiB |
| GNOME Platform 50 | 421 MB | 1.1 GB |
| Freedesktop Platform 26.08 | 283 MB | 724 MB |

An installed image downloads these on the first boot with a network, through
`flatpak-preinstall.service`; the image itself does not hold them. The installer
medium bakes the whole set into its `/var/lib/flatpak`, and
`MEDIUM_FLATPAK_RESERVE_MB` in `installer-medium/build-to-disk.sh` sizes the disk for it.

A cell with `flatpak_set = "image"` in `[[installer_medium.cells]]` (`ohio:tuna`)
does not use this table. Its medium bakes what the image itself declares in
`/usr/share/flatpak/preinstall.d` and `/etc/flatpak/preinstall.d`.

### Check that the remote publishes what the image declares

`flatpak preinstall` skips a ref that no configured remote carries. Thus an
image does not get an app that the remote does not publish for its architecture.

Run `python3 scripts/check-flatpak-remote-apps.py` before you merge a change to
the `flatpark` declarations. It reads FlatPark's live `summary` and lists each
declared ref that is missing for x86_64 or aarch64 (`--remote tuna-os` reads the
OCI index of a fork's own remote).

FlatPark publishes the Office Suite, Compass and Agents for x86_64 only. Thus aarch64
images do not get these apps. The check names the missing refs. The builder's
default list
(`default_flatpaks`) holds Flathub apps only, because the builder installs from
Flathub.

Existing preinstall declarations from other scripts still take precedence. The verifier
checks for branch mismatches. The Hummingbird exception stays unchanged. The service is
enabled only where it exists, with the same warning when it does not.

The builder's portable version 2 contract keeps `default_flatpaks`. The compiler
gets its stock values from this policy. Do not edit another copy under
`iso_builder.desktops`. Editor suggestions are not stock defaults. For a new collection of editors, add separate configuration and label it optional.

## What this list proves

These are image declarations, not installed inventory. The recipe now
writes ID, branch and IsRuntime=false. It declares no verified remote origin or
CollectionID. The adapter must not turn those IDs into executable Flathub
identities. Inspect the selected image for its suggestions. The source cannot prove what an
older image digest contains.

Native application capabilities and bundled installer roles also need verified
image facts. Package intent alone is not proof of a usable terminal. Explicit
live/target customization belongs to the consumer for runtime intent. This
source change neither applies those requests nor removes installed apps.

## Runtime smoke test

`scripts/rpak-smoke.sh` runs real `rpak` and `flatpak` transactions in a
disposable privileged container of a desktop image. It reports each step as
`pass`, `fail`, `not run` or, for the `--no-pull` redeploy, `observed`. A step
that did not run is not a pass. Dispatch `rpak-smoke.yml` to run it. The image
must come from a commit that contains `8dcb27067`; an older image has no `rpak`
and fails.

`rpak-smoke.yml` run 51834603973 on `main` succeeded. Every judged step passed.
It used rpak v0.5.2 and Flatpak 1.18.6 on
`ghcr.io/tuna-os/yellowfin:gnome-testing`, digest
`sha256:c17e7b6500c1edd479ffb8ef54171bfa7de586a22679d46429cda7738b0415ed`.
These are proven on that image:

- The `flathub` and `flatpark` system remotes are present.
- Re-registration keeps a user's changes to a remote.
- Install, update, list and uninstall work in system and user scope.
- App data stays after uninstall.
- A missing ref and a blocked extra-data fetch each fail with a non-zero exit.

**Limitation:** do not rely on a `--no-pull` redeploy after cleanup. The run
observed this step and did not judge it. The cached installer of the extra-data
ref was gone, `flatpak install --reinstall --no-pull` exited 1, and the ref was
left not installed.

The smoke evidence covers that one image and architecture only. GUI stores and
automatic updates call `/usr/bin/flatpak` directly. `rpak` does not change them,
and they are unproven. arm64 is not run.

### Live media and offline install

The installer e2e run records the live session's `rpak` and Flatpak facts in its
`live-boot` record. That record is report-only: the stage can pass without `rpak`.

`image-installer.yml` run 52745536006 on `main` built a `yellowfin:gnome` medium
and booted it on amd64 as a CD-ROM and as a USB disk, with the offline flag set.
**The run's overall result is FAILURE: stage 7 `switch-rollback` failed on both
media.** It is not a green cell, and it is no evidence for promotion.

| On the live session | CD-ROM | USB |
|---|---|---|
| `rpak` command | not found | not found |
| `rpak` version | none | none |
| `rpak` contract file | not present | not present |
| Flatpak engine | 1.18.4 | 1.18.4 |
| `flathub` system remote (`https://dl.flathub.org/repo/`) | present | present |
| `flatpark` system remote (`https://dl.flatpark.org/`) | present | present |

| Stage | CD-ROM | USB |
|---|---|---|
| 1 `live-boot` | pass | pass |
| 2 `installer-pages` | pass | pass |
| 3 `install` | pass | pass |
| 4 `unlock` | pass | pass |
| 5 `first-boot-setup` | pass | pass |
| 6 `desktop-status` | pass | pass |
| 7 `switch-rollback` | fail | fail |

- **Live ISO contents: unproven.** Neither medium has `rpak`.
- **Offline install: proven for this cell.** The `install` stage passed on both.
  This covers installation of a medium that has no `rpak`. It does not cover a
  `--no-pull` redeploy of an app after cleanup.
- **Switch and rollback: unproven.** On both media, `bootc switch` to
  `yellowfin@sha256:ab03e74eed8605245b5c69af6ea85d92e55608e3680debce899225f5e4d9640e`
  ended with `error: Switching: Switching (ostree): Pulling: Importing: Writing
  merged filesystem to mtree: Writing content object: Setting xattrs:
  fsetxattr(security.selinux): Invalid argument`. Rollback was not run.
  [#6284](https://github.com/tuna-os/tunaOS/issues/6284) tracks this failure.
- The visual receipt, which does not gate a stage, also failed on both media
  (`about` and `greeter`; `splash` not run).

**Why `rpak` is absent:** the medium is built from the
`ghcr.io/tuna-os/yellowfin:gnome` ref. The installed system on both media reports
image version `2e9eb48`, the commit label that `Containerfile.final` sets. That
commit is older than the `rpak` merge `8dcb27067`, so the published image
predates `rpak`. The evidence does not record the digest of that source image.
It records the medium's own build
(`sha256:9e01326431ae97c87eaf253d7afd1810ba7a7a8e71d9f1a7c25b3b57d29a367c`) and
the `:gnome-testing` baseline
(`sha256:9712c45eca2495acae11031bb523f04c2a6a2ccd55f46d48f9ce024de1144763`).
To prove the live ISO contents, a run must show `rpak` on both media.

The pictures `1-live-boot`, `4-done`, `6-desktop-status` and `7-failed` of both
media were opened. They show the installer, "Installation Complete", the
installed desktop, and then the greeter after the failed switch. They are in the
run's artifact `image-installer-yellowfin-gnome`, which GitHub keeps for 7 days.

The earlier run 51865366275 also had no `rpak` on either medium, and also failed
at stage 7.

## Generated files and checks

`check-flatpak-policy` compares the bytes in the adapter and refuses symlinks. The normal
check recipe runs it beside `check-builder-config`. Both generated files have one
primary source to edit. The installed TSV is outside `preinstall.d`, so it is
not another preinstall request. These generator and shell tests do not prove an image build, boot or deployment.
