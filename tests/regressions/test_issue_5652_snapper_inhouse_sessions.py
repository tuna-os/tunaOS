"""tunaOS#5652: the in-house Snapper sessions ran, but their desktop was not on screen.

Run 48433508870 passed every gate while Pantheon painted no panel, Xfce and
Pantheon had no wallpaper, and niri had no display at all: the gates looked at
processes only. The boot gate now measures the picture of the session
(snapper/session_gate.py), and the in-house snaps take their branding from the
config.

Falsification: make session_gate.measure() return 1.0 for everything, seed the
in-house snaps without unasserted(), or append niri's branding to its config
in place of the include; each fails a test here.
"""
from __future__ import annotations

import importlib.util
import os
import re
import subprocess
from pathlib import Path

import pytest

Image = pytest.importorskip("PIL.Image")
yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[2]
CI = (ROOT / "snapper/ci.sh").read_text(encoding="utf-8")
SNAPS = ROOT / "snapper/snaps"

SPEC = importlib.util.spec_from_file_location("snapper_session_gate", ROOT / "snapper/session_gate.py")
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)

LIBS_SPEC = importlib.util.spec_from_file_location("snapper_snap_libs", ROOT / "snapper/snap_libs.py")
libs = importlib.util.module_from_spec(LIBS_SPEC)
LIBS_SPEC.loader.exec_module(libs)


@pytest.fixture
def wallpaper(tmp_path):
    path = tmp_path / "wallpaper.png"
    Image.radial_gradient("L").resize((1672, 941)).convert("RGB").save(path)
    return path


def screen(tmp_path, wallpaper, panel=False):
    from PIL import ImageOps

    picture = ImageOps.fit(Image.open(wallpaper), (1280, 800))
    if panel:
        for x in range(600, 680):
            for y in range(8, 20):
                picture.putpixel((x, y), (0, 0, 0))
    path = tmp_path / "session.png"
    picture.save(path)
    return path


def test_a_painted_desktop_passes(tmp_path, wallpaper):
    assert gate.main([str(screen(tmp_path, wallpaper, panel=True)), str(wallpaper), "wallpaper", "panel"]) == 0


def test_a_missing_panel_fails(tmp_path, wallpaper):
    picture = screen(tmp_path, wallpaper)
    assert gate.main([str(picture), str(wallpaper), "wallpaper", "panel"]) == 1
    assert gate.main([str(picture), str(wallpaper), "wallpaper"]) == 0


@pytest.mark.parametrize("gain, offset", [(0.5, 0), (0.3, 0), (0.6, 100)])
def test_a_dimmed_wallpaper_is_no_panel(tmp_path, gain, offset):
    bright = tmp_path / "bright.png"
    Image.linear_gradient("L").rotate(90).point(lambda v: 150 + v * 100 // 255).resize((1280, 800)).save(bright)
    picture = Image.open(bright).point(lambda v: int(v * gain + offset))
    dimmed = tmp_path / "dimmed.png"
    picture.save(dimmed)
    found = gate.measure(dimmed, bright)
    assert found["wallpaper"] > gate.MIN_WALLPAPER
    assert found["panel"] < gate.MIN_PANEL
    for x in range(600, 680):
        for y in range(8, 20):
            picture.putpixel((x, y), 0 if offset else 255)
    picture.save(dimmed)
    assert gate.measure(dimmed, bright)["panel"] >= gate.MIN_PANEL


@pytest.mark.parametrize("colour", ["black", "#404040", "white"])
def test_an_empty_screen_fails(tmp_path, wallpaper, colour):
    path = tmp_path / "empty.png"
    Image.new("RGB", (1280, 800), colour).save(path)
    assert gate.main([str(path), str(wallpaper), "wallpaper"]) == 1


def specs(desktop: str) -> dict[str, str]:
    """PICTURE_CHECKS and VIRGL that desktop_specs() of ci.sh sets."""
    functions = CI[CI.index("gnome_specs() {"):CI.index("\nfetch() {")]
    script = functions + '\ndesktop_specs\necho "checks=${PICTURE_CHECKS[*]}"\necho "virgl=$VIRGL"\n'
    out = subprocess.run(["bash", "-euc", script], env={**os.environ, "DESKTOP": desktop, "ARCH": "amd64"},
                         check=True, capture_output=True, text=True).stdout
    return dict(line.split("=", 1) for line in out.splitlines())


@pytest.mark.parametrize("desktop", ["xfce", "cosmic", "niri", "pantheon"])
def test_the_gate_checks_the_picture(desktop):
    assert specs(desktop)["checks"] == "wallpaper panel"


def test_only_niri_needs_the_virgl_guest():
    assert specs("niri")["virgl"] == "1"
    assert specs("pantheon")["virgl"] == "0"


def test_the_in_house_snaps_are_branded():
    loop = CI[CI.index("# The in-house snaps (`snaps` stage)"):]
    loop = loop[:loop.index("\tdone\n")]
    assert 'unasserted "$LOCAL/${name}.snap"' in loop
    assert "brand_snap" in CI[CI.index("unasserted() {"):CI.index("brand_generate() {")]


def test_niri_includes_its_branding(tmp_path):
    """niri refuses a section twice in one file, so the branding is an include."""
    launcher = (SNAPS / "niri-desktop-session/scripts/run-session.sh").read_text(encoding="utf-8")
    assert 'include "/usr/share/niri/branding.kdl"' in launcher
    assert not re.search(r"cat .*branding\.kdl", launcher)
    recipe = yaml.safe_load((SNAPS / "niri-desktop-session/snap/snapcraft.yaml").read_text(encoding="utf-8"))
    assert recipe["layout"]["/usr/share/niri"] == {"bind": "$SNAP/usr/share/niri"}
    assert "grim" in recipe["parts"]["tools"]["stage-packages"]


def test_pantheon_can_load_its_indicators_and_pictures():
    recipe = yaml.safe_load((SNAPS / "pantheon-desktop-session/snap/snapcraft.yaml").read_text(encoding="utf-8"))
    part = recipe["parts"]["pantheon"]
    # wingpanel loads an indicator only when GIO knows the type of its .so.
    assert "update-mime-database usr/share/mime" in part["override-prime"]
    assert "glycin-loaders" in part["stage-packages"]
    for path in ("/usr/libexec/glycin-loaders", "/usr/share/backgrounds", "/etc/gtk-4.0"):
        assert path in recipe["layout"]


@pytest.mark.parametrize(("search", "runpath", "ok"), [
    ("$SNAP/usr/lib", "", False),
    ("$SNAP/usr/lib", "/usr/lib/private", False),
    ("$SNAP/usr/lib:$SNAP/usr/lib/private", "", True),
    ("$SNAP/usr/lib", "$ORIGIN/../lib/private", True),
    ("$SNAP/usr/lib", "/opt/bound", True),
])
def test_a_private_library_must_be_on_the_search_path(tmp_path, monkeypatch, search, runpath, ok):
    """waybar needs libpulsecommon, which libpulse0 keeps in its own directory."""
    for name in ("usr/bin/bar", "usr/lib/private/libprivate.so"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"\x7fELF")
    (tmp_path / "meta").mkdir()
    (tmp_path / "meta/snap.yaml").write_text(yaml.safe_dump({
        "environment": {"LD_LIBRARY_PATH": search},
        "layout": {"/opt/bound": {"bind": "$SNAP/usr/lib/private"}},
    }))
    # libc.so.6 is not in the snap, so it is the base's.
    monkeypatch.setattr(libs, "dynamic", lambda path: (
        ["libprivate.so", "libc.so.6"], [runpath] if runpath else []) if path.name == "bar" else ([], []))
    assert (libs.check(tmp_path) == []) is ok


def test_a_plugin_may_need_its_sibling(tmp_path, monkeypatch):
    """NetworkManager loads libnm-wwan.so before the plugins that need it."""
    for name in ("usr/lib/nm/libplugin.so", "usr/lib/nm/libsibling.so", "meta/snap.yaml"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"\x7fELF")
    (tmp_path / "meta/snap.yaml").write_text("environment: {LD_LIBRARY_PATH: $SNAP/usr/lib}\n")
    monkeypatch.setattr(libs, "dynamic", lambda path: (["libsibling.so"] if path.name == "libplugin.so" else [], []))
    assert libs.check(tmp_path) == []


def test_the_snaps_stage_checks_the_libraries():
    stage = CI[CI.index("snaps() {"):CI.index("patch_snaps() {")]
    assert "snap_libs.py" in stage


@pytest.mark.parametrize("recipe", sorted(SNAPS.glob("*/snap/snapcraft.yaml")), ids=lambda p: p.parts[-3])
def test_every_session_finds_the_private_libraries_of_libpulse(recipe):
    path = yaml.safe_load(recipe.read_text(encoding="utf-8"))["environment"]["LD_LIBRARY_PATH"].split(":")
    assert "$SNAP/usr/lib/$CRAFT_ARCH_TRIPLET_BUILD_FOR/pulseaudio" in path
