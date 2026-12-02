"""tunaOS#5333: GNOME Shell's welcome dialog must not cover the live installer.

hummingbird:gnome (gnome-shell 51, gnome-tour 50) booted the live session with
the Shell's modal welcome dialog ("check out the tour", Skip / Take Tour) over
gnome-setup's disk page. The install did not start in 20 steps on both lanes
(image-installer run 46935562710). The launcher set
welcome-dialog-last-shown-version with gsettings, but it runs from autostart,
after the Shell has already decided to show the dialog.

The GNOME frontend now installs a live-setup hook that writes a gschema
override for the key and compiles the schemas before the session starts.

Falsification: behavioural. The test runs the real dispatcher for gnome and
tuna, then runs the hook it wrote on a scratch root with a stub
glib-compile-schemas. Without the hook, or with a hook that writes another
value or compiles nothing, the test fails.
"""

from __future__ import annotations

import configparser
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DISPATCH = ROOT / "installer-medium/frontends/install-frontend.sh"
HOOK = "usr/lib/medium-live/live-setup.d/40-gnome-no-welcome-dialog"


def _payload(tmp_path: Path) -> Path:
    p = tmp_path / "payload/gnome-setup"
    for rel in (
        "usr/bin/gnome-setup",
        "usr/lib/systemd/user/gnome-setup.service",
        "usr/share/applications/org.gnome.Setup.desktop",
        "usr/share/polkit-1/rules.d/20-gnome-setup.rules",
        "usr/lib/gnome-setup/pages.conf",
    ):
        (p / rel).parent.mkdir(parents=True, exist_ok=True)
        (p / rel).write_text("")
    (p / "usr/bin/gnome-setup").chmod(0o755)
    return tmp_path / "payload"


def _hook(tmp_path: Path, desktop: str) -> Path:
    medium = tmp_path / "medium"
    medium.mkdir()
    subprocess.run(
        [str(DISPATCH), desktop, str(medium)],
        env={**os.environ, "MEDIUM_PAYLOAD": str(_payload(tmp_path))},
        check=True,
        capture_output=True,
    )
    hook = medium / HOOK
    assert hook.is_file() and hook.stat().st_mode & 0o111, f"{desktop}: no live-setup hook {HOOK}"
    return hook


def _run(hook: Path, tmp_path: Path, live: Path) -> Path:
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    log = tmp_path / "compiled"
    (stubs / "glib-compile-schemas").write_text(f'#!/bin/sh\necho "$1" >>"{log}"\n')
    (stubs / "glib-compile-schemas").chmod(0o755)
    subprocess.run(
        [str(hook), "liveuser"],
        env={"PATH": f"{stubs}:/usr/bin:/bin", "MEDIUM_LIVE_ROOT": str(live)},
        check=True,
        capture_output=True,
    )
    return log


@pytest.mark.parametrize("desktop", ["gnome", "tuna"])
def test_live_boot_sets_the_welcome_dialog_as_shown(tmp_path: Path, desktop: str) -> None:
    hook = _hook(tmp_path, desktop)
    live = tmp_path / "live"
    schemas = live / "usr/share/glib-2.0/schemas"
    schemas.mkdir(parents=True)
    (schemas / "org.gnome.shell.gschema.xml").write_text("<schemalist/>")
    log = _run(hook, tmp_path, live)

    overrides = sorted(schemas.glob("*.gschema.override"))
    assert overrides, "the hook wrote no gschema override"
    cfg = configparser.ConfigParser()
    cfg.read(overrides[-1])
    assert int(cfg["org.gnome.shell"]["welcome-dialog-last-shown-version"].strip("'")) >= 2**32 - 1
    # The override sorts last, so no image override wins over it.
    assert overrides[-1].name >= max(p.name for p in schemas.iterdir())
    assert log.read_text().split() == [str(schemas)], "the schemas were not compiled again"


def test_no_shell_schema_is_not_an_error(tmp_path: Path) -> None:
    hook = _hook(tmp_path, "gnome")
    live = tmp_path / "live"
    (live / "usr/share/glib-2.0/schemas").mkdir(parents=True)
    log = _run(hook, tmp_path, live)
    assert not log.exists()
    assert not list((live / "usr/share/glib-2.0/schemas").glob("*.override"))
