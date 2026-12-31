# Screenshot release URLs

Four workflows publish each `-latest` PNG to the GitHub Release with the tag
`screenshots`. That release is the only published copy, and it needs no R2
account (epic #3470). No workflow uploads screenshots to R2.

No workflow updates the old R2 objects under `download.tunaos.org/screenshots/`.
They stay frozen at the last capture before this change. This change deletes no
bucket, object or secret. No workflow prunes the old dated copies now. The
docs site reads the release first, so it shows current screenshots.

| Workflow | Kind | Old R2 key (asset name source) |
|---|---|---|
| `weekly-desktop-screenshots.yml` | `desktop` | `screenshots/<variant>-<flavor>-latest.png` |
| `weekly-qcow2-screenshots.yml` | `boot` | `screenshots/boot/<variant>-<flavor>-latest.png` |
| `installer-screenshots.yml` | `installer` | `screenshots/installer/<name>-latest.png` |
| `installer-smoke.yml` | `installer` | `screenshots/installer/smoke-<flavor>_<NN>-latest.png` |

## The release

- Tag: `screenshots`. It is a pre-release and never the "latest" release.
- Asset name: the old R2 key without the leading `screenshots/`, with each `/`
  written as `__`. The names stay as they were before the move off R2.
- URL: `https://github.com/<owner>/<repo>/releases/download/screenshots/<asset>`.
- `scripts/screenshot-release.py` makes the release when it is missing and
  replaces the assets with `gh release upload --clobber`.
- The workflows upload only the `-latest` files. They publish no dated copy.
- A name with `__` in it, or a character that GitHub would rename, fails the step.

## Where the desktop pictures come from

`weekly-desktop-screenshots.yml` builds and boots nothing. `image-installer.yml`
installs every grid cell of `tunaos.toml` in a VM on Sunday (the promoted cells
also Monday to Saturday) and photographs the desktop after the first login. Each Monday `scripts/desktop_screenshots.py`
takes those pictures from the newest scheduled runs, up to three nights back.

- **Refused:** a lane whose desktop stage did not pass, a blank or partial
  screen, a login screen, and a picture that names a recovery key. The script
  reads one file per boot lane and no installer page: `<lane>-6-desktop.png`,
  or `<lane>-6-desktop-status.png` when the artifact has no first one.
- **First-run windows:** GNOME's tour, KDE's Welcome Center, COSMIC's
  accessibility setup and similar windows hide part of the desktop. The
  installer test closes them after the desktop verdict and takes
  `<lane>-6-desktop.png`. If a window stays in the picture, that
  picture is published only when the cell has no picture without one.
- **Kept:** a cell with no usable picture keeps the published one.
- **Dates:** the release page lists the date and the run of each desktop picture.
  The asset `desktops.json` holds the same record for scripts. A desktop picture
  that is not in it is older.
- **Failure:** a run that finds no new picture fails. A failing cell does not.

To see the choice without publishing, run
`python3 scripts/desktop_screenshots.py select --repo tuna-os/tunaOS --out DIR`.
It needs `gh`, `tesseract` and `ffmpeg`.

## Key to URL

<!-- screenshot-url-table:start -->
| Old R2 key (frozen) | Release asset URL |
|---|---|
| `screenshots/yellowfin-gnome-latest.png` | `https://github.com/tuna-os/tunaos/releases/download/screenshots/yellowfin-gnome-latest.png` |
| `screenshots/installer/cosmic_01_welcome-latest.png` | `https://github.com/tuna-os/tunaos/releases/download/screenshots/installer__cosmic_01_welcome-latest.png` |
| `screenshots/installer/smoke-kde_03-latest.png` | `https://github.com/tuna-os/tunaos/releases/download/screenshots/installer__smoke-kde_03-latest.png` |
| `screenshots/boot/yellowfin-gnome-latest.png` | `https://github.com/tuna-os/tunaos/releases/download/screenshots/boot__yellowfin-gnome-latest.png` |
<!-- screenshot-url-table:end -->

Do not edit the table by hand. Run `python3 scripts/screenshot-release.py table`
and paste the output. `tests/test_screenshot_release.py` fails when
the table and the script disagree. A fork replaces `tuna-os/tunaos` with its own
`<owner>/<repo>`.

## When a workflow publishes to the release

A job publishes only when all of these are true:

- The event is `push`, `schedule` or `workflow_dispatch`. A `pull_request` run
  never publishes.
- The ref is the default branch of the repository.
- The job has `contents: write`. The other jobs keep the read-only workflow
  token. The only credential is `GITHUB_TOKEN`, and no R2 secret is read.

A fork needs no R2 secrets. It publishes to its own release.

## How the docs site reads the screenshots

This repository does not edit `tuna-os/docs`. The docs site already reads the
release first. Its `ShotImg` component builds two URLs for each screenshot and
tries them in this order:

1. The release asset:
   `https://github.com/tuna-os/tunaos/releases/download/screenshots/<asset>`.
   The asset name is the old R2 key without `screenshots/`, with each `/`
   written as `__`.
2. The frozen R2 copy: `https://download.tunaos.org/screenshots/<key>`. No
   workflow writes to R2 now, so this copy stays at its last upload. It only
   covers a page that loads before the release has the asset.

The docs site needs no index file. The components build each URL from a variant,
a flavor or a step name, and hide an image that returns 404. When an admin empties
the R2 bucket, the docs site can drop its R2 fallback. Until then, nothing changes
there.

## Adoption counts

Each page view of a screenshot is a download of a release asset.
`scripts/adoption-snapshot.py` leaves the `screenshots` release out of its
release and download counts, so page views do not count as adoption.
