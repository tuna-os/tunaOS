"""tunaOS#5260: the GNOME Welcome dialog covered gnome-setup on the medium.

On bonito:gnome and wahoo:gnome, gnome-shell opened "Welcome to <name> / Skip /
Take Tour" over gnome-setup at live boot. The e2e walk could not focus the disk
row (atspi_error) and stopped at Disk Selection after 20 steps (image-installer
run 46703632252, usb-1-live-boot.png). The autostart launcher set
welcome-dialog-last-shown-version with gsettings, after gnome-shell had read it.

The test holds that the GNOME frontend gives the live user the value in a dconf
database before the display manager starts, and that GSettings reads it from
the compiled schema with the key's type (s), as gnome-shell does. It also holds
that the medium ships no system default for the key: the installer copies the
medium, so a system default would reach every installed system.

Falsification: behavioural. The real frontend hook runs against a compiled
schema and the real dconf. A value of the wrong type (an unquoted number for
the type-s key) reads back as the default '' and the hook fails;
test_a_value_of_the_wrong_type_fails_the_hook mutates the keyfile into that
shape. Revert install.sh to the launcher-time gsettings call and
test_the_frontend_installs_the_boot_hook fails (no hook, no keyfile).
"""
from pathlib import Path
import os
import re
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
MEDIUM = ROOT / "installer-medium"
DISPATCH = MEDIUM / "frontends/install-frontend.sh"
HOOK = "usr/lib/medium-live/live-setup.d/40-gnome-live-settings"
KEYFILE = "usr/share/medium-live/dconf/gnome-live.d/50-gnome-live"
SETUP_UNIT = MEDIUM / "live/usr/lib/systemd/system/medium-live-setup.service"

# Key types of the upstream schemas: gnome-shell data/org.gnome.shell.gschema.xml.in
# (welcome-dialog-last-shown-version type="s"), gsettings-desktop-schemas
# org.gnome.desktop.session (idle-delay type="u"), and gnome-settings-daemon
# org.gnome.settings-daemon.plugins.power (sleep-inactive-*-type, enum).
SCHEMAS = """<schemalist>
  <enum id="org.gnome.settings-daemon.GsdPowerActionType">
    <value nick="blank" value="0"/><value nick="suspend" value="1"/>
    <value nick="shutdown" value="2"/><value nick="hibernate" value="3"/>
    <value nick="interactive" value="4"/><value nick="nothing" value="5"/>
    <value nick="logout" value="6"/>
  </enum>
  <schema id="org.gnome.shell" path="/org/gnome/shell/">
    <key name="welcome-dialog-last-shown-version" type="s"><default>''</default></key>
  </schema>
  <schema id="org.gnome.desktop.session" path="/org/gnome/desktop/session/">
    <key name="idle-delay" type="u"><default>300</default></key>
  </schema>
  <schema id="org.gnome.settings-daemon.plugins.power" path="/org/gnome/settings-daemon/plugins/power/">
    <key name="sleep-inactive-ac-type" enum="org.gnome.settings-daemon.GsdPowerActionType"><default>'suspend'</default></key>
    <key name="sleep-inactive-battery-type" enum="org.gnome.settings-daemon.GsdPowerActionType"><default>'suspend'</default></key>
  </schema>
</schemalist>
"""


def fake_gnome_payload(tmp_path):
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
    # The gnome frontend installs our installer instead; the hook is the same.
    rune = tmp_path / "payload/gnome-rune/usr/bin/bootc-installer-gnome"
    rune.parent.mkdir(parents=True, exist_ok=True)
    rune.write_text("")
    rune.chmod(0o755)
    return tmp_path / "payload"


def frontend_root(tmp_path, desktop="gnome"):
    root = tmp_path / "root"
    root.mkdir()
    subprocess.run(
        [str(DISPATCH), desktop, str(root)],
        env={**os.environ, "MEDIUM_PAYLOAD": str(fake_gnome_payload(tmp_path))},
        check=True,
        capture_output=True,
    )
    return root


def glib_env(tmp_path):
    """The system GLib tools with the dconf GSettings backend, as on the image."""
    path = "/usr/bin:/bin"
    tools = {t: shutil.which(t, path=path) for t in ("glib-compile-schemas", "gsettings", "dconf")}
    # Fail, not skip: without dconf the hook exits early and the wrong-type
    # case would pass for the wrong reason.
    assert all(tools.values()), f"GLib/dconf tools unavailable (install libglib2.0-bin dconf-cli): {tools}"
    schemas = tmp_path / "schemas"
    schemas.mkdir()
    (schemas / "medium-test.gschema.xml").write_text(SCHEMAS)
    subprocess.run([tools["glib-compile-schemas"], "--strict", str(schemas)], check=True)
    profile = tmp_path / "dconf-profile"
    profile.write_text("user-db:user\n")
    env = {
        "PATH": path,
        "GSETTINGS_SCHEMA_DIR": str(schemas),
        "XDG_DATA_DIRS": str(tmp_path / "no-data"),
        "GSETTINGS_BACKEND": "dconf",
        "DCONF_PROFILE": str(profile),
        "XDG_RUNTIME_DIR": str(tmp_path / "runtime"),
    }
    (tmp_path / "runtime").mkdir(mode=0o700)
    probe = subprocess.run([tools["gsettings"], "get", "org.gnome.shell", "welcome-dialog-last-shown-version"],
                           env={**env, "XDG_CONFIG_HOME": str(tmp_path / "probe")}, capture_output=True, text=True)
    assert probe.returncode == 0, f"gsettings cannot read the fixture schema: {probe.stderr}"
    # GLib falls back to the memory backend, with only a warning, when the
    # dconf GIO module is missing; then nothing the hook compiles is read back.
    assert "memory" not in probe.stderr.lower(), (
        f"GSettings has no dconf backend (install dconf-gsettings-backend): {probe.stderr}")
    return env


def run_hook(root, tmp_path, env):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    user = subprocess.run(["id", "-un"], capture_output=True, text=True, check=True).stdout.strip()
    return subprocess.run(
        [str(root / HOOK), user],
        env={**env, "MEDIUM_LIVE_ROOT": str(root), "MEDIUM_LIVE_HOME": str(home)},
        capture_output=True,
        text=True,
    ), home


def read_back(env, home, schema, key):
    return subprocess.run(
        ["gsettings", "get", schema, key],
        env={**env, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")},
        capture_output=True, text=True, check=True,
    ).stdout.strip()


@pytest.mark.parametrize("desktop", ["gnome", "tuna"])
def test_the_frontend_installs_the_boot_hook(tmp_path, desktop):
    root = frontend_root(tmp_path, desktop)
    assert (root / HOOK).stat().st_mode & 0o111
    assert (root / KEYFILE).is_file()
    listed = (root / f"usr/share/medium-live/payload.d/{desktop}.list").read_text().split()
    assert f"/{HOOK}" in listed and f"/{KEYFILE}" in listed
    # No system default: the medium is the installed system.
    assert not list(root.glob("usr/share/glib-2.0/schemas/*"))
    assert not list(root.glob("etc/dconf/db/*"))
    # The hook runs before the display manager starts gnome-shell.
    assert re.search(r"^Before=.*\bdisplay-manager\.service\b", SETUP_UNIT.read_text(), re.M)
    assert re.search(r"^Before=.*\bgdm\.service\b", SETUP_UNIT.read_text(), re.M)


def test_the_live_user_reads_the_values_through_the_compiled_schema(tmp_path):
    root = frontend_root(tmp_path)
    env = glib_env(tmp_path)
    result, home = run_hook(root, tmp_path, env)
    assert result.returncode == 0, result.stderr
    assert (home / ".config/dconf/user").stat().st_size > 0
    assert read_back(env, home, "org.gnome.shell", "welcome-dialog-last-shown-version") == "'4294967295'"
    assert read_back(env, home, "org.gnome.desktop.session", "idle-delay") == "uint32 0"
    for key in ("sleep-inactive-ac-type", "sleep-inactive-battery-type"):
        assert read_back(env, home, "org.gnome.settings-daemon.plugins.power", key) == "'nothing'"


def test_a_value_of_the_wrong_type_fails_the_hook(tmp_path):
    root = frontend_root(tmp_path)
    env = glib_env(tmp_path)
    keyfile = root / KEYFILE
    text = keyfile.read_text()
    broken = re.sub(r"^welcome-dialog-last-shown-version=.*$", "welcome-dialog-last-shown-version=4294967295",
                    text, flags=re.M)
    assert broken != text
    keyfile.write_text(broken)
    result, home = run_hook(root, tmp_path, env)
    assert result.returncode != 0
    assert read_back(env, home, "org.gnome.shell", "welcome-dialog-last-shown-version") == "''"
