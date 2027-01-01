"""The niri image installs its config where niri reads it (tunaOS#5053).

niri reads ~/.config/niri/config.kdl, else /etc/niri/config.kdl. bonito:niri
shipped /usr/share/niri/config.kdl only, so an installed user got niri's
built-in default (alacritty/fuzzel/swaylock hints, no shell; pod run on medium
45828155977, usb-6-desktop-status.png), and verify-branding-niri.sh passed on
the /usr/share copy. The shipped config also had no binds block: a user with
it would have had no keys at all.

Falsification: drop niri-system-config.sh from the manifests, or accept
/usr/share/niri in verify-branding-niri.sh, or drop the binds block.
"""
import json
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "build_scripts/desktop/niri-system-config.sh"
CONFIG = ROOT / "system_files/usr/share/niri/config.kdl"
CHECK = ROOT / "build_scripts/checks/verify-branding-niri.sh"
SHELL_LINES = ('spawn-at-startup "waybar"', 'spawn-at-startup "swaync"',
               'spawn-at-startup "nm-applet"', 'spawn-at-startup "swaybg"')


def _sysroot(tmp_path, dms, programs=("foot", "xdg-terminal-exec")):
    root = tmp_path / "root"
    (root / "usr/share/niri").mkdir(parents=True)
    for source in CONFIG.parent.glob("*.kdl"):
        (root / "usr/share/niri" / source.name).write_text(source.read_text())
    if dms:
        (root / "usr/bin").mkdir(parents=True)
        for program in ("dms", *programs):
            (root / "usr/bin" / program).write_text("#!/bin/sh\n")
            (root / "usr/bin" / program).chmod(0o755)
        (root / "usr/lib/systemd/user").mkdir(parents=True)
        (root / "usr/lib/systemd/user/dms.service").write_text("[Unit]\n")
    subprocess.run(["bash", "-euc", f'source "{HOOK}"'], check=True,
                   env={"PATH": "/usr/bin:/bin", "TUNAOS_SYSROOT": str(root)})
    return root


@pytest.mark.parametrize("name", ["niri", "niri-arch"])
def test_every_niri_desktop_runs_the_hook(name):
    # tunaos.toml generates manifests/desktops/<name>.yaml (post_install).
    config = tomllib.loads((ROOT / "tunaos.toml").read_text())
    assert "niri-system-config" in config["desktops"][name]["after_install"]
    operations = json.loads((ROOT / "scripts/lib/desktop_operations.json").read_text())
    assert operations["after"]["niri-system-config"] == HOOK.name


def test_the_shipped_config_has_keys():
    text = CONFIG.read_text()
    assert len(re.findall(r"^binds\s*\{", text, re.M)) == 1
    for key in ("Mod+Shift+Slash", "Mod+T ", "Mod+D ", "Mod+Q "):
        assert key in text, key


def test_without_dms_the_config_is_copied_whole(tmp_path):
    root = _sysroot(tmp_path, dms=False)
    out = root / "etc/niri/config.kdl"
    assert out.read_text() == CONFIG.read_text()
    assert oct(out.stat().st_mode & 0o777) == "0o644"
    assert not (root / "etc/systemd/user").exists()


def test_with_dms_the_shell_is_dms(tmp_path):
    root = _sysroot(tmp_path, dms=True)
    text = (root / "etc/niri/config.kdl").read_text()
    for line in SHELL_LINES:
        assert line not in text, line
    assert "session-shell" not in text
    assert re.search(r"^binds\s*\{", text, re.M)
    assert 'spawn-at-startup "wl-paste"' in text
    link = root / "etc/systemd/user/graphical-session.target.wants/dms.service"
    assert link.is_symlink() and str(link.readlink()) == "/usr/lib/systemd/user/dms.service"


def _keys(text):
    """Key -> line, for each bind line of a niri config."""
    keys = re.findall(r"^    ([A-Za-z0-9+_]+)\b[^\n]*\{[^\n]*\}$", text, re.M)
    assert len(keys) == len(set(keys)), "niri refuses a key bound twice in one block"
    return {key: line for key, line in
            re.findall(r"^    ([A-Za-z0-9+_]+)\b([^\n]*\{[^\n]*\})$", text, re.M)}


def test_with_dms_the_keys_are_dms_keys(tmp_path):
    """Seven published niri images had no alacritty and two had no fuzzel, so
    Super+T and Super+D did nothing (run 51729036262). Falsification: leave
    niri's default lines between the shell-keys marks."""
    plain = _keys(CONFIG.read_text())
    text = (_sysroot(tmp_path, dms=True) / "etc/niri/config.kdl").read_text()
    keys = _keys(text)
    text = re.sub(r"^\s*//.*$", "", text, flags=re.M)
    assert set(plain) <= set(keys)
    started = set(re.findall(r'spawn(?:-at-startup)? "([^"]+)"', text))
    assert started == {"dms", "xdg-terminal-exec", "wl-paste"}
    assert "shell-keys" not in text and "@TERMINAL@" not in text
    for program in ("wpctl", "playerctl", "brightnessctl"):
        assert f'"{program} ' not in text, program


@pytest.mark.parametrize("programs, command, default", [
    (("foot", "ghostty", "xdg-terminal-exec"), "xdg-terminal-exec",
     "com.mitchellh.ghostty.desktop\nfoot.desktop\n"),
    (("alacritty", "foot", "xdg-terminal-exec"), "xdg-terminal-exec", "foot.desktop\nAlacritty.desktop\n"),
    (("ptyxis", "xdg-terminal-exec"), "xdg-terminal-exec", "org.gnome.Ptyxis.desktop\n"),
    (("ghostty", "foot"), "ghostty", None),
    (("ptyxis",), "ptyxis", None),
    (("alacritty",), "alacritty", None),
])
def test_super_t_starts_a_terminal_that_the_image_has(tmp_path, programs, command, default):
    # openSUSE's package ships a list without a terminal in it. The image kept that
    # list, and Super+T could open any terminal (sailfin run 51813183122).
    packaged = tmp_path / "root/usr/share/xdg-terminal-exec/xdg-terminals.list"
    packaged.parent.mkdir(parents=True)
    packaged.write_text("-footclient.desktop\n")
    root = _sysroot(tmp_path, dms=True, programs=programs)
    keys = _keys((root / "etc/niri/config.kdl").read_text())
    assert f'spawn "{command}"' in keys["Mod+T"]
    listed = root / "usr/share/xdg-terminal-exec/niri-xdg-terminals.list"
    assert (listed.read_text() if listed.exists() else None) == default


def test_every_niri_image_has_dms_and_a_terminal():
    """James's request of 2026-12-25: DMS on every niri image. Falsification:
    drop dux-shell from niri-arch, or the dms-build stage from sailfin."""
    config = tomllib.loads((ROOT / "tunaos.toml").read_text())
    desktops = config["desktops"]
    sections = {f"{name}.{family}": body for name in desktops if name.split("-")[0] == "niri"
                for family, body in desktops[name]["packages"].items() if family != "cachyos"}
    assert len(sections) >= 5
    # Debian trixie packages no quickshell or DMS (tunaOS#5938), so this section
    # has the waybar shell. No image with it may be promoted.
    debian = set(sections.pop("niri.apt")["required"])
    if not debian & {"dms", "dux-shell"}:
        for variant in ("flounder", "flounder-sid"):
            for flavor in config["variants"][variant]["flavors"]:
                if flavor["id"].split("-")[0] == "niri":
                    assert flavor.get("promotion_hold"), f"{variant}:{flavor['id']}"
    for name, body in sections.items():
        packages = set(body.get("required", [])) | {
            package for copr in body.get("copr", []) for package in copr["packages"]}
        assert packages & {"foot", "ptyxis", "alacritty"} or name == "niri.fedora", name
        for old in ("waybar", "swaybg"):
            assert old not in packages or packages & {"dms"}, f"{name}: {old}"
        if name == "niri.zypper":
            stage = (ROOT / "Containerfile.opensuse").read_text()
            assert "opensuse/build-dms.sh /dms" in stage
            assert "COPY --from=dms-build /dms/ /" in stage
        else:
            assert packages & {"dms", "dux-shell"}, name


def test_ghostty_is_the_default_terminal_where_the_base_has_a_current_one():
    """James's request of 2026-12-25. foot stays next to it: Ghostty needs
    OpenGL 4.3. Falsification: drop ghostty from one of the lists, or put foot
    first in niri-system-config.sh."""
    desktops = tomllib.loads((ROOT / "tunaos.toml").read_text())["desktops"]
    for name, family in (("niri-arch", "pacman"), ("niri", "zypper")):
        assert {"ghostty", "foot", "xdg-terminal-exec"} <= set(desktops[name]["packages"][family]["required"])
    fedora = desktops["niri"]["packages"]["fedora"]
    assert {"foot", "xdg-terminal-exec"} <= set(fedora["required"])
    assert all("ghostty" in repo["packages"] for repo in fedora["repos"])
    icefish = (ROOT / "icefish/modules/desktops/niri.nix").read_text()
    assert re.search(r'settings\.default = \[\s+"com\.mitchellh\.ghostty\.desktop"\s+"foot\.desktop"\s+\];', icefish)
    assert re.search(r"^    ghostty$", icefish, re.M)
    # Arch Linux ARM has no ghostty package: marlin's arm64 image keeps foot.
    installer = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
    assert re.search(r"_TD_NO_ALARM=\([^)]*\bghostty\b", installer)


def test_a_new_user_gets_no_dms_welcome_window(tmp_path):
    """bonito:niri run 46185028574 (usb-5-login.png): DMS's welcome window
    covered the installed desktop at the first login. Falsification: drop the
    /etc/skel marker from the hook."""
    # DankMaterialShell's path, and the path of DMS's newer releases.
    with_dms = _sysroot(tmp_path / "dms", dms=True)
    plain = _sysroot(tmp_path / "plain", dms=False)
    for marker in ("etc/skel/.config/DankMaterialShell/.firstlaunch", "etc/skel/.config/dms/.firstlaunch"):
        assert (with_dms / marker).is_file()
        assert not (plain / marker).exists()


def test_the_launcher_has_a_keyboard_shortcuts_entry(tmp_path):
    """The keys are easy to find without a modal at login: DMS's cheatsheet,
    else niri's hotkey overlay. Falsification: drop the entry from the hook."""
    for dms in (True, False):
        root = _sysroot(tmp_path / str(dms), dms=dms)
        text = (root / "usr/share/applications/org.tunaos.NiriShortcuts.desktop").read_text()
        assert "Name=Keyboard Shortcuts\n" in text
        assert "dms ipc call keybinds toggle niri" in text
        assert "niri msg action show-hotkey-overlay" in text


def test_the_first_login_opens_no_hotkey_overlay(tmp_path):
    """bonito:niri run 46180862395 (usb-6-desktop-status.png): niri's "Important
    Hotkeys" overlay covered the DMS welcome window at the first login.
    Falsification: drop the hotkey-overlay node from the shipped config."""
    for dms in (True, False):
        text = (_sysroot(tmp_path / str(dms), dms=dms) / "etc/niri/config.kdl").read_text()
        assert len(re.findall(r"^hotkey-overlay\s*\{\s*skip-at-startup\s*\}", text, re.M)) == 1


def test_the_check_accepts_only_paths_niri_reads():
    text = CHECK.read_text()
    block = text[text.index('echo "== compositor defaults =="'):text.index('echo "== session registration =="')]
    assert "/usr/share/niri/config.kdl" not in block
    assert "/etc/niri/config.kdl" in block and "binds" in block
    assert "dms.service" in block


def test_sailfin_keeps_app_settings_where_dms_writes_them():
    # Tumbleweed splits dconf's GSettings module off. Without it a GTK app never
    # sees the dark mode that DMS writes (run 51736685820: light apps, dark bar).
    config = tomllib.loads((ROOT / "tunaos.toml").read_text())
    zypper = config["desktops"]["niri"]["packages"]["zypper"]["required"]
    assert "gsettings-backend-dconf" in zypper
