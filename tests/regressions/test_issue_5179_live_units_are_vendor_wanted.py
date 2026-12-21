"""tunaOS#5179: the live units are wanted from /usr/lib, not only from /etc.

hummingbird:tuna booted the live medium with every live unit `disabled`
(diag run 46231343632): the /etc/systemd/system/*.wants links that
`systemctl enable` wrote never reached the booted /etc, so no liveuser was
created and GDM showed gnome-initial-setup. Links under
/usr/lib/systemd/system/*.wants (tunaOS#5186) booted stages 1-3 on USB and
CD (run 46235546660).

This test parses the RUN step in installer-medium/Containerfile.live that
holds `systemctl enable` and holds three facts: each required unit is linked
under its target's vendor .wants directory, every unit enabled in /etc is also
in the vendor loop, and the loop links into /usr/lib/systemd/system.

Falsification: structural. Delete the `for pair in ...` loop, or drop one pair
from it, and the test fails; add a unit to `systemctl enable` without a pair
and it fails.
"""
import re
from pathlib import Path

CONTAINERFILE = Path(__file__).resolve().parents[2] / "installer-medium" / "Containerfile.live"

REQUIRED = {
    "medium-live-setup.service": "graphical.target",
    "medium-live-session-focus.service": "graphical.target",
    "medium-e2e-ssh.service": "multi-user.target",
    "fishermand-sysinstall.socket": "sockets.target",
    "fishermand-cryptenroll.socket": "sockets.target",
    "fishermand-shutdown.socket": "sockets.target",
    "fishermand-fisherman.socket": "sockets.target",
}


def _step():
    text = CONTAINERFILE.read_text().replace("\\\n", " ")
    for line in text.splitlines():
        if "systemctl enable" in line:
            return line
    raise AssertionError("no `systemctl enable` step in Containerfile.live")


def _enabled(step):
    m = re.search(r"systemctl enable\s+(.*?)\s*;", step)
    assert m, "cannot parse the systemctl enable list"
    return m.group(1).split()


def _pairs(step):
    m = re.search(r"for pair in\s+(.*?);\s*do", step)
    assert m, "no vendor-wants `for pair in` loop"
    return dict(p.split(":") for p in m.group(1).split())


def test_required_units_are_vendor_wanted_by_their_target():
    pairs = _pairs(_step())
    for unit, target in REQUIRED.items():
        assert pairs.get(unit) == target, f"{unit} is not linked under {target}.wants"


def test_every_enabled_unit_is_in_the_vendor_loop():
    step = _step()
    pairs = _pairs(step)
    missing = [u for u in _enabled(step) if u not in pairs]
    assert not missing, f"enabled only in /etc, lost on hummingbird: {missing}"


def test_loop_links_into_usr_lib():
    step = _step()
    assert "/usr/lib/systemd/system/${pair##*:}.wants" in step
