"""Snapper's branding is generated from config, so a fork rebrands it in tunaos.toml only.

snapper/branding.py reads [project], [defaults.branding] and the snapper
sibling's branding row, and locates the wallpaper and logo with
tunaos_config.branding_assets(). These tests change the project name and the
accent in a copy of the config and check that every generated file follows,
and that Snapper's build code names no project, site or asset path itself.
"""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "snapper" / "branding.py"
SPEC = importlib.util.spec_from_file_location("snapper_branding_config_under_test", ROOT / "scripts/lib/tunaos_config.py")
config_lib = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(config_lib)


def generate(config: Path, out: Path) -> dict[str, str]:
    subprocess.run([sys.executable, "-I", str(GENERATOR), "--root", str(ROOT), "--config", str(config), "--out", str(out)],
                   check=True, capture_output=True, text=True)
    return {p.name: p.read_text(errors="replace") for p in out.iterdir() if p.suffix not in (".jpg", ".svg")}


def snapper(config: dict) -> dict:
    return next(s for s in config["sibling_images"] if s["id"] == "snapper")


def rebranded_copy(tmp_path: Path, name: str, accent: str, gnome_accent: str) -> Path:
    """tunaos.toml with another project name and Snapper accent, edited as a fork would."""
    config = config_lib.load(ROOT / "tunaos.toml")
    text = (ROOT / "tunaos.toml").read_text()
    project = text.index("\n[project]\n")
    old_name = f'name = "{config["project"]["name"]}"'
    at = text.index(old_name, project)
    text = text[:at] + f'name = "{name}"' + text[at + len(old_name):]
    # A fork must also leave the stock usage-report service (validate()).
    old_endpoint = f'countme_endpoint = "{config["project"]["countme_endpoint"]}"'
    text = text.replace(old_endpoint, 'countme_endpoint = ""', 1)
    old_metrics = f'countme_metrics_url = "{config["project"].get("countme_metrics_url", "")}"'
    text = text.replace(old_metrics, "", 1)
    row = text.index("branding = {", text.index('id = "snapper"'))
    end = text.index("}", row)
    branding = snapper(config)["branding"]
    line = text[row:end]
    line = line.replace(f'accent = "{branding["accent"]}"', f'accent = "{accent}"')
    line = line.replace(f'gnome_accent = "{branding["gnome_accent"]}"', f'gnome_accent = "{gnome_accent}"')
    text = text[:row] + line + text[end:]
    path = tmp_path / "tunaos.toml"
    path.write_text(text)
    return path


def test_the_generated_files_follow_the_config(tmp_path):
    config = config_lib.load(ROOT / "tunaos.toml")
    files = generate(ROOT / "tunaos.toml", tmp_path / "out")
    branding = snapper(config)["branding"]
    override = files["95_branding.gschema.override"]
    assert f"accent-color='{branding['gnome_accent']}'" in override
    assert f"/usr/share/backgrounds/{config['project']['id']}-snapper." in override
    assert f'VENDOR_NAME="{config["project"]["name"]}"' in files["os-release.env"]
    for key, url in (("HOME_URL", "homepage"), ("BUG_REPORT_URL", "bug_report")):
        assert f'{key}="{config["defaults"]["branding"][url]}"' in files["os-release.env"]
    rgb = ",".join(str(int(branding["accent"][i:i + 2], 16)) for i in (1, 3, 5))
    assert f"AccentColor={rgb}" in files["kdeglobals"]
    assert f'LOGO="{config["project"]["id"]}-snapper"' in files["os-release.env"]
    assert "io.elementary.stylesheet." in files["zz_pantheon_branding.gschema.override"]
    assert branding["accent"] in files["gtk3-branding.css"]
    assert branding["accent"] in files["gtk4-branding.css"]
    assert f"/usr/share/cosmic/{config['project']['id']}-snapper." in files["cosmic-bg.ron"]
    assert branding["accent"].upper() in files["cosmic-theme-accent.ron"]
    assert f"/usr/share/niri/{config['project']['id']}-snapper." in files["niri-branding.kdl"]
    assert branding["accent"] in files["niri-branding.kdl"]
    assert f"picture-uri='file:///usr/share/backgrounds/{config['project']['id']}-snapper." in files["95_tuna_branding.gschema.override"]


def test_a_rebranded_config_rebrands_the_generated_files(tmp_path):
    config = rebranded_copy(tmp_path, "Examplefish OS", "#123456", "teal")
    files = generate(config, tmp_path / "out")
    assert "accent-color='teal'" in files["95_branding.gschema.override"]
    assert f"accent-color='{snapper(config_lib.load(ROOT / 'tunaos.toml'))['branding']['gnome_accent']}'" not in files["95_branding.gschema.override"]
    assert 'VENDOR_NAME="Examplefish OS"' in files["os-release.env"]
    assert "AccentColor=18,52,86" in files["kdeglobals"]
    assert 'ANSI_COLOR="38;2;18;52;86"' in files["os-release.env"]
    assert "io.elementary.stylesheet.mint" in files["zz_pantheon_branding.gschema.override"]
    assert "gtk-theme-name = io.elementary.stylesheet.mint" in files["pantheon-gtk4-settings.ini"]
    assert "#123456" in files["gtk3-branding.css"]
    assert "#123456" in files["niri-branding.kdl"]
    assert 'Some("#123456FF")' in files["cosmic-opt-accent.ron"]
    # Builder: hex string. Resolved theme: palette's Srgb (0x12/255, ...).
    assert 'Some("#123456FF")' in files["cosmic-opt-hint.ron"]
    assert files["cosmic-theme-hint.ron"] == "Some((red: 0.070588, green: 0.203922, blue: 0.337255))\n"
    hints = dict(line.split("\t")[1:] for line in files["snap-files.tsv"].splitlines() if line.split("\t")[1].endswith("/window_hint"))
    assert {src for dest, src in hints.items() if ".Builder/" in dest} == {"cosmic-opt-hint.ron"}
    assert {src for dest, src in hints.items() if ".Builder/" not in dest} == {"cosmic-theme-hint.ron"}
    assert "accent-color='teal'" in files["95_tuna_branding.gschema.override"]
    assert "Examplefish OS" in files["niri-waybar-config.jsonc"]
    assert '"pulseaudio"' not in files["niri-waybar-config.jsonc"], "the bar stays empty while PipeWire is down (#6044)"


def test_every_snap_file_comes_from_the_generated_directory(tmp_path):
    out = tmp_path / "out"
    files = generate(ROOT / "tunaos.toml", out)
    rows = [line.split("\t") for line in files["snap-files.tsv"].splitlines()]
    assert rows, "the generator says where its files go"
    ci = (ROOT / "snapper/ci.sh").read_text(encoding="utf-8")
    assert '--output "$BRAND/logo.png"' in ci, "brand_generate draws the PNG of the logo"
    for snap, dest, src in rows:
        if src == "logo.png":
            continue
        assert (out / src).is_file(), f"{snap}: {dest} names {src}, which the generator did not write"
        assert not dest.startswith("/"), dest


def test_the_sibling_branding_row_is_validated(tmp_path):
    config = rebranded_copy(tmp_path, "Examplefish OS", "#123456", "not-a-gnome-accent")
    with pytest.raises(config_lib.ConfigError):
        config_lib.load(config)


SNAPPER_CODE = [p for p in (ROOT / "snapper").rglob("*") if p.is_file() and "__pycache__" not in p.parts] + [
    ROOT / ".github/workflows/build-snapper.yml"]
# The project's names and site belong to [project] and [defaults.branding];
# its asset directories to tunaos_config.branding_assets(). The file name of
# the config itself is the one allowed mention.
LITERAL = re.compile(r"TunaOS|tunaOS|tunaos\.org|backgrounds/tunaos|pixmaps/tunaos|share/tunaos/")


@pytest.mark.parametrize("path", SNAPPER_CODE, ids=lambda p: str(p.relative_to(ROOT)))
def test_snapper_code_names_no_project_literal(path):
    hits = [f"{n}: {line.strip()}" for n, line in enumerate(path.read_text(errors="replace").splitlines(), 1)
            if LITERAL.search(line)]
    assert not hits, f"{path.relative_to(ROOT)} hard-codes branding:\n" + "\n".join(hits)
