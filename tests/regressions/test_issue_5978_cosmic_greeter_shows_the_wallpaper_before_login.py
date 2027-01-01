"""tunaOS#5978: the COSMIC greeter shows the TunaOS wallpaper before a login.

On newly installed wolffish:cosmic and grouper:cosmic, the first greeter had a
grey or a stock COSMIC background; after one login it had the variant wallpaper
(image-installer run 50838111534). cosmic-greeter reads only the user's
cosmic-bg state, and the first session writes it.

cosmic-bg stores `wallpapers: Vec<(String, Source)>` as RON in
~/.local/state/cosmic/com.system76.CosmicBackground/v1/wallpapers.

Falsification: behavioural. The tests run cosmic-greeter-wallpaper.sh on a
scratch home. Remove the check for another background and the user's choice is
overwritten; drop the kept names and an output that is not connected is lost.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "build_scripts/desktop/cosmic-greeter-wallpaper.sh"
WALLPAPER = "/usr/share/backgrounds/tunaos/tunaos-default.jpg"
STATE = ".local/state/cosmic/com.system76.CosmicBackground/v1/wallpapers"


def seed(home: Path, *outputs: str) -> str:
    subprocess.run(
        ["bash", str(SCRIPT), "--user", *outputs], check=True, env={"HOME": str(home), "PATH": os.environ["PATH"]}
    )
    return (home / STATE).read_text()


def entries(ron: str) -> dict[str, str]:
    assert ron.strip().startswith("[") and ron.strip().endswith("]")
    return dict(re.findall(r'\("([^"]+)", Path\("([^"]+)"\)\)', ron))


def write_state(home: Path, ron: str) -> str:
    (home / STATE).parent.mkdir(parents=True)
    (home / STATE).write_text(ron)
    return ron


def test_a_new_user_gets_the_wallpaper_on_every_output(tmp_path):
    assert entries(seed(tmp_path, "eDP-1", "HDMI-A-1")) == {"eDP-1": WALLPAPER, "HDMI-A-1": WALLPAPER}
    assert (tmp_path / STATE).stat().st_mode & 0o077 == 0
    assert [p.name for p in (tmp_path / STATE).parent.iterdir()] == ["wallpapers"]


@pytest.mark.parametrize(
    "ron",
    [
        '[\n    ("eDP-1", Path("/home/u/cat.jpg")),\n]',
        f'[("eDP-1", Path("{WALLPAPER}")), ("DP-1", Path("/home/u/cat.jpg"))]',
        '[("eDP-1", Color(Single((0.1, 0.2, 0.3))))]',
    ],
)
def test_the_background_that_a_user_chose_stays(tmp_path, ron):
    assert write_state(tmp_path, ron) == seed(tmp_path, "eDP-1", "HDMI-A-1")


def test_a_new_output_is_added_and_a_disconnected_one_stays(tmp_path):
    write_state(tmp_path, f'[\n    (\n        "DP-3",\n        Path("{WALLPAPER}"),\n    ),\n]')
    assert set(entries(seed(tmp_path, "eDP-1"))) == {"DP-3", "eDP-1"}


def test_no_output_changes_nothing(tmp_path):
    drm = tmp_path / "drm"
    (drm / "card1").mkdir(parents=True)
    (drm / "card1-Writeback-1").mkdir()
    env = os.environ | {"TUNAOS_DRM_DIR": str(drm)}
    result = subprocess.run(["bash", str(SCRIPT)], check=True, env=env, capture_output=True, text=True)
    assert "no display output" in result.stdout
