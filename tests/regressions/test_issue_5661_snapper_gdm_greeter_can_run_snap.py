"""tunaOS#5661: the `gdm` AppArmor profile lets the greeter run snap.

In image-installer run 51692097563 (snapper:gnome) every greeter session ended
at once on both lanes: `apparmor="DENIED" operation="exec" profile="gdm"
name="/usr/bin/snap" comm="gnome-content-l"`, then `gnome-content-launch: 47:
exec: /snap/bin/gnome-desktop-runtime.ubuntu-desktop-session: Permission
denied` and `GdmDisplay: Session never registered, failing`. These tests run
the profile edit of snapper/bootcify.sh on stand-in profiles.

Falsification: behavioral. Drop the rule, or move it into the in-house
session branch, and test_every_gdm_profile_allows_snap fails; append it after
the closing brace and the same test fails.
"""
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BOOTCIFY = ROOT / "snapper/bootcify.sh"

PROFILES = (
    "etc/apparmor.d/gdm",
    "usr/share/factory/writable/system-data/etc/apparmor.d/gdm",
)


def greeter_block():
    found = re.search(r"^# ── GDM greeter .*?(?=^# ── )", BOOTCIFY.read_text(),
                      re.MULTILINE | re.DOTALL)
    assert found, "bootcify.sh has no GDM greeter section"
    return found.group(0)


def run_block(root):
    script = greeter_block()
    # Whole words only: the first path is a suffix of the second.
    for profile in PROFILES:
        script = re.sub(rf"(?<= )/{re.escape(profile)}(?=[ ;])",
                        f"{root}/{profile}", script)
    subprocess.run(["bash", "-euo", "pipefail", "-c", script], check=True)


@pytest.mark.parametrize("present", [PROFILES, PROFILES[:1]])
def test_every_gdm_profile_allows_snap(tmp_path, present):
    for profile in present:
        path = tmp_path / profile
        path.parent.mkdir(parents=True)
        path.write_text("profile gdm flags=(attach_disconnected) {\n  /x r,\n}\n")
    run_block(tmp_path)
    for profile in PROFILES:
        path = tmp_path / profile
        if profile not in present:
            assert not path.exists()
            continue
        lines = [line.strip() for line in path.read_text().splitlines()]
        assert "/usr/bin/snap Ux," in lines
        assert "/x r," in lines
        assert lines[-1] == "}" and lines.count("}") == 1
