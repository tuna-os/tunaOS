"""tunaOS#5353: the DMS wallpaper unit does not order dms.service out of existence.

graphical-session.target wants tunaos-dms-wallpaper.service, and a target
orders itself after the units it wants unless they set DefaultDependencies=no.
The unit is After=dms.service, and DMS 2.1 ships dms.service with
After=graphical-session.target. systemd found the cycle and deleted the
dms.service start job, so niri showed a grey screen with no shell
(wolffish:niri, image-installer run 48656169871):

  Found ordering cycle: dms.service/start after graphical-session.target/verify-active
  after tunaos-dms-wallpaper.service/start - after dms.service
  Job dms.service/start deleted to break ordering cycle

The test builds the ordering graph from the unit files and the upstream
dms.service ordering, and asserts it has no cycle.

Falsification: drop DefaultDependencies=no and the cycle test fails.
"""

import configparser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UNIT = ROOT / "system_files/usr/lib/systemd/user/tunaos-dms-wallpaper.service"


def _unit(path):
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    parser.read_string(path.read_text(encoding="utf-8"))
    return parser


def _after(parser):
    return set(" ".join(v for k, v in parser.items("Unit") if k == "After").split())


def test_the_unit_opts_out_of_the_target_ordering():
    unit = _unit(UNIT)
    assert unit.get("Unit", "DefaultDependencies", fallback="yes") == "no"
    assert "dms.service" in _after(unit)
    assert "graphical-session.target" in unit.get("Install", "WantedBy")


def test_no_ordering_cycle_with_dms_2_1():
    unit = _unit(UNIT)
    edges = {
        # DMS 2.1.2 assets/systemd/dms.service
        "dms.service": {"graphical-session.target"},
        "tunaos-dms-wallpaper.service": _after(unit),
        "graphical-session.target": set(),
    }
    # A target is ordered after each unit it wants, unless that unit sets
    # DefaultDependencies=no.
    if unit.get("Unit", "DefaultDependencies", fallback="yes") != "no":
        edges["graphical-session.target"].add("tunaos-dms-wallpaper.service")

    def reaches(start, goal, seen=()):
        return any(n == goal or (n not in seen and reaches(n, goal, seen + (n,)))
                   for n in edges.get(start, ()))

    assert not reaches("dms.service", "dms.service")
