#!/usr/bin/env python3
"""Matrix rows for image-installer.yml: the promoted medium cells, or one cell by name.

Usage: scripts/installer-e2e/matrix.py [--cell VARIANT:FLAVOR | --supported | --grid | --nightly [--day N]]

Reads the resolved cells of scripts/lib/installer_medium.py. With no option
the rows are the promoted cells, which is the nightly. `--cell` takes any
supported cell, promoted or not, and fails with the resolver's reason for an
unverified or headless one, and with a plain reason for a cell that builds
for arm64 only: the workflow has no arm64 lane. `--supported` lists every
supported cell. `--grid` lists the cells of the tunaos.org compatibility
grid: every supported amd64 cell whose flavor is a plain desktop, without
a hardware suffix (-nvidia, -hwe, -asahi and so on), which a VM cannot
test. `--nightly` is the scheduled run, which tests and publishes (ADR 0018,
decision update of 2026-12-17): every grid cell each night, plus one of
NIGHTLY_ROTATION slices of the other supported amd64 cells (the hardware
flavors), chosen by the UTC day number, so each of those cells gets a fresh
medium every NIGHTLY_ROTATION days. A hardware flavor has its own medium:
the medium installs and boots the image of that flavor, not the plain
desktop's. The VM runs the same seven stages on it; it cannot test the
hardware. The
desktop decides the input path, not the flavor: cosmic and niri have no
tested AT-SPI tree, so cosmic-nvidia uses the QEMU-key plus OCR fallback
(scripts/installer-e2e/ocr_fallback.py) as cosmic does. Prints
{"include": [...]} for fromJSON in the workflow.
"""

import argparse
import importlib.util
import json
import sys
import time
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

# Toolkits without a tested AT-SPI tree (shared/flow test contract rule 6).
OCR_FLAVORS = frozenset({"cosmic", "niri"})

# Cells whose compositor needs a DRM render node (tunaOS#4910): reuse the
# virgl GPU host path scripts/gpu-drm-preflight.sh proves out. niri needs a
# guest GPU that is not a software EGL device, and a hosted runner gives it
# one through virgl:
# - niri 26.04 src/backend/tty.rs (Tty::device_added) rejects any EGL device
#   whose extensions hold EGL_MESA_device_software (smithay EGLDevice::
#   is_software): `ensure!(!egl_device.is_software(), "software EGL renderers
#   are skipped")`. No config, debug option or environment variable skips it.
#   Plain virtio-vga is such a device (run 45637943733).
# - Hosted runner, virtio-vga-gl + egl-headless on vgem: the guest got no
#   virgl ("[drm] features: -virgl") while QEMU lacked libEGL.so.1 (runs
#   46016128757, 46008379629) or the e2e step dropped --virgl because udev
#   had reset the render node to 0660 (runs 46051637474, 46048362357). With
#   both fixed (tunaOS#5113), niri draws the live session and the installer
#   pages on a hosted runner (run 46054819530, usb-1-live-boot.png).
GPU_FLAVORS = frozenset({"cosmic", "niri"})


def load_policy():
    """The validated installer_medium policy from tunaos.toml."""
    spec = importlib.util.spec_from_file_location(
        "installer_medium_policy", ROOT / "scripts/lib/installer_medium.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def input_for(desktop):
    """ocr-fallback for toolkits without AT-SPI, atspi for the rest."""
    return "ocr-fallback" if desktop in OCR_FLAVORS else "atspi"


# Cells of a flavor that needs no GPU elsewhere. brussels:xfce runs xfwl4
# (smithay, Wayland) on GNOME OS. Without virgl Mesa renders with llvmpipe,
# whose EGL device has no DRM render node, and xfwl4 stops with
# `failed to initialize gpu err=NoRenderNode` (hosted run 46048824774, guest
# `[drm] features: -virgl`); with virgl on the hosted runner (vgem) it draws
# its desktop (run 46051990086, stages 1-6 in 46065150653). bonito:xfce runs
# LightDM/X11 and needs none.
#
# marlin:pantheon runs gala (mutter 51) as a Wayland compositor for the session
# and for the greeter (`gala --wayland`, X-LightDM-Session-Type=wayland): Arch
# has no X11 Pantheon session. Software GL does not draw Pantheon (gurnard,
# PANTHEON-BASES.md), so the cell takes the virgl path.
# wolffish:xfce is xfwl4 under greetd as well (tunaOS#5352). Without virgl,
# xfwl4 logged "failed to initialize gpu err=NoRenderNode" and "Failed to
# initialize primary GPU node" and exited; greetd restarted the session until
# it failed (image-installer run 48299169860, both lanes).
GPU_CELLS = frozenset({"brussels:xfce", "marlin:pantheon", "wolffish:xfce"})


# EL10 ships no LightDM, so its XFCE live session is greetd running
# `startxfce4 --wayland xfwl4` (build_scripts/desktop/xfce-greeter.sh), the same
# smithay compositor as brussels:xfce. Without virgl it never draws:
# yellowfin:xfce live-boot "no readiness stamp below $XDG_RUNTIME_DIR" on both
# lanes (run 46703632252). Fedora, Debian, Ubuntu and Arch XFCE use LightDM/X11.
EL10_BASES = ("quay.io/almalinuxorg/", "quay.io/centos-bootc/")


def el10_variants(primary):
    """Variant names whose base image is an EL10 bootc image."""
    return {
        name
        for name, variant in primary.get("variants", {}).items()
        if variant.get("base_image", "").startswith(EL10_BASES)
    }


def gpu_for(desktop, cell="", el10=frozenset()):
    """True when the cell compositor needs the virgl GPU host path."""
    if desktop == "xfce" and cell.partition(":")[0] in el10:
        return True
    return desktop in GPU_FLAVORS or cell in GPU_CELLS


def rows(cells, variants=None, el10=frozenset()):
    """Matrix rows for resolved installer_medium cell rows.

    `variants` is the set of variant names of tunaos.toml. A cell whose
    variant part is not one of them is a sibling image, which has no
    <flavor>-testing tag: the workflow reads its `image` instead.
    """
    out = []
    for cell in cells:
        name = cell["cell"]
        desktop = cell.get("desktop") or name.partition(":")[2].partition("-")[0]
        out.append(
            {
                "cell": name,
                "tag": name.replace(":", "-"),
                "desktop": desktop,
                "frontend": cell.get("frontend", desktop),
                "filesystem": cell["filesystem"],
                "bootloader": cell["bootloader"],
                "backend": cell["backend"],
                "secure_boot": cell.get("secure_boot") or "",
                "image": cell.get("image") or "",
                "sibling": variants is not None and name.partition(":")[0] not in variants,
                "promoted": bool(cell.get("promoted", True)),
                "secure_boot": cell.get("secure_boot") or "",
                "secure_boot_enroll": cell.get("secure_boot_enroll") or "",
                "input": input_for(desktop),
                "gpu": gpu_for(desktop, name, el10),
                "live_ready_timeout": cell.get("live_ready_timeout") or 300,
            }
        )
    return out


def is_grid_cell(cell):
    """True for a plain-desktop cell that boots on the amd64 runner."""
    flavor = cell["cell"].partition(":")[2]
    return "-" not in flavor and "amd64" in cell["architectures"]


# Each hardware cell (-nvidia, -hwe, ...) runs every NIGHTLY_ROTATION nights.
# Capacity, measured: the 76 grid cells took ~7.5 h at max-parallel 10 (run
# 50063937566), about one cell per runner-hour. All 133 amd64 supported cells
# every night is ~13 h at 10 and ~5.3 h at 25; grid plus half the hardware
# cells is ~105 cells, ~10.5 h at 10 and ~4.2 h at 25.
NIGHTLY_ROTATION = 2


def nightly(cells, day, rotation=NIGHTLY_ROTATION):
    """The grid cells, plus slice `day % rotation` of the other amd64 cells."""
    amd64 = [cell for cell in cells if "amd64" in cell["architectures"]]
    rest = sorted((cell for cell in amd64 if not is_grid_cell(cell)), key=lambda cell: cell["cell"])
    pick = {cell["cell"] for index, cell in enumerate(rest) if index % rotation == day % rotation}
    return [cell for cell in amd64 if is_grid_cell(cell) or cell["cell"] in pick]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--cell", default="", help="one supported cell, promoted or not")
    group.add_argument("--supported", action="store_true", help="every supported cell")
    group.add_argument("--grid", action="store_true", help="the plain-desktop amd64 cells of the website grid")
    group.add_argument("--nightly", action="store_true", help="the grid plus tonight's slice of the hardware cells")
    parser.add_argument("--day", type=int, default=None, help="day number of --nightly (default: UTC days since 1970)")
    args = parser.parse_args(argv)
    policy = load_policy()
    with open(ROOT / "tunaos.toml", "rb") as handle:
        primary = tomllib.load(handle)
    try:
        if args.cell:
            selected = [policy.cell(primary, args.cell)]
            if "amd64" not in selected[0]["architectures"]:
                # The workflow boots the medium under x86_64 QEMU on an amd64 runner.
                raise policy.MediumError(
                    f"cell {args.cell} builds for {selected[0]['architectures']} only; "
                    "image-installer.yml has no arm64 lane"
                )
        else:
            selected = policy.cells(primary, promoted_only=not (args.supported or args.grid or args.nightly))
            if args.grid:
                selected = [cell for cell in selected if is_grid_cell(cell)]
            elif args.nightly:
                day = args.day if args.day is not None else int(time.time()) // 86400
                selected = nightly(selected, day)
    except policy.MediumError as error:
        print(f"matrix: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"include": rows(selected, set(primary.get("variants", {})), el10_variants(primary))}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
