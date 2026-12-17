# Image installer e2e

CI proves the hybrid medium boots, installs, and updates. It boots the
exact bytes as a CD and as a USB stick. It then runs the full install for
each cell of the nightly set, and publishes the medium of each cell that
passes. One standard applies to all desktops.
[WHAT-WE-CAN-PROVE.md](WHAT-WE-CAN-PROVE.md) says which cells have shown it.

## Cells

`scripts/installer-e2e/matrix.py` reads the resolved cells of
`scripts/lib/installer_medium.py`. The nightly run takes `--nightly`: every
cell of the website grid (the plain desktops on amd64), and one half of the
other supported amd64 cells (the hardware flavors, such as `-nvidia` and
`-hwe`). The half alternates by UTC day, so each hardware cell runs every
second night. A hardware flavor has its own medium: the medium boots and
installs the image of that flavor. The VM runs the same seven stages on it.
It cannot test the hardware. The three arm64-only cells (`gnome-asahi`,
`gnome-x13s`) have no lane and no published medium.

A workflow dispatch with a cell name takes any supported cell, promoted or
not. An empty dispatch takes the promoted cells. `installer-medium/docs/cells.md`
lists every cell and its status. A new supported cell joins the nightly run
with no workflow edit.

| Desktop of the cell | GUI input | Display |
|---|---|---|
| `gnome`, `tuna`, `pantheon`, `kde`, `xfce` | AT-SPI matchers | VGA |
| `brussels:xfce` | AT-SPI matchers | virgl |
| `cosmic`, `niri` | OCR fallback | virgl |

The desktop decides the input path, not the full flavor name:
`cosmic-nvidia` uses the OCR fallback as `cosmic` does. Cosmic and Niri have
no tested AT-SPI tree, and their compositors need a render node. The
Brussels XFCE session runs `xfwl4`, which also needs one. `GPU_FLAVORS` and
`GPU_CELLS` in `scripts/installer-e2e/matrix.py` name these cells. The
`bonito:xfce` cell runs LightDM on X11 and needs no render node.

## The hosted GPU path

A hosted runner has no GPU. The cells above still run on one, with this
setup in `image-installer.yml`:

1. The job installs `libegl1`, `libegl-mesa0`, `libgl1-mesa-dri` and
   `libgbm1`. With no `libEGL.so.1`, the QEMU display (`egl-headless`) aborts
   and the guest has no virgl.
2. The job loads the `vgem` kernel module when the runner has no render node.
   `vgem` gives QEMU `/dev/dri/renderD128`, and Mesa renders on it in software.
3. The job makes the render node writable by everyone, right before the e2e
   step. The step passes `--virgl` only when the node is writable, so a
   node with mode 0660 dropped `--virgl` without a message.
4. GPU cells boot OVMF from one file with its variables in RAM
   (`/usr/share/ovmf/OVMF.fd`). In runs with a variable write to a block device, the QEMU log held
   `eglMakeCurrent failed: EGL_BAD_ACCESS`. A niri install then froze at its
   last step. We suspect the write, and we did not prove it. With
   RAM variables, 4 of 4 lanes ran clean. Before it, about half of the runs
   froze.

The guest then reports `[drm] features: +virgl`. The harness fails a stage-1
screen that has one color. A record has a `display` field that names a host
display fault. The step `Record GPU/DRM capability` writes `gpu-preflight.txt`
with what the runner offered. Without virgl, `xfwl4` stopped with
`NoRenderNode` (run 46048824774), and the screen of niri stayed black (runs
45637943733 and 45651256265).

The baseline and candidate digests come from the published ref of the cell.
`bonito-rawhide:gnome` publishes as `bonito:gnome-rawhide`.

## The seven stages

1. Live boot.
2. Installer pages.
3. Install.
4. TPM unlock or recovery key.
5. First-boot setup.
6. Desktop plus `bootc status`.
7. `bootc switch` plus rollback.

Every stage runs on the USB lane and on the CD lane. The `boot` input picks
`usb`, `cdrom` or `both`. A stage that the harness cannot check reports
`unverified`, not `pass`. With one image digest, stage 7 writes
`todo: needs 2 digests`. Stage 4 passes only when the recovery key opens the
disk with the TPM token off.

The `tpm` input set to `false` runs the passphrase path instead. A GRUB cell
reads its configuration from a stub on the CD (`repart/iso-grub-stub.py`).

Stage 3 also proves a live file survives the install on btrfs cells. The
seed keeps the live session, so the file must persist. On EL10 cells the
reboot handoff is a TODO marker until #4908 and #4909 land.

## Run it from a branch

Add the label `run-installer-e2e` to a pull request that touches
`installer-medium/`, `tunaos.toml`, or the workflow file. The run starts
without a merge and never publishes. It runs one cell, `albacore:gnome`.
`workflow_dispatch` lists the workflow
only once its file is on the default branch.

## Publish

The nightly publishes each cell that passes all seven stages, on USB and on
CD (ADR 0018, decision update of 2026-12-17). A dispatch publishes nothing
unless you set `publish`. A pull request never publishes. The publish runs
in the job that built and booted the medium, so the bytes on `ghcr.io` are
the bytes that passed. It pushes the OCI layout from `chunk-publish.py`,
signs the digest with keyless cosign, attests the qualification receipt,
and pulls the digest back to check it.

| Tag | Example | Moves |
|---|---|---|
| `<variant>-<flavor>` | `ghcr.io/tuna-os/installer:albacore-gnome` | After each publish of the cell, to the newest digest that passed. A failed night leaves it where it was. |
| `<variant>-<flavor>-YYYYMMDD` | `ghcr.io/tuna-os/installer:albacore-gnome-20261218` | Never. The rollback anchor. |

The medium installs the bare `:<flavor>` image, which is the `:stable` ring
of ADR 0016, so the undated tag is the stable-ring medium. No medium is built
from `:<flavor>-testing` today. If one is, its tag is
`<variant>-<flavor>-testing`. A consumer pins the digest, not the tag:
`tacklebox write-medium` resolves the tag, then verifies the signature
against `image-installer.yml@refs/heads/main` and the receipt attestation.

Retention (`installer-medium/publish/retain-tags.py`) keeps five dated
tags for each cell: the newest five. It matches `<variant>-<flavor>-YYYYMMDD` exactly,
so `bonito-gnome` does not prune `bonito-gnome-nvidia`. It never deletes a
version that also carries the undated tag or a kept tag. It deletes the
cosign referrer index (`sha256-<hex>`) of each version it deletes. At about
4 GB per medium, 133 cells with five media each hold about 2.7 TB on ghcr.io.

## Cost

Each cell runs two boots in one job. The job budget caps a cell at 272
minutes. A job that passes takes 25-57 minutes.

The grid of 76 cells took about 7.5 hours at `max-parallel: 10` (run
50063937566), about one cell for each runner-hour. The nightly set is about 105 cells: about 10.5 hours at 10
runners, and about 4.2 hours at 25. Every supported amd64 cell (133) on
every night would take about 13 hours at 10, which is why the hardware
cells rotate. `NIGHTLY_ROTATION` in `matrix.py` sets the rotation.

## Local checks

Run the full loop with no KVM or root:

```bash
python3 scripts/installer-e2e/run_e2e.py --list-stages
python3 scripts/installer-e2e/run_e2e.py --dry-run --cell tromso:kde --medium out.iso
python3 -m pytest tests/test_installer_e2e_matchers.py tests/test_installer_e2e_harness.py -q
actionlint .github/workflows/image-installer.yml
```

VM boots, builds, and the publish path run in CI only.

## Stage timing and `--disk-cache` (tunaOS#5089)

Every run writes `disk_cache` ("none" when `--disk-cache` is unset) into
`results.json` and each `<boot>-stages.json`. The stage file also carries
`stage_seconds`: wall-clock seconds per stage, keyed by stage number
(`{"3": 412.7}` is the install). A stage that did not run has no key.

To measure whether `cache=unsafe` shortens the install, run one cell twice on
a KVM host, once with `--disk-cache none` and once with `--disk-cache unsafe`,
then compare `stage_seconds["3"]` of the two `<boot>-stages.json` files.

Result: **not run**. No KVM run has recorded both numbers yet.
