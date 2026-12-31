# Install-pipeline screen checkpoints

Every e2e run this repo has ever done photographed the pipeline and then threw
the pictures at an artifact bucket. `scripts/install-checkpoints.py` reads
them: it OCRs the frames `scripts/iso-e2e.sh` captures and checks each one
against the contract in `tests/install-pipeline-screens.yaml`.

The point is to detect failures that produce valid photographs. A compositor
may never start, or an installer process may run behind a black screen. An
installed disk may reach an emergency shell. It may stay at a LUKS prompt
after it "accepted" the passphrase.

Each failure produces a valid PNG and a serial log that can look fine. The
screen text distinguishes them.

## What is asserted

Per checkpoint, in TAP:

| Assertion | Catches |
|---|---|
| **PRESENT** — the stage's frame exists | a stage that never got as far as being photographed |
| **RENDERS** — grayscale stddev above `0.02` | a black or one-colour screen |
| **SAYS** — OCR text matches the checkpoint's keywords | the *wrong* screen: a greeter where a desktop was due, an installer that never drew its first page |
| **CLEAN** — OCR text contains none of the forbidden strings | panics, emergency shells, a leftover passphrase prompt |
| **FRESH** (`distinct_from`) — the frame is not pixel-identical to an earlier stage's | a hung guest or stale framebuffer photographed again under a new stage name |
| **IDENTITY** (`regions`) — a crop of the frame says its keywords and/or matches shipped artwork by perceptual hash | the right screen with the wrong name, logo or wallpaper; another app's window where the expected one should be |

Outputs go next to the frames, so CI uploads them with the other evidence.
They are: TAP on stdout, `install-checkpoints-<desktop>.json`, a labelled
contact sheet `install-checkpoints-<desktop>.png`, and one `<frame>.ocr.txt`
per frame. With the transcript, you can diagnose a keyword failure. You do not
have to run an hour of QEMU again.

Each checkpoint in the JSON summary also carries an `outcome`, a stable
`reason` token and a human `detail` (and TAP prints
`# [<id>] outcome: <outcome> (<reason>)`):

| Outcome | Meaning | Reasons |
|---|---|---|
| `passed` | every assertion that applies ran and held | `checks-held` |
| `failed` | an assertion ran and did not hold | `frame-missing`, `frame-stale`, `frame-blank`, `keyword-missing`, `forbidden-text`, `region-keyword-missing`, `artwork-mismatch`, `artwork-asset-missing`, `artwork-asset-unreadable` |
| `blocked` | the frame exists but could not be judged: OCR produced no text, or a region could not be judged; or an earlier attempt of a `--retry` is unknown | `ocr-empty`, `region-ocr-unavailable`, `region-ocr-empty`, `pillow-unavailable`, `artwork-renderer-unavailable`, `variant-unknown`, `frame-unreadable`, `earlier-attempts-unknown` |
| `not-run` | an assertion was skipped because tesseract or ImageMagick is missing | `ocr-unavailable`, `render-unmeasured` |
| `unsupported` | blank or unreadable frame of a `needs_virgl` desktop on a host without virgl | `no-virgl` |
| `flaky` | passed, `unsupported` or `not-run` on a `--retry`, after an earlier attempt showed forbidden text | `passed-after-forbidden-text`, `forbidden-text-in-earlier-attempt` |

### Regions and artwork identity

Whole-frame keywords say which screen was reached, not whose. A checkpoint can
declare `regions`: boxes given as `[x, y, w, h]` fractions of the frame. Each
region can assert:

- `keywords`, OCR'd off the crop alone. A display name elsewhere on the screen
  cannot satisfy it.
- `artwork`, the 64-bit dHash of the crop against a file this repo ships
  (`asset`, repo-relative, `{variant}` substituted from `--variant`; PNG/JPEG
  through Pillow, SVG through `rsvg-convert`). The check passes when at most
  `max_distance` bits differ (0..31). `asset_box` crops the asset too, and
  `background` flattens a transparent mark.

Each region gets its own `outcome`/`reason` under `regions` in the checkpoint
record. The tool keeps its crop as `<frame>.region-<id>.png`. A region gets
`blocked` if tesseract, Pillow or the SVG renderer is missing. Empty OCR or
`{variant}` without `--variant` also gives this outcome. That never counts as
a pass. A required checkpoint enforces it as a failure.

Regions get `not-run` if the frame is missing, stale or blank. A failed region
fails the checkpoint even if other regions have outcome `blocked`. Regions
need Pillow on the host (`python3-pil`). The corpus, with swapped-logo,
swapped-wallpaper, wrong-name, stale-frame, wrong-window and OCR-unavailable
controls, is `tests/fixtures/install-checkpoints-v1/regions/`, which
`tests/test_install_checkpoints_regions.py` runs.

A required checkpoint never looks like a pass:

- `failed`, `blocked` and `flaky` are always enforced failures. The top-level
  `outcome` is then not `passed`. An optional `flaky` checkpoint is reported
  only.
- A forbid-only checkpoint can hold its CLEAN assertion on an empty
  transcript. It then gets a `required checkpoint judged` failure.
- A required `not-run` with no other failure exits 77, not 0.
- `unsupported` keeps the existing no-virgl policy: the script reports it but
  does not enforce it. A `--retry` with an earlier failure text or an unknown
  history is not `unsupported` (see below).

The installer's own pages are **not** asserted here. That is
`scripts/installer-walkthrough.py` against `tests/installer-screens.yaml`,
which drives the frontend with `sendkey` and OCRs each page as it steps
through. If the walkthrough ran in the same evidence directory, this summary
includes its `walkthrough-<desktop>.json`. Thus one artifact reports the whole
pipeline.

## Retries and the first failure

`iso-e2e.sh` captures again while a live session settles. It logs the verdict of
each run and passes `--retry` on every run after the first. With `--retry`, the
script reads the previous summary at its `--json` path. The new summary has an
`attempts` list: for each earlier attempt, the `id`, `outcome`, `reason`,
`detail`, `matched`, `forbidden`, `frames` and `kept_frames` of each checkpoint
that did not pass.

- A checkpoint that is now `passed`, `unsupported` or `not-run`, but had
  `failed`/`forbidden-text` before, is `flaky`. Its `detail` names the current
  verdict, the attempt and the text.
- An earlier `keyword-missing`, `frame-blank`, `frame-missing` or `ocr-empty`
  followed by a pass is normal settling, for example the KDE splash. It stays
  `passed`, and `attempts` keeps the history.
- A previous summary that is missing or not valid gives an attempt entry with
  the reason `previous-summary-missing` or `previous-summary-invalid`. A required
  checkpoint cannot be `passed`, `unsupported` or `not-run` after that: it is
  `blocked`, `earlier-attempts-unknown`, on this and every later retry.
- Without `--retry`, the script ignores any old file and `attempts` is empty.
- Each run removes the old summary before it judges. A run that crashes leaves
  no summary, so the next retry does not read an incomplete history.

The next capture overwrites a frame. So a `failed` or `blocked` checkpoint
copies its frames and OCR text to `attempt-<N>-<name>`, and lists them in
`kept_frames`. It makes one copy for each distinct checkpoint, reason and
forbidden text.

`first_failure` considers the required checkpoints that did not pass. It is the
earliest row with forbidden text, else the earliest row. `attempt` in it counts
from 1. The visual journey's own first failure takes precedence.

## Evidence classes

The summary has `evidence_class` and `image_digest` (null when absent). Set them
with `--evidence-class` (or `TUNAOS_EVIDENCE_CLASS`) and `--image-digest`.

| Class | Meaning |
|---|---|
| `unclassified` | the default; nothing was declared |
| `fixture` | composed or synthetic frames |
| `modified-canary` | a changed build, for example a dev ISO |
| `published-image` | a published image; needs `--image-digest sha256:<64 hex>` |
| `installed-media` | exact installed media; needs `--image-digest sha256:<64 hex>` |

`unclassified`, `fixture` and `modified-canary` are never proof of a shipped
system. The caller declares the class. It is not authenticated.

An unknown class, a bad digest or a missing required digest stops the run with
`Bail out!` and exit 78. With `--visual-journey`, the class is always
`modified-canary`, and a different declared class is refused.
`luks-e2e.yml` builds a dev ISO, so it declares `modified-canary`.

## Contract version

`tests/install-pipeline-screens.yaml` declares `schema_version: 1`. The script
reads only that version. On load, it rejects these errors with exit 78:

- a different version or no version
- an unknown key at the top level, in a checkpoint, in a region or in an
  artwork block
- a region box outside the frame, a region with neither keywords nor artwork,
  a duplicate region id, an artwork `max_distance` outside 0..31, or an asset
  that is absolute, leaves the repo or uses a placeholder other than
  `{variant}`
- a `distinct_from` id that is not an earlier checkpoint
- a desktop outside kde/gnome/cosmic/niri/xfce
- a phase or match mode that the script does not support
- a `required` value that is not a boolean
- a keyword or forbid entry that is not a non-blank string
- an empty per-desktop override
- a duplicate checkpoint id

For each error, it prints a
`Bail out! invalid checkpoint contract <file>: <path>: <problem>` line.
Before, each of those errors loaded and silently changed the assertions. For
example, a misspelt `keyword:` key removed the keyword assertion fully.

`regions` and `distinct_from` are optional keys added to version 1 without a
bump. A reader that predates them refuses any document that uses them, with
an unknown-key exit 78, so no consumer can silently skip them.

MEASURED/DERIVED provenance stays in YAML comments. The checked shape does not
include it. The positive and negative corpus is
`tests/fixtures/install-checkpoints-v1/`.
`tests/test_install_checkpoints_corpus.py` runs it.

## Receipt binding

Each run adds a `binding` object to the JSON summary:

| Field | Value |
|---|---|
| `source` | commit of the checkout |
| `harness_sha256`, `contract_sha256`, `iso_e2e_sha256`, `config_sha256` | sha256 of the checkpoint script, the contract, `scripts/iso-e2e.sh` and `tunaos.toml` |
| `run_id`, `attempt` | `GITHUB_RUN_ID`, `GITHUB_RUN_ATTEMPT` |
| `media_sha256` | `TUNAOS_E2E_MEDIA_SHA256`, which `iso-e2e.sh` computes once from the ISO it boots. The visual journey receipt records the same digest |
| `frame_sha256` | sha256 of each judged frame, by file name |
| `boot`, `session`, `cleanup` | `not-run`, unless the visual journey supplies the boot ID and the two outcomes |

A value that is not known is `null`. No value changes an outcome. A media digest
that is not 64 lowercase hex digits is refused with exit 78. Nothing
authenticates these digests, and a normal run never qualifies a published image.

## Redaction and the upload allowlist

`install-checkpoints.py` writes `[redacted]` in place of:

- the values of `TUNAOS_E2E_INSTALL_PASSWORD` and `TUNAOS_E2E_LUKS_PASS`, if
  they have 6 characters or more. `iso-e2e.sh` sets both. Case is ignored.
- private key blocks. A block with no `END` line is redacted to the end of its
  text.

This covers the `.ocr.txt` transcripts, their `attempt-<N>` copies, the JSON
summary, the visual journey receipt and the TAP output. The assertions read the
unredacted text. A redacted transcript is not reused as a cache: a retry reads
the frame again. The default test password is also the default test user name,
so that name shows as `[redacted]`.

`install-checkpoints.py <dir> --redact-logs` rewrites `serial.log`,
`live-serial.log`, `installed-serial.log`, `luks-evidence.log` and the
`visual-journey.*/*.log` files in the same way. All other bytes stay. It skips
absent files and symlinks, and removes a file that it cannot rewrite.
`luks-e2e.yml` runs it before the evidence bundle and the upload.

Pixels are not redacted: this is an accepted limit. Screenshots, crops, contact
sheets and timelapses rely on the secret-entry capture guard of the visual
journey, masked password fields and test-only credentials. A secret that OCR
reads wrongly, or with other spacing, stays in the text.

`tests/luks-evidence-upload-allowlist.yaml` lists the paths that the `Upload
LUKS evidence` step of `luks-e2e.yml` can upload.
`tests/test_luks_evidence_upload.py` fails when the step names another path, or
one that can pick up a disk image, an ISO, firmware or TPM state, a key or a
whole output directory. The one directory is the bundle from
`scripts/evidence-bundle.sh`. The test covers only that workflow step.

## Running it

`iso-e2e.sh` calls it automatically at the end of its `ready`, `ssh`,
`install` and `kickstart` (`--luks`) modes — advisory by default, a gate
(exit 9) with `E2E_CHECKPOINT_STRICT=1`. On any directory of evidence you
already have:

```bash
python3 scripts/install-checkpoints.py luks-out --variant marlin --flavor kde
```

It needs `tesseract` and ImageMagick. Without them, it does only presence and
render checks and says so. If a required checkpoint stays `not-run`, it exits
77. With `--strict`, it stops with 77 before it starts. Exit 78 means that the
contract is not valid.

## Opt-in one-image GNOME journey (#4103 / #4105)

This is a separate capability, not another prerequisite for plain installation
(#3797), fresh-account routing (#4092), or encrypted prompt qualification (#4090).
The existing `luks-e2e.yml` workflow exposes `visual_journey`, with an explicit
single `variant`, `flavor=gnome`, and exact `visual_index_digest` /
`visual_platform_digest` inputs. It rejects broad sweeps and an extra TPM boot
in this mode. The ordinary monthly/reusable lane keeps its existing scope.

The bounded source-backed starting profile is `yellowfin:gnome`: its canonical
Plymouth `tropical-fish.script` declares `FRAME_COUNT = 1`. A static splash is
therefore valid; animation is required only when the selected script declares
multiple frames. Other GNOME cells are individual runs, not inherited passes.
No published candidate has been qualified merely by adding this source path.
Supply the chosen published index/platform digests, rather than a moving tag:

```bash
VARIANT=yellowfin FLAVOR=gnome \
TUNAOS_E2E_VISUAL_JOURNEY=1 \
TUNAOS_VISUAL_IMAGE_REPOSITORY=ghcr.io/tuna-os/yellowfin \
TUNAOS_VISUAL_INDEX_DIGEST="$INDEX_DIGEST" \
TUNAOS_VISUAL_PLATFORM_DIGEST="$PLATFORM_DIGEST" \
scripts/iso-e2e.sh "$ISO_PATH" --luks --output "$FRESH_PRIVATE_OUTPUT"
```

The output directory must be empty, is made private, and gets an exclusive
ownership marker. The installed account is created by the existing installation
recipe; the journey never injects a compositor, enables SSH, changes sudo rules,
or writes wallpaper preferences. Existing-user preference behavior is explicitly
`not-run`, rather than inferred from this fresh account.

Sequence and evidence boundaries:

1. Disable and refuse bash tracing (`-x`) before any credential expansion,
   refusing execution if tracing is active with a caller password override, and
   protecting any configured `BASH_XTRACEFD`. Freeze and terminate the existing
   timelapse recorder **and its owned capture descendants**, checking the
   recorder PID/start identity and a monotonic termination deadline. A surviving
   observer blocks credential entry. Observers remain stopped for the rest of
   the run; no background recorder is resumed into a password screen. Arm the
   secret-entry capture guard before the LUKS helper runs; retain it on all
   failures so `screenshot installed-desktop-failed` cannot photograph the
   prompt. Require the helper's successful exit and its existing
   `NO_POWEROFF` success event (emitted only after passphrase/userspace checks),
   then keep the guard armed until logind proves the active graphical GDM
   session before pre-auth capture. No host-generated marker is injected into
   guest serial. The QEMU VNC server itself does not record frames; existing
   foreground VNC/screendump helpers are synchronous, not recording services.
2. Sample only actual QEMU early-boot frames, with bounded retries against the
   canonical centered artwork. Missing/unsupported capture stays required
   `not-run`/`blocked`, never a reused desktop or generated splash. For a declared
   animation, retain a second canonical frame and require different pixels.
   Read back the selected theme and exact booted-kernel initramfs hash
   (`/boot/initramfs-<kernel>.img`, else `/usr/lib/modules/<kernel>/initramfs.img`), compare
   theme/script/artwork bytes in that initramfs to canonical sources (the
   `.plymouth` file as source, or with the project name filled in), and compare
   its selected script plugin bytes to the installed image's plugin.
3. Observe logind's active graphical `Class=greeter` session, GDM account/UID,
   absence of an authenticated graphical user session, and the installed account's
   actual display name (`getent passwd` GECOS field), then retain the first
   pre-auth frame. The GDM central user card region asserts this observed user
   display name (the recipe normally sets `"TunaOS End To End"`); missing GECOS
   is blocked, not replaced with that default. Preserve the variant lettermark
   separately in the bottom region without inventing an OS label. Read the
   compiled GDM profile unprivileged with an isolated, temporary user config;
   this is **compiled-default evidence**, not a claim to have read GDM's private
   per-user overrides. Actual wordmark consumption additionally requires the
   separate rendered canonical-lettermark region.
4. Establish the actual **empty** password field through a final pre-secret
   readiness capture, then authenticate through the existing hardware-key path.
   Arm the foreground capture guard before the first credential key; unsupported
   keys abort without printing any credential character. The recipe containing
   both test secrets is kept outside the artifact directory and removed by the
   exit trap. Only after logind proves the intended active GNOME account/UID,
   `LockedHint=no`, and an unchanged boot ID may the adapter clear that guard
   and resume foreground captures. Authentication timeout/abort keeps the guard
   armed and does not take a failure screenshot of the secret-entry surface.
5. Read both fresh-session light/dark wallpaper keys and compare the consumed
   alias bytes with the selector's actual canonical winner:
   `<key>-gnome.jpg`, then `<key>-anime.jpg`, then `<key>.jpg`. Dismiss overview
   without changing settings and require matching pixels with GNOME's zoom
   geometry, not merely an installed file.
6. Open the installed **real** `gnome-control-center` About UI on the existing
   user's bus (`system about`, or the installed older `info-overview` panel).
   Trace `LOGO=tunaos` icon resolution: query and verify the actual consumed
   installed icon files (`/usr/share/icons/hicolor/scalable/apps/tunaos.svg` and
   `/usr/share/pixmaps/tunaos.svg`) by comparing their SHA256 hashes against
   the repo canonical About asset (`system_files/usr/share/tunaos/logos/{variant}.svg`).
   Both installed paths are required byte bindings, not alternative fallbacks.
   The OS name on About must be the installed `PRETTY_NAME`, and that name must
   start with the variant name of `tunaos.toml`. About must show `VERSION_ID`
   only when `PRETTY_NAME` carries it as a word of its own. Otherwise the
   summary records the installed `VERSION_ID` as not asserted on that page. An
   empty `NAME`, `PRETTY_NAME` or `VERSION_ID` is `blocked`.
   Missing `LOGO` or unavailable icons remain `blocked`; unsafe/noncanonical
   icon names and altered bytes fail. No missing identity defaults to `tunaos`.
   Require the owned Settings
   process to remain active while the actual product/version/mark regions are
   captured. No synthetic window, file viewer, new graphical session, fixture
   image, or security relaxation substitutes for the application. Stop the
   owned Settings unit and record any cleanup failure.

`--visual-journey` enables required `phase: visual` assertions in the existing
schema-1 screen contract; ordinary invocations exclude that phase. The
`visual_journey` field in `install-checkpoints-gnome.json` carries the operation
receipt (also retained as `visual-journey.json`), canonical/config/asset hashes,
actual installed `os-release`, canonical installed identity, boot/session
identity, exact ISO hash, installed platform digest and published index
membership, source/harness/schema/QEMU identities, run/attempt, retries, first
failure and cleanup. Final capture hashes must match this run's receipt.
Required missing, blocked, unsupported, stale or mismatched evidence cannot
finalize success. Cleanup updates the same summary after owned-process teardown;
a video sidecar or an empty failure list is not a success criterion.

The current workflow builds a dev ISO and uses an under-test installer, so its
receipt is explicitly `modified-canary`, **not published-image acceptance**.
The installed manifest must still equal the requested platform digest, and that
digest must belong to the requested published index. Record that exact slice,
not all variants, in #3381.

Runtime prerequisites remain real requirements: the installed image must expose
the harness's existing SSH transport, logind read properties, compiled GDM
profile and its assets, the authenticated user's graphical bus/systemd manager,
and an installed Settings About panel. The installed booted-kernel initramfs
must be readable with `lsinitrd`; private/missing initramfs or unavailable tools
remain blocked without a permission bypass. A missing display bus, unsupported
About panel, early application exit, or missing final paint is reported, never
replaced with a mock screenshot.

Host dependencies add Pillow, `rsvg-convert`, and `skopeo` to the existing
OCR/ImageMagick/PyYAML tools. The GNOME greeter and About mark regions follow
GNOME 50 at 1280x800 (see the receipt section below). That is layout
calibration, **not proof of an image**: retain a passing run before declaring the
published-image acceptance criteria satisfied. The existing
`test_install_checkpoints_regions.py` corpus covers artwork/region negatives;
its additional journey tests cover operation ordering, missing evidence,
authentication timeout, wrong consumed wallpaper, observer child termination,
and first-failure/cleanup preservation. `.github/workflows/test.yml` selects
these through its existing affected-path `tests/` pytest job. Those source
tests do not establish published-image runtime acceptance; the VM leg remains
separately dispatchable.


## Visual receipt of the image-installer lane (#4103)

`image-installer.yml` runs `scripts/installer-e2e/visual_receipt.py` for
`yellowfin:gnome` only, after stage 6 found a desktop. It reuses the
`visual-wallpaper`, `visual-about`, `visual-greeter` and `visual-splash`
checkpoints and their region checks. It writes `<boot>-visual-receipt.json` into the evidence artifact.

The class of this receipt is `modified-canary`. The same run builds the medium,
and the harness injects SSH access. It is not proof of a shipped image.

The receipt binds the medium, the booted and baseline digests, the boot ID and
the hashes of the harness, contract, config, assets and judged frames.

| Assertion | Status in this lane |
|---|---|
| wallpaper, About | captured and judged |
| cleanup | the About window stopped |
| image binding | same boot, expected digest, all bindings present |
| greeter | captured after a restart, before any login; bound to its own boot ID and digest |
| splash | frames of the greeter restart, and the theme, asset and plugin bytes in the built initramfs |
| login | typed at the greeter after its frame; not yet run in a VM |

The greeter restart comes after the session surfaces. The harness restarts the
installed system, answers the disk prompt if there is one, and takes the frame
when seat0 has a greeter. The greeter assertion itself types no login, changes no
setting and ends no session. A seat with a session and no greeter is `not-run`. A
seat that gets no greeter in time, or that a first-boot wizard holds, is
`blocked`. A wrong mark, a frame without the
account's name or another digest is `failed`. Stage 7 starts from this new boot,
so a guest that does not come back also fails stage 7.

This restart keeps its own recovery-key state, so stage 7 can still type the key.
On a TPM lane, a passphrase prompt here is recorded as `disk-passphrase-asked`
and printed as a warning. It changes no verdict.

### Login from the greeter

The lane types a login. This is not yet run in a VM.

After the greeter passed, and after the splash is judged, the harness chooses the
test account in GDM's list and types its password over QMP, as stage 5 does. It
adds no autologin, injects no session and changes no guest setting.

`login` is `passed` when logind shows an active graphical session of class `user`
on seat0 for the test account, its desktop is GNOME, and the boot ID and booted
digest are those of the greeter. The wait is 120 seconds.

| Outcome | When |
|---|---|
| `not-run` | the greeter did not pass, so no secret was typed |
| `blocked` | the login could not be typed, no session appeared in time, or logind gave no answer |
| `failed` | a session of another account or desktop, a changed boot ID or another digest |

No frame is taken from the password until the session is proven, and the screen
recording (`record`) repeats its last frame meanwhile. When the login is not
proven, the receipt takes no further frame and the recording of that lane stays
held. A proven login is followed by one frame of the session, which no check
judges. Stage 7 then starts from a boot with a logged-in session and restarts the
guest itself.

### Splash frames

Plymouth is up for seconds. A monitor of its own (`qmp-events.sock`) tells the
harness when the guest resets. From then, for up to 90 seconds, it takes a frame
every half second and keeps those that differ from the one before. Frames of the
shutdown are never taken. The disk prompt is still handled every 10 seconds, and
no frame is taken after the harness types a secret. SSH is not asked for the new
boot ID while frames are taken, because that call blocks. If the event monitor
fails, the harness stops the frames and asks for the new boot at once.

The splash row is bound to the boot ID of the restart. No new boot ID, or a
second guest reset, is `blocked`. Another boot ID after the theme and initramfs
check is `failed`.

The splash is judged with the same theme and initramfs check as the opt-in
journey. A frame must show the canonical artwork in the centre. A second,
different frame is needed only when the theme declares more than one. No
matching frame, no reset or an unreadable initramfs is `blocked`. Another theme,
other bytes in the initramfs, failure text or another digest is `failed`. The
splash changes no stage verdict and does not stop the greeter or stage 7.

Each surface gets captures for up to 120 seconds. Failure text on the screen is
`failed` at once. A surface that never paints, or an empty OCR transcript, is
`blocked`, not `failed`. All frames stay in the evidence, and the receipt keeps
the first unsuccessful result.

The receipt outcome is `passed` only when every assertion passed. It records no stage verdict and sets no exit code. A `failed`
or `blocked` assertion prints a warning. No receipt means that nothing was
proven. Only a qualification run (below) fails on the receipt.

### Qualification run

A dispatch of `image-installer.yml` with `visual_qualify=true` and
`cell=yellowfin:gnome` measures the `:testing` build. Any other cell stops the
run.

- The live layer of the medium is built from `yellowfin:gnome-testing`, read
  once to a digest and pinned (`MEDIUM_SOURCE_IMAGE`). The installed system
  still tracks `yellowfin:gnome`.
- The receipt records `source_ref` and `source_image`. Its class stays
  `modified-canary`.
- The run never publishes, whatever `publish` says.
- After the evidence upload, the job fails unless each booted lane has a receipt
  with outcome `passed` for that source. A missing receipt, or a `failed`,
  `blocked` or `not-run` assertion, fails it. Stage verdicts do not change.

```bash
gh workflow run image-installer.yml -f cell=yellowfin:gnome -f visual_qualify=true
```

[Run 52942411227](#run-52942411227-qualification) is the first qualification run.

### Mark regions

| Region | Box at 1280x800 | Source |
|---|---|---|
| greeter lettermark | the SVG's native size, centred, 44 px above the bottom, on `#222226` | the frames of run 52655278304, where the canonical asset matches at distance 0 |
| About mark | 128x128 at (698, 166), on `#fafafb` | GNOME 50 and GTK 4.22 source, and the About layout of run 52655278304; the frames of run 52942411227 pass with the yellowfin mark |

Run 52775386550 (below) is the first with a passing greeter, and run
52814314737 the first with a passing splash, and run 52942411227 the first
with a passing About mark.

GNOME 50 Settings shows `PRETTY_NAME` as the OS name. Ours is the variant name
alone (`Yellowfin`), and that stays: it is the declared visible identity. The
About assertion follows the installed `os-release` as in step 6 above. The
receipt records the installed `VERSION_ID` as not asserted on About, and never
as a verified visible version. See
[the failure record](ci-troubleshooting/failures/4103-gnome-about-bluefin-logo.md).

### Run 52575176467

This was the first VM run of the receipt: `yellowfin:gnome` amd64, CD-ROM and
USB lanes, booted digest `sha256:c8c4dd466f5d…`, class `modified-canary`. Both
lanes had the same results. No image is qualified.

| Assertion | Outcome | What the frames show |
|---|---|---|
| wallpaper | `passed` | the yellowfin wallpaper |
| About: product name | `passed` | "Yellowfin" |
| About: OS version | `failed` | "Operating System: Yellowfin"; no "10" on the visible page |
| About: mark | `failed` | the Bluefin wordmark, not the yellowfin mark |
| cleanup, image binding | `passed` | |
| splash, greeter | `not-run` | that harness had no capture |

Both About failures come from what the image shows, so the assertions stay as
they were. At that time no real frame had calibrated the About mark or greeter
regions. Run 52655278304 had the same About result, and its greeter failed on a
crop that cut the mark (see above). Stage 7
failed in `bootc switch`; see
[the failure record](ci-troubleshooting/failures/2026-12-29-yellowfin-gnome-switch-fsetxattr-einval.md).

### Run 52775386550

`yellowfin:gnome` amd64, CD-ROM and USB lanes, class `modified-canary`. It is not
proof of a shipped image. Booted digest `sha256:64b9a1b65f97…` (the medium's
build), kernel `6.12.0-281.el10`. Both lanes had the same outcomes.

The medium is built from `ghcr.io/tuna-os/yellowfin:gnome`. Its `v2` image has
that kernel, was built on 2026-12-19 from `2e9eb488b`, and so predates the About
fix (`cff9bcb21`). The tag was read after the run. The receipt's
`baseline_digest` is `:testing`, the stage 7 baseline, not the medium's source.

| Assertion | Outcome | Status | What the frames show |
|---|---|---|---|
| wallpaper | `passed` | proven | the yellowfin wallpaper in the session |
| About: product name | `passed` | proven | "Operating System: Yellowfin" |
| About: mark | `failed` | unproven | the Bluefin wordmark; the image predates the fix |
| cleanup, image binding | `passed` | proven | |
| greeter | `passed` | proven | "Tester" and the yellowfin lettermark, before any login |
| login from the greeter into the session | | not run | the lane typed no login in this run |
| splash | `failed` | unproven | the canonical fish (`cdrom` frame 013, `usb` frame 018) |

The splash `failed` on a harness fault: the check did not accept the `.plymouth`
file of a rebuilt initramfs. The artwork region passes on the two frames above
when it is run again on them. The theme and initramfs check has not passed in a
VM. See
[the failure record](ci-troubleshooting/failures/4103-splash-plymouth-rendered-initramfs.md).

The About fix reaches this lane when `yellowfin:gnome` holds a build that has
it. Stage 7 failed in `bootc switch`, a separate fault.

### Run 52814314737

`yellowfin:gnome` amd64 on `main`, CD-ROM and USB lanes, class
`modified-canary`. It is not proof of a shipped image. The medium is built from
`ghcr.io/tuna-os/yellowfin:gnome` (created 2026-12-19, revision `2e9eb48`),
which predates the About fix (`cff9bcb21`).

| Assertion | Outcome on both lanes | Status |
|---|---|---|
| wallpaper | `passed` | proven |
| greeter | `passed` | proven |
| splash | `passed` | proven |
| cleanup, image binding | `passed` | proven |
| About | `failed` (canonical mark, distance 32) | unproven |

`yellowfin:gnome-testing` (revision `4c05f95`, 2026-12-30) has the About fix.
Run 52942411227 (below) measured it. Login from the greeter into the session
is not run.

### Run 52942411227 (qualification)

`image-installer.yml` with `visual_qualify=true` on `main`
`fc6cb13a67e1eb3bf0db3b7a4cfc4a27f4c98bf3`, `yellowfin:gnome` amd64, CD-ROM and
USB lanes, attempt 1, no TPM. The Visual qualification gate passed. Both
receipts have outcome `passed`.

The class is `modified-canary`. The medium's live layer was built from the pinned
`:gnome-testing` digest, and the harness injects SSH access. It is not proof of a
shipped image.

| Receipt field | Value (both lanes) |
|---|---|
| `source_ref` | `ghcr.io/tuna-os/yellowfin:gnome-testing` |
| `source_image` | `ghcr.io/tuna-os/yellowfin@sha256:52f16dfaa1c5b96ac1950d034a7a3f3dca60e4fe4c8c8348e38fd5d6b870a15a` |
| `booted_digest` | `sha256:0f47c00b981853c093622ce50fd82e905098ff6f97bc0c6e9b2812740f315b6d` |
| `baseline_digest` | `sha256:52f16dfaa1c5b96ac1950d034a7a3f3dca60e4fe4c8c8348e38fd5d6b870a15a` |
| `medium_sha256` | `a7fb1bbbc762d5e9bc3c0ac8447d97a01b36c62f25a3f355b172a51a9237c899` |

| Boot ID | CD-ROM | USB |
|---|---|---|
| wallpaper and About | `f00bb121-0b18-4a6c-93d2-89829b057fe0` | `87b83b80-5f68-4f5c-b9db-4e7b0054f696` |
| greeter and splash | `343027f9-e451-4cd4-b2d3-c7cf8d0abcb3` | `bc0b1f52-2e54-47d7-8cd6-54199d0220bd` |

| Assertion | CD-ROM | USB | Status | What the frames show |
|---|---|---|---|---|
| wallpaper | `passed` | `passed` | proven | the yellowfin wallpaper in the session |
| About: product name and mark | `passed` | `passed` | proven | the yellowfin fish and "Operating System: Yellowfin" |
| cleanup, image binding | `passed` | `passed` | proven | |
| greeter | `passed` | `passed` | proven | "Tester" and the yellowfin lettermark, before any login |
| splash | `passed` | `passed` | proven | the canonical fish above the disk passphrase prompt (frame 018 and frame 031) |
| login from the greeter into the session | | | not run | the lane typed no login in this run |

The sha256 of each frame that a receipt names matches the file in the artifact.

- About took 2 attempts on both lanes. `first_failure`: "blocked: stale frame:
  identical to an earlier surface".
- The greeter took 2 attempts on both lanes. `first_failure`: "blocked: the
  surface never painted: screen does not say the keywords".
- Neither receipt has a `disk-passphrase-asked` note. That note is for TPM lanes,
  and these lanes had none, so the passphrase prompt is expected.
- The splash check kept 10 frames (CD-ROM) and 18 frames (USB). Only the last one
  matched the artwork. The others show firmware, the boot menu, kernel messages
  or a blank screen.
- `VERSION_ID` (10) is not asserted on About.

The wallpaper was read in the harness's test account only. Existing-user
behaviour is not run. All other variants, desktops and arm64 are not run.

The artifact `image-installer-yellowfin-gnome` of the run holds the receipts and
frames. It expires on 2027-01-09.

## Adding a desktop — the calibration procedure

Each desktop has its own keyword lists. The five installer frontends are
independent forks. The five display managers show almost no common text. Each
list in the contract has one of two labels:

- **MEASURED**: read off a real captured frame, with the run named.
- **DERIVED**: from headings measured against the frontends' source in
  `tests/installer-screens.yaml`, but not yet confirmed against a frame of that
  desktop.

To calibrate a list, change it from DERIVED to MEASURED:

1. Get frames for the desktop. Any run that captures them works:
   ```bash
   just iso marlin niri local niri 1          # dev ISO (ENABLE_SSHD=1)
   sudo ./scripts/iso-e2e.sh <iso> --ssh-only --output niri-out
   ```
   For the installed-system checkpoints you need a full `--luks` run.
2. Read what tesseract sees, not what the UI "says":
   ```bash
   tesseract niri-out/10-ready.png stdout --psm 6
   tesseract niri-out/10-ready.png stdout --psm 11   # sparse-text layout
   ```
3. Rewrite that desktop's list from the transcript, and record the measurement
   in the comment above it — variant, flavor, date, and which frame.
4. Only ever calibrate **down** to what a frame shows. Adding a keyword you
   have not seen on a frame makes the contract weaker in the one way that
   matters: it can then pass on a screen nobody has looked at.

Two rules the contract enforces (and `tests/pytest/test_install_checkpoints.py`
holds it to):

- **No bare short tokens.** Keywords are at least five characters and should be
  headings or prompts. `"next"` matches a button on nearly every page and OCR
  noise hits four-character strings by accident; `"install"` matches the word
  "Installer" in a titlebar, so it passes on a crashed installer whose window
  decoration is still drawn.
- **No product names.** The frontends use the variant's `distro_name` for their
  names. A keyword with "tunaos" would no longer match once the frontends use
  the correct names. The contract would then punish the fix.

## Promoting a desktop to a gate

`required: true` in the contract makes a checkpoint fatal *when the harness is
run in strict mode*; `checkpoint_strict` on `luks-e2e.yml` (and
`post-build-luks-e2e.yml`, which sets it for its cells) is what turns strict
mode on. The intended order for a new desktop:

1. DERIVED list, checkpoint advisory — the run reports what it saw.
2. One real frame per checkpoint; rewrite the list MEASURED.
3. Turn the cell strict, one desktop at a time, and leave it there.

`installed-desktop` is `required: false` for every desktop today for exactly
this reason: no captured frame has confirmed those word lists yet.

## Where it runs

| Workflow | Cells | Checkpoints |
|---|---|---|
| `post-build-luks-e2e.yml` (chained on Build Marlin) | `marlin:kde` per nightly build; all five desktops weekly | gate |
| `luks-e2e.yml` (monthly sweep, dispatch) | every variant x desktop | advisory unless `checkpoint_strict` |
| `luks-e2e.yml` with `visual_journey` | one explicitly named GNOME image/index/platform | required visual and state assertions; missing evidence fails |
| `iso-e2e.sh` locally | whatever you point it at | advisory unless `E2E_CHECKPOINT_STRICT=1` |
