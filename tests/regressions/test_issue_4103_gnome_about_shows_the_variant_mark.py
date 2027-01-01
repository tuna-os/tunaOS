"""GNOME Settings > About showed the Bluefin logo on yellowfin:gnome (tunaOS#4103).

Run 52655278304: `gnome-control-center` loads the paths compiled into it, not
os-release LOGO, and the GNOME stage copies projectbluefin/common's Bluefin art
over those paths. 90-image-info.sh, which runs after that copy, must put the
variant mark there.

Falsification: drop the distributor logo block from 90-image-info.sh. The block
is then not found, and the Bluefin bytes stay at the paths About loads.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = (ROOT / "build_scripts/90-image-info.sh").read_text()
# The GNOME About paths: EL (fedora-logo, system-logo-white) and Fedora (*_med).
PATHS = ("fedora-logo.png", "system-logo-white.png",
         "fedora_logo_med.png", "fedora_whitelogo_med.png")


def run_block(tmp_path, present, variant="yellowfin"):
    block = re.search(r"^# >>> distributor logo\n(.*?)^# <<< distributor logo$", SCRIPT, re.M | re.S)
    assert block, "90-image-info.sh has no distributor logo block"
    pixmaps = tmp_path / "pixmaps"
    pixmaps.mkdir()
    for name in present:
        (pixmaps / name).write_text("bluefin")
    code = (block[1].replace("/usr/share/pixmaps", str(pixmaps))
            .replace("/usr/share/tunaos", str(ROOT / "system_files/usr/share/tunaos")))
    subprocess.run(["bash", "-euo", "pipefail", "-c", f"VARIANT_KEY={variant}\n{code}"], check=True)
    return pixmaps


def test_every_path_about_loads_gets_the_variant_mark(tmp_path):
    pixmaps = run_block(tmp_path, PATHS)
    mark = (ROOT / "system_files/usr/share/tunaos/logos/yellowfin.svg").read_bytes()
    for name in PATHS:
        assert (pixmaps / name).read_bytes() == mark, name


def test_no_path_is_created_and_an_unknown_variant_changes_nothing(tmp_path):
    assert not list(run_block(tmp_path, ()).iterdir())
    other = tmp_path / "other"
    other.mkdir()
    pixmaps = run_block(other, PATHS, variant="unknown")
    assert {(pixmaps / name).read_text() for name in PATHS} == {"bluefin"}


def test_the_gnome_stage_runs_it_after_the_bluefin_copy():
    stage = (ROOT / "Containerfile.el10").read_text().split("FROM base-no-de AS gnome\n")[1]
    stage = stage.split("\nFROM ")[0]
    assert stage.index("COPY --from=common /system_files/bluefin /") < stage.rindex(
        "/run/context/build_scripts/90-image-info.sh")
    assert "exit 0" not in SCRIPT.split("# >>> distributor logo")[0]
