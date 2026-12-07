"""tunaOS#5409: the SDDM greeter of sailfin:kde took no keys.

Image-installer run 47227748687 (sailfin:kde): the harness typed the password
at the Breeze greeter (usb-5-greeter.png). The journal has no sddm auth entry,
and loginctl shows only the greeter session. SDDM ran the greeter on X11
("Running: /usr/bin/X ... vt2"). In ghcr.io/tuna-os/sailfin:kde,
/usr/lib64/xorg/modules/input holds only inputtest_drv.so. openSUSE's
00-general.conf keeps SDDM on X11, and zypper installs with --no-recommends,
so Xorg's input driver xf86-input-libinput was never installed.

The test holds that the KDE zypper policy, as resolved for an openSUSE build,
names xf86-input-libinput.

Falsification: behavioural. test_the_check_fails_without_it removes the
package from a copy of the live policy and shows that the same check reports
it missing. Remove the entry from [desktops.kde.packages.zypper] in
tunaos.toml and test_openSUSE_kde_installs_it fails.
"""
import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config, tunaos_packages

DRIVER = "xf86-input-libinput"


def policy():
    document = tunaos_config.load()
    return {key: document[key] for key in ("package_groups", "desktops")}


def missing(document):
    selected = tunaos_packages.resolve(document, "kde", manager="zypper", os_id="opensuse-tumbleweed")
    assert selected["family"] == "zypper"
    assert selected["display_manager"] == "sddm"
    packages = [p for _, section in selected["sections"] for p in section.get("required", [])]
    return [] if DRIVER in packages else [DRIVER]


def test_openSUSE_kde_installs_it():
    assert missing(policy()) == []


def test_the_check_fails_without_it():
    document = copy.deepcopy(policy())
    zypper = document["desktops"]["kde"]["packages"]["zypper"]
    zypper["required"] = [p for p in zypper["required"] if p != DRIVER]
    assert missing(document) == [DRIVER]
