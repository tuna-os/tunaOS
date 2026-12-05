"""tunaOS#5376: gnome-initial-setup opened over gnome-setup in the live session.

On grouper:gnome and gurnard:tuna (Ubuntu), the live user's login started
/usr/libexec/gnome-initial-setup. Its "Welcome" window and a polkit privacy
prompt covered the installer (image-installer run 47052226564: grouper
usb-3-step-17.png, gurnard cdrom-3-step-20.png and usb-2-stopped.png).
Two user units start it. gnome-initial-setup-first-login.service
(--existing-user) runs while $XDG_CONFIG_HOME/gnome-initial-setup-done is
missing. Ubuntu 26.04 adds gnome-initial-setup-upgrade-login.service
(--upgrade-user), which runs when that marker exists and
gnome-initial-setup/upgrade-26.04-done does not: with only the marker,
grouper:gnome showed the same window in upgrade-user mode (run 47130816973).

The test holds that, after the live-setup hook of the GNOME and Tuna frontends,
neither unit of the image can start for the live user: each is masked in the
live user's home, or its conditions fail. It also holds that the medium the
installer copies holds no marker and no mask, so the installed system keeps
gnome-initial-setup for its own first account.

Falsification: behavioural. The real hook runs against a fake image root with
the units of gnome-initial-setup 50.0-0ubuntu7.2 (Ubuntu 26.04) and a fake live
home. The test evaluates each unit's conditions with systemd-analyze and looks
for the mask. Remove the marker write and the mask loop from
installer-medium/frontends/gnome/live-settings and
test_no_gnome_initial_setup_unit_starts_for_the_live_user fails for both units;
remove only the mask loop and it fails for the upgrade-login unit.
"""
from pathlib import Path
import importlib.util
import os
import shutil
import subprocess

import pytest

HERE = Path(__file__).resolve().parent
MARKER = "gnome-initial-setup-done"

# The user units of gnome-initial-setup 50.0-0ubuntu7.2 (Ubuntu 26.04,
# /usr/lib/systemd/user), without the comment lines.
UNITS = {
    "gnome-initial-setup-first-login.service": """[Unit]
Description=GNOME Initial Setup
BindsTo=gnome-session.target
After=gnome-session.target
ConditionPathExists=!%E/gnome-initial-setup-done
ConditionUser=!@system
ConditionEnvironment=XDG_SESSION_CLASS=user

[Service]
Type=oneshot
ExecStart=/usr/libexec/gnome-initial-setup --existing-user
Restart=no
""",
    "gnome-initial-setup-upgrade-login.service": """[Unit]
Description=GNOME Initial Setup
BindsTo=gnome-session.target
After=gnome-session.target
ConditionPathExists=%E/gnome-initial-setup-done
ConditionPathExists=!%E/gnome-initial-setup/upgrade-26.04-done
ConditionUser=!@system
ConditionEnvironment=XDG_SESSION_CLASS=user

[Service]
Type=oneshot
ExecStart=/usr/libexec/gnome-initial-setup --upgrade-user
Restart=no
""",
}


def _load_5260():
    path = HERE / "test_issue_5260_gnome_welcome_dialog_never_covers_the_live_installer.py"
    spec = importlib.util.spec_from_file_location("regression_5260", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


R5260 = _load_5260()


def image_root(tmp_path, desktop):
    root = R5260.frontend_root(tmp_path, desktop)
    units = root / "usr/lib/systemd/user"
    units.mkdir(parents=True, exist_ok=True)
    for name, text in UNITS.items():
        (units / name).write_text(text)
    return root


def would_start(name: str, config_home: Path) -> bool:
    """The unit starts for the user: not masked there, and its path conditions hold."""
    mask = config_home / "systemd/user" / name
    if mask.is_symlink() and os.readlink(mask) == "/dev/null":
        return False
    tool = shutil.which("systemd-analyze")
    assert tool, "systemd-analyze is needed to evaluate the unit conditions"
    conditions = [
        line.replace("%E", str(config_home))
        for line in UNITS[name].splitlines()
        if line.startswith("ConditionPathExists=")
    ]
    result = subprocess.run([tool, "condition", *conditions], capture_output=True, text=True)
    return result.returncode == 0


@pytest.mark.parametrize("desktop", ["gnome", "tuna"])
def test_no_gnome_initial_setup_unit_starts_for_the_live_user(tmp_path, desktop):
    root = image_root(tmp_path, desktop)
    env = R5260.glib_env(tmp_path)
    (tmp_path / "home").mkdir()
    assert would_start("gnome-initial-setup-first-login.service", tmp_path / "home/.config")
    result, home = R5260.run_hook(root, tmp_path, env)
    assert result.returncode == 0, result.stderr
    config = home / ".config"
    started = [name for name in UNITS if would_start(name, config)]
    assert not started, f"gnome-initial-setup would start for the live user: {started}"
    assert (config / MARKER).stat().st_uid == os.getuid()


def test_a_unit_that_does_not_start_the_wizard_is_not_masked(tmp_path):
    root = image_root(tmp_path, "gnome")
    (root / "usr/lib/systemd/user/gnome-initial-setup-copy-worker.service").write_text(
        "[Service]\nExecStart=/usr/libexec/gnome-initial-setup-copy-worker\n")
    env = R5260.glib_env(tmp_path)
    (tmp_path / "home").mkdir()
    result, home = R5260.run_hook(root, tmp_path, env)
    assert result.returncode == 0, result.stderr
    assert not (home / ".config/systemd/user/gnome-initial-setup-copy-worker.service").exists()


@pytest.mark.parametrize("desktop", ["gnome", "tuna"])
def test_the_medium_ships_no_marker_and_no_mask(tmp_path, desktop):
    root = R5260.frontend_root(tmp_path, desktop)
    assert not list(root.rglob(MARKER)), "a marker in the medium reaches the installed system"
    assert not list(root.glob("etc/skel/**/*"))
    masks = [p for p in root.rglob("gnome-initial-setup*") if p.is_symlink()]
    assert not masks, f"a mask in the medium reaches the installed system: {masks}"
