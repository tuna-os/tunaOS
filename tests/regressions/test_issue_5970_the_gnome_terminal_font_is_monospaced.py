"""tunaOS#5970: the GNOME terminal font was configured but not installed.

yellowfin:gnome and albacore:gnome set monospace-font-name to "Adwaita Mono 11"
and shipped no Adwaita Mono, so `fc-match "Adwaita Mono"` answered Noto Sans, a
proportional font, and terminal text had wide gaps between the letters. The
published package manifests (<flavor>-linux-amd64.packages on GHCR, read
2026-12-22) also had no Adwaita Mono in skipjack and wahoo gnome and tuna,
yellowfin and albacore tuna, hummingbird gnome and sailfin tuna.

Falsification: behavioural for the contract and the apt override (the real
functions run against a fake image: a missing font, a proportional answer);
structural for the package lists (remove adwaita-mono-fonts from one list in
tunaos.toml and its case fails).
"""
import json
import os
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "build_scripts/checks/verify-desktop-experience.sh"
HOOK = ROOT / "build_scripts/desktop/apt-monospace-font.sh"
CONFIG = tomllib.loads((ROOT / "tunaos.toml").read_text())
# The package that holds Adwaita Mono, by package family. pacman and emerge get
# it as a dependency; Debian and Ubuntu do not package it (see HOOK).
MONO = {"apk": "adwaita-fonts", "zypper": "adwaita-fonts"} | dict.fromkeys(
    ("el10", "fedora", "rawhide", "eln", "hummingbird"), "adwaita-mono-fonts"
)


def required(section):
    names = set(section.get("required", []))
    for group in section.get("include", []):
        names |= required(CONFIG["package_groups"][group])
    return names


CELLS = [
    (desktop, base)
    for desktop in ("gnome", "tuna")
    for base in CONFIG["desktops"][desktop]["packages"]
    if base in MONO
]


@pytest.mark.parametrize("desktop, base", CELLS)
def test_the_list_names_the_font(desktop, base):
    assert MONO[base] in required(CONFIG["desktops"][desktop]["packages"][base])


def helpers():
    lines = CHECK.read_text().splitlines()
    return "\n".join(lines[lines.index("# contract-helpers: begin"):lines.index("# contract-helpers: end")])


def run_check(tmp_path, *, fonts, settings, sessions, **env):
    """fonts: family -> (answer, spacing); settings: XDG_CURRENT_DESKTOP -> value."""
    tools = tmp_path / "bin"
    tools.mkdir()
    for tool in ("sed", "head"):
        (tools / tool).symlink_to(shutil.which(tool))
    cases = "\n".join(f"'{k}') echo \"'{v}'\" ;;" for k, v in settings.items())
    (tools / "gsettings").write_text(f'#!/bin/bash\ncase "$XDG_CURRENT_DESKTOP" in\n{cases}\n*) exit 1 ;;\nesac\n')
    cases = "\n".join(f"'{k}') printf '%s' '{a}|{s}' ;;" for k, (a, s) in fonts.items())
    # fontconfig always answers; a missing font gets the default family.
    (tools / "fc-match").write_text(f'#!/bin/bash\ncase "$3" in\n{cases}\n*) printf "%s" "Noto Sans|" ;;\nesac\n')
    for tool in ("gsettings", "fc-match"):
        (tools / tool).chmod(0o755)
    entries = tmp_path / "usr/share/wayland-sessions"
    entries.mkdir(parents=True)
    for name, desktops in sessions.items():
        (entries / f"{name}.desktop").write_text(f"[Desktop Entry]\nDesktopNames={desktops}\n")
    script = (
        f"set -euo pipefail\ndesktop=gnome\n{helpers()}\n"
        f"require_monospace_terminal_font '{tmp_path}'\necho waived=$TUNAOS_CONTRACT_WAIVED\n"
    )
    return subprocess.run(
        ["/bin/bash", "-c", script],
        env={"PATH": str(tools), "TUNAOS_NONFHS_SW": str(tmp_path / "none"), **env},
        capture_output=True, text=True, check=False,
    )


ADWAITA = {"Adwaita Mono": ("Adwaita Mono", "100")}
GNOME = {"GNOME": "Adwaita Mono 11"}


def test_an_installed_monospaced_font_passes(tmp_path):
    result = run_check(tmp_path, fonts=ADWAITA, settings=GNOME, sessions={"gnome": "GNOME"})
    assert result.returncode == 0, result.stderr
    assert "waived=0" in result.stdout


def test_a_missing_font_fails(tmp_path):
    """The shipped state: fontconfig answers Noto Sans with no spacing."""
    result = run_check(tmp_path, fonts={}, settings=GNOME, sessions={"gnome": "GNOME"})
    assert result.returncode == 1
    assert "Noto Sans" in result.stderr


def test_an_unreadable_setting_fails(tmp_path):
    result = run_check(tmp_path, fonts=ADWAITA, settings={}, sessions={"gnome": "GNOME"})
    assert result.returncode == 1


def test_every_session_is_judged(tmp_path):
    """Ubuntu's own session has its own value; a good one must not hide a bad one."""
    settings = {"ubuntu:GNOME": "Ubuntu Sans Mono 11", "GNOME": "Adwaita Mono 11"}
    fonts = {"Ubuntu Sans Mono": ("Ubuntu Sans Mono", "100")}
    result = run_check(
        tmp_path, fonts=fonts, settings=settings, sessions={"ubuntu": "ubuntu:GNOME", "gnome": "GNOME;"}
    )
    assert result.returncode == 1
    assert "session GNOME" in result.stderr


def test_the_tuna_session_names_are_read(tmp_path):
    result = run_check(
        tmp_path, fonts=ADWAITA, settings={"Tuna:GNOME": "Adwaita Mono 11"}, sessions={"tuna": "Tuna;GNOME;"}
    )
    assert result.returncode == 0, result.stderr


def test_hummingbird_is_waived_not_passed(tmp_path):
    result = run_check(tmp_path, fonts={}, settings=GNOME, sessions={"gnome": "GNOME"}, IS_HUMMINGBIRD="true")
    assert result.returncode == 0
    assert "waived=1" in result.stdout


def test_the_contract_runs_the_check_for_gnome_and_tuna():
    text = CHECK.read_text()
    body = text[text.index("\nesac\n", text.index('case "$desktop" in\ngnome)')):]
    assert 'if [[ "$desktop" == gnome || "$desktop" == tuna ]]; then\n\trequire_monospace_terminal_font\n' in body


@pytest.mark.parametrize("profile", ["gnome", "gnome-debian"])
def test_the_apt_gnome_profiles_run_the_hook(profile):
    assert "apt-monospace-font" in CONFIG["desktops"][profile]["after_install"]
    operations = json.loads((ROOT / "scripts/lib/desktop_operations.json").read_text())
    assert operations["after"]["apt-monospace-font"] == HOOK.name


def test_the_apt_override_beats_bluefins_and_does_not_end_the_installer(tmp_path):
    """The installer sources the hook, so an `exit` in it would end the build."""
    schemas = tmp_path / "usr/share/glib-2.0/schemas"
    schemas.mkdir(parents=True)
    bluefin = schemas / "zz0-bluefin-modifications.gschema.override"
    bluefin.write_text("[org.gnome.desktop.interface]\nmonospace-font-name=\"Adwaita Mono 11\"\n")
    tools = tmp_path / "bin"
    tools.mkdir()
    real = shutil.which("glib-compile-schemas")
    if not real:
        (tools / "glib-compile-schemas").write_text("#!/bin/sh\n")
        (tools / "glib-compile-schemas").chmod(0o755)
    (schemas / "org.gnome.desktop.interface.gschema.xml").write_text(
        '<schemalist><schema id="org.gnome.desktop.interface" path="/org/gnome/desktop/interface/">'
        "<key name=\"monospace-font-name\" type=\"s\"><default>'Adwaita Mono 11'</default></key></schema></schemalist>"
    )
    env = os.environ | {"PATH": f"{tools}:{os.environ['PATH']}", "TUNAOS_FONT_ROOT": str(tmp_path)}
    done = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", f"source '{HOOK}'; echo still-running"],
        env=env, capture_output=True, text=True, check=True,
    )
    assert "still-running" in done.stdout
    ours = next(p for p in schemas.glob("*.gschema.override") if p != bluefin)
    assert ours.name > bluefin.name, "overrides apply in filename order"
    if real and shutil.which("gsettings"):
        value = subprocess.run(
            ["gsettings", "--schemadir", str(schemas), "get", "org.gnome.desktop.interface", "monospace-font-name"],
            env=os.environ | {"GSETTINGS_BACKEND": "memory", "XDG_CURRENT_DESKTOP": "GNOME"},
            capture_output=True, text=True, check=True,
        ).stdout
        assert value.strip() == "'Monospace 11'"


# EL10's own default for the Tuna session. Pango loads Red Hat Mono for it.
EL10 = {"Tuna:GNOME": "Red Hat Mono Regular 10"}


def test_a_style_word_is_not_a_part_of_the_family(tmp_path):
    fonts = {"Red Hat Mono": ("Red Hat Mono", "100")}
    result = run_check(tmp_path, fonts=fonts, settings=EL10, sessions={"tuna": "Tuna;GNOME;"})
    assert result.returncode == 0, result.stderr


def test_a_missing_font_with_a_style_word_fails(tmp_path):
    result = run_check(tmp_path, fonts={}, settings=EL10, sessions={"tuna": "Tuna;GNOME;"})
    assert result.returncode == 1
    assert "Noto Sans" in result.stderr
