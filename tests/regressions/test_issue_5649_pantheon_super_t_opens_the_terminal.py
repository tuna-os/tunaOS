"""tunaOS#5649: on marlin:pantheon, Super+T opened no terminal.

iso-builder run 48433823821 logged in to marlin:pantheon and sent Super+T
three times; no terminal appeared. elementary OS binds Super+T with the
media-keys `terminal` key, which only Ubuntu's gnome-settings-daemon has
(ubuntu/media-keys-restore-terminal-keyboard-shortcut-schema.patch). Arch's
gnome-settings-daemon 51.1 has no such key, and Arch's pantheon-default-settings
deletes the line. io.elementary.settings-daemon's application-shortcuts key is
elementary's own replacement, but Arch ships the daemon's user unit disabled.

The test builds schema trees shaped like the two bases and runs the real
pantheon-terminal-shortcut.sh and the real contract function on them, with
GLib reading the compiled schemas.

Falsification: behavioural — on the Arch-shaped tree the contract fails until
the script has run; with the script's override or its unit link removed, the
contract fails again. Structural — remove the script call from
pantheon-session-setup.sh or configure-desktop-runtime.sh, the contract call
from the pantheon branch, or the override from icefish's pantheon.nix, and the
matching test fails.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build_scripts/desktop/pantheon-terminal-shortcut.sh"
CHECK = ROOT / "build_scripts/checks/verify-desktop-experience.sh"
UNIT = "io.elementary.settings-daemon.service"

# The keys the binding depends on, as the upstream schemas declare them.
GSD_ARCH = """<schemalist>
<schema id="org.gnome.settings-daemon.plugins.media-keys" path="/org/gnome/settings-daemon/plugins/media-keys/">
<key name="custom-keybindings" type="as"><default>[]</default></key>
</schema></schemalist>"""
# Ubuntu's patch adds `terminal`, default <Primary><Alt>t.
GSD_UBUNTU = """<schemalist>
<schema id="org.gnome.settings-daemon.plugins.media-keys" path="/org/gnome/settings-daemon/plugins/media-keys/">
<key name="custom-keybindings" type="as"><default>[]</default></key>
<key name="terminal" type="as"><default>['&lt;Primary&gt;&lt;Alt&gt;t']</default></key>
</schema></schemalist>"""
ESD = """<schemalist>
<schema path="/io/elementary/settings-daemon/applications/" id="io.elementary.settings-daemon.applications">
<key type="a(isa{sv}as)" name="application-shortcuts"><default>[]</default></key>
</schema></schemalist>"""
ELEMENTARY_OVERRIDE = (
    "[org.gnome.settings-daemon.plugins.media-keys:Pantheon]\nterminal=['<Super>t']\n"
)


def _tools():
    # The Unit Tests job installs libglib2.0-bin (.github/workflows/test.yml).
    # A skip here would hide the only behavioural check, so missing tools fail.
    missing = [t for t in ("glib-compile-schemas", "gsettings") if not shutil.which(t)]
    assert not missing, f"install GLib's tools to run this test: {missing}"


def _tree(tmp_path: Path, gsd: str, esd: bool, override: str = "") -> Path:
    root = tmp_path / "root"
    schemas = root / "usr/share/glib-2.0/schemas"
    schemas.mkdir(parents=True)
    (schemas / "org.gnome.settings-daemon.plugins.media-keys.gschema.xml").write_text(gsd)
    if esd:
        (schemas / "io.elementary.settings-daemon.gschema.xml").write_text(ESD)
        units = root / "usr/lib/systemd/user"
        units.mkdir(parents=True)
        (units / UNIT).write_text("[Install]\nWantedBy=gnome-session-initialized.target\n")
    if override:
        (schemas / "00_io.elementary.pantheon.gschema.override").write_text(override)
    subprocess.run(["glib-compile-schemas", str(schemas)], check=True)
    return root


def _env(root: Path) -> dict[str, str]:
    return {
        **os.environ,
        "GSETTINGS_SCHEMA_DIR": str(root / "usr/share/glib-2.0/schemas"),
        "XDG_DATA_DIRS": str(root / "nonexistent"),
        "TUNAOS_CONTRACT_ROOT": str(root),
    }


def _contract(root: Path) -> subprocess.CompletedProcess[str]:
    source = CHECK.read_text()
    match = re.search(
        r"^pantheon_terminal_shortcut_contract\(\) \{.*?^\}", source, re.MULTILINE | re.DOTALL
    )
    assert match, "the desktop gate has no Pantheon Super+T check"
    script = "set -euo pipefail\n" + match.group(0) + "\npantheon_terminal_shortcut_contract"
    return subprocess.run(
        ["/bin/bash", "-c", script], env=_env(root), capture_output=True, text=True, check=False
    )


def _shortcut(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), str(root)],
        env=_env(root),
        capture_output=True,
        text=True,
        check=False,
    )


def test_arch_base_gets_super_t(tmp_path):
    _tools()
    root = _tree(tmp_path, GSD_ARCH, esd=True, override="[org.gnome.desktop.interface:Pantheon]\n")
    before = _contract(root)
    assert before.returncode != 0, "an Arch-shaped tree with no binding passed the contract"
    assert "Super+T" in before.stderr

    result = _shortcut(root)
    assert result.returncode == 0, result.stderr
    value = subprocess.run(
        ["gsettings", "get", "io.elementary.settings-daemon.applications", "application-shortcuts"],
        env={**_env(root), "GSETTINGS_BACKEND": "memory", "XDG_CURRENT_DESKTOP": "Pantheon"},
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "(1, 'io.elementary.terminal'" in value and "['<Super>t']" in value, value
    link = root / "etc/systemd/user/gnome-session-initialized.target.wants" / UNIT
    assert os.readlink(link) == f"/usr/lib/systemd/user/{UNIT}"
    after = _contract(root)
    assert after.returncode == 0, after.stderr

    # Idempotent: a second run leaves the same, passing tree.
    assert _shortcut(root).returncode == 0
    assert _contract(root).returncode == 0


def test_binding_without_the_daemon_fails(tmp_path):
    _tools()
    root = _tree(tmp_path, GSD_ARCH, esd=True)
    assert _shortcut(root).returncode == 0
    (root / "etc/systemd/user/gnome-session-initialized.target.wants" / UNIT).unlink()
    result = _contract(root)
    assert result.returncode != 0
    assert UNIT in result.stderr


def test_ubuntu_base_keeps_elementarys_binding_only(tmp_path):
    # A second grab of <Super>t would open two terminals on gurnard.
    _tools()
    root = _tree(tmp_path, GSD_UBUNTU, esd=True, override=ELEMENTARY_OVERRIDE)
    assert _contract(root).returncode == 0
    result = _shortcut(root)
    assert result.returncode == 0, result.stderr
    assert not list((root / "usr/share/glib-2.0/schemas").glob("zz-tunaos-pantheon-terminal*"))
    assert not (root / "etc/systemd/user").exists()


def test_base_with_neither_key_fails_the_build(tmp_path):
    _tools()
    root = _tree(tmp_path, GSD_ARCH, esd=False)
    result = _shortcut(root)
    assert result.returncode != 0
    assert "application-shortcuts" in result.stderr


def test_both_pantheon_paths_run_the_script():
    for path in (
        "build_scripts/desktop/pantheon-session-setup.sh",
        "build_scripts/desktop/configure-desktop-runtime.sh",
    ):
        text = (ROOT / path).read_text()
        assert re.search(
            r"^\s*(bash\s+)?\S*pantheon-terminal-shortcut\.sh\"?\s*$", text, re.MULTILINE
        ), path


def test_pantheon_contract_branch_checks_super_t():
    branch = (
        CHECK.read_text()
        .split('case "$desktop" in', 1)[1]
        .split("\npantheon)", 1)[1]
        .split(";;", 1)[0]
    )
    assert re.search(r"^\s*pantheon_terminal_shortcut_contract\s*$", branch, re.MULTILINE)


def test_icefish_pantheon_binds_super_t():
    nix = (ROOT / "icefish/modules/desktops/pantheon.nix").read_text()
    assert "pkgs.pantheon.elementary-settings-daemon" in nix
    assert re.search(
        r"\[io\.elementary\.settings-daemon\.applications\]\s*\n\s*application-shortcuts=.*io\.elementary\.terminal.*<Super>t",
        nix,
    )
