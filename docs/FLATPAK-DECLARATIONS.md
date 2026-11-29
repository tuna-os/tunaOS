# Primary Flatpak declarations

`tunaos.toml` owns the image's intended Flatpak list in `flatpak_preinstall`.
Its schema version is 1. `common` is an ordered list of app declarations;
`desktop_additions` maps a desktop ID to more declarations.

Each declaration has an app ID and a branch. It can also name a `remote`:

| Remote | Source | Branches |
|---|---|---|
| `flathub` (default) | `https://dl.flathub.org/repo/` | `stable` |
| `tuna-os` | `[flatpak_preinstall] remote_url`, the project's own remote | `master`, or `stable` for an app published that way |

A `.preinstall` file has no `Remote=` key. `flatpak preinstall` installs a ref
from whichever configured remote holds it. The `remote` field names the remote
that holds the ref. The recipe does not write it into the `.preinstall` file.
The generated policy keeps it, and the installer medium bakes each app from that
remote. An app on `tuna-os` needs a `remote_url` that is not empty.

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
Tables, Decks and Lifafa of the Office Suite from the `tuna-os` remote
(`org.tunaos.letters`, `org.tunaos.tables` and `org.tunaos.decks` on branch
`master`, and `org.tunaos.lifafa` on branch `stable`).
GNOME also gets Extension Manager.

GNOME, KDE, COSMIC, niri and Tuna Desktop get Compass (`org.tunaos.compass`,
branch `master`). Compass runs only in a Wayland session, so XFCE and Pantheon,
which start X11 sessions, do not get it. The KCM script does not write a
duplicate Bazaar declaration.

### Size of the `tuna-os` apps

The remote's own index gives the sizes below (x86_64; aarch64 is smaller).
Bazaar and Extension Manager use the GNOME 51 runtime. The suite uses GNOME 50 and
Compass uses Freedesktop 26.08, so an image downloads two more runtimes.

| Item | Download | Installed |
|---|---|---|
| Letters | 61 MiB | 145 MiB |
| Tables | 24 MiB | 58 MiB |
| Decks | 4 MiB | 8 MiB |
| Lifafa | 29 MiB (bundle) | not measured |
| Compass | 53 MiB | 144 MiB |
| GNOME Platform 50 | 421 MB | 1.1 GB |
| Freedesktop Platform 26.08 | 283 MB | 724 MB |

An installed image downloads these on the first boot with a network, through
`flatpak-preinstall.service`; the image itself does not hold them. The installer
medium bakes the whole set into its `/var/lib/flatpak`, and
`MEDIUM_FLATPAK_RESERVE_MB` in `installer-medium/build-to-disk.sh` sizes the disk for it.

### Check that the remote publishes what the image declares

A declaration for an app that the remote does not carry makes the first boot fail to
install it. Run `python3 scripts/check-flatpak-remote-apps.py` before you merge a
change to the `tuna-os` declarations. It reads the live index of the remote and
needs each declared ref for x86_64 and aarch64. The builder's default list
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

## Generated files and checks

`check-flatpak-policy` compares the bytes in the adapter and refuses symlinks. The normal
check recipe runs it beside `check-builder-config`. Both generated files have one
primary source to edit. The installed TSV is outside `preinstall.d`, so it is
not another preinstall request. These generator and shell tests do not prove an image build, boot or deployment.
