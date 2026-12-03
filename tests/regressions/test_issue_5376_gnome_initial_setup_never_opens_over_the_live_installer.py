"""tunaOS#5376: gnome-initial-setup opened over gnome-setup in the live session.

On grouper:gnome and gurnard:tuna (Ubuntu), the live user's first login started
/usr/libexec/gnome-initial-setup --existing-user. Its "Welcome" window and a
polkit privacy prompt covered the installer (image-installer run 47052226564:
grouper usb-3-step-17.png, gurnard cdrom-3-step-20.png and usb-2-stopped.png).
The first-login unit has ConditionPathExists=!%E/gnome-initial-setup-done and
the autostart file has AutostartCondition=unless-exists gnome-initial-setup-done.
The live user is a new account at each boot, and nothing wrote the marker.

The test holds that the live-setup hook of the GNOME and Tuna frontends writes
the marker into the live user's XDG config home, owned by that user, and that
the medium the installer copies holds no marker: the installed system keeps
gnome-initial-setup for its own first account.

Falsification: behavioural. The real hook runs against a fake live home, and the
test evaluates the condition of the first-login unit on that home with
systemd-analyze. Remove the marker write from installer-medium/frontends/gnome/live-settings
and test_the_live_user_has_the_gnome_initial_setup_marker fails: the condition
holds, so the unit would start.
"""
from pathlib import Path
import importlib.util
import os
import shutil
import subprocess

import pytest

HERE = Path(__file__).resolve().parent
MARKER = "gnome-initial-setup-done"
# Ubuntu gnome-initial-setup 46.3-1ubuntu3~24.04.2,
# /usr/lib/systemd/user/gnome-initial-setup-first-login.service.
FIRST_LOGIN_CONDITION = "ConditionPathExists=!{config}/gnome-initial-setup-done"


def _load_5260():
    path = HERE / "test_issue_5260_gnome_welcome_dialog_never_covers_the_live_installer.py"
    spec = importlib.util.spec_from_file_location("regression_5260", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


R5260 = _load_5260()


def first_login_unit_would_start(config_home: Path) -> bool:
    """Evaluate the first-login unit's condition with %E = config_home."""
    tool = shutil.which("systemd-analyze")
    assert tool, "systemd-analyze is needed to evaluate the unit condition"
    result = subprocess.run(
        [tool, "condition", FIRST_LOGIN_CONDITION.format(config=config_home)],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


@pytest.mark.parametrize("desktop", ["gnome", "tuna"])
def test_the_live_user_has_the_gnome_initial_setup_marker(tmp_path, desktop):
    root = R5260.frontend_root(tmp_path, desktop)
    env = R5260.glib_env(tmp_path)
    config = tmp_path / "home/.config"
    (tmp_path / "home").mkdir()
    assert first_login_unit_would_start(config), "the fixture home must start without the marker"
    result, home = R5260.run_hook(root, tmp_path, env)
    assert result.returncode == 0, result.stderr
    marker = home / ".config" / MARKER
    assert marker.is_file()
    assert marker.stat().st_uid == os.getuid()
    assert not first_login_unit_would_start(home / ".config")


@pytest.mark.parametrize("desktop", ["gnome", "tuna"])
def test_the_medium_ships_no_marker(tmp_path, desktop):
    root = R5260.frontend_root(tmp_path, desktop)
    assert not [p for p in root.rglob(MARKER)], "a marker in the medium reaches the installed system"
    assert not list(root.glob("etc/skel/**/*"))
