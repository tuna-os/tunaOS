"""tunaOS#5379: stage 6 does not pass a COSMIC session that has no panel.

What shipped: sailfin:cosmic passed stage 6 on both boots of image-installer
run 47052226564 (exit code 0). usb-6-desktop-status.png and
cdrom-6-desktop-status.png show only the wallpaper: no top panel, no dock.
`SHELL_PROCESSES` named shell processes for pantheon and xfce only, so a COSMIC
cell passed on its session record alone. yellowfin:cosmic and grouper:cosmic of
the same run show the panel ("Workspaces", "Applications", the clock) and the
dock, which cosmic-panel draws.

What the test holds: for the cosmic, cosmic-hwe and cosmic-nvidia flavors,
`missing_shell` names cosmic-panel when the user's processes are the
compositor, the wallpaper and the settings daemon only, and names nothing when
cosmic-panel runs too.

Falsification: behavioural. Remove the cosmic rows from `SHELL_PROCESSES` and
`missing_shell` returns [] for the session without a panel, which is the stage
6 pass of run 47052226564.
"""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"


def load(name):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, E2E / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


for _name in ("atspi_match", "qmp_input", "tree_dump", "stages", "ocr_fallback", "driver", "qmp_client", "proposed_hostname", "evidence_checks", "qemu_cmd", "guest_checks", "stage_walkers"):
    load(_name)
run_e2e = load("run_e2e")

# `ps -u tester -o args=` of a COSMIC session that draws only the wallpaper.
WALLPAPER_ONLY = (
    "/usr/lib/systemd/systemd --user\n"
    "cosmic-session\n"
    "cosmic-comp\n"
    "cosmic-bg\n"
    "cosmic-settings-daemon\n"
    "/usr/bin/pipewire\n"
)
FULL = WALLPAPER_ONLY + "cosmic-panel\ncosmic-panel-button com.system76.CosmicAppLibrary\n"


def test_a_cosmic_session_without_its_panel_is_no_desktop():
    for flavor in ("cosmic", "cosmic-hwe", "cosmic-nvidia"):
        assert run_e2e.missing_shell(flavor, WALLPAPER_ONLY) == ["cosmic-panel"], flavor


def test_a_cosmic_session_with_its_panel_passes():
    for flavor in ("cosmic", "cosmic-hwe", "cosmic-nvidia"):
        assert run_e2e.missing_shell(flavor, FULL) == [], flavor
