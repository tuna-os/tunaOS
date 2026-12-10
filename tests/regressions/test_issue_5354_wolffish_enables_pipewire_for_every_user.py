"""tunaOS#5354: wolffish sessions ran without PipeWire.

The wolffish:cosmic session in image-installer run 47905867282 logged
"pipewire service exited in error: Creation failed" every 3 s. Wolfi's
pipewire, pipewire-pulse and wireplumber packages ship user units, but no
package script or user preset enables them: in wolfi-base `systemctl --global
is-enabled` said disabled for pipewire.socket, pipewire-pulse.socket and
wireplumber.service. The desktop stage of Containerfile.wolfi now enables them
for every account and checks the result, as gentoo-pipewire-user-services.sh
does on Gentoo and Hummingbird.

Falsification: drop the enable or a unit from it and the test fails.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
UNITS = ("pipewire.socket", "pipewire-pulse.socket", "wireplumber.service")


def test_the_desktop_stage_enables_the_pipewire_user_units():
    desktop = re.sub(r"\\\n", " ", TEXT[TEXT.index("AS desktop\n"):TEXT.index("FROM desktop AS gnome")])
    enables = [line for line in desktop.splitlines()
               if line.startswith("RUN ") and "systemctl --global enable" in line]
    assert enables, "the desktop stage no longer enables the PipeWire user units"
    for unit in UNITS:
        assert re.search(rf"systemctl --global enable [^;]*\b{re.escape(unit)}\b", enables[0]), unit
    assert "systemctl --global is-enabled" in enables[0]


PACKAGES = ("pipewire", "pipewire-pulse", "wireplumber")


def _wolffish_desktop_tables():
    import tomllib

    config = tomllib.loads((ROOT / "tunaos.toml").read_text(encoding="utf-8"))
    desktops = config["desktops"]
    for flavor in config["variants"]["wolffish"]["flavors"]:
        name = flavor["id"]
        if name == "base":
            continue
        # apk builds take <desktop>-wolfi when it exists, as pacman takes -arch.
        key = f"{name}-wolfi" if f"{name}-wolfi" in desktops else name
        yield name, desktops[key]["packages"]["apk"]


def test_every_wolffish_desktop_ships_the_units_the_stage_enables():
    # systemctl --global enable fails with "Unit … does not exist" when the
    # package is missing: build-wolffish cosmic (run 47954261915) and tuna
    # (run 47954279177) stopped on pipewire-pulse.socket after #5571.
    tables = list(_wolffish_desktop_tables())
    assert tables, "no wolffish desktop flavors found"
    for name, apk in tables:
        listed = set(apk.get("required", [])) | set(apk.get("packages", []))
        for package in PACKAGES:
            assert package in listed, f"wolffish:{name} apk table lacks {package}"
