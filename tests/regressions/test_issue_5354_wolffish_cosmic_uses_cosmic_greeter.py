"""tunaOS#5354: wolffish:cosmic must start cosmic-greeter, not the stock greetd.

Wolfi's COSMIC packages follow Arch's: cosmic-greeter.service runs greetd with
/etc/greetd/cosmic-greeter.toml, while greetd.service runs the stock agreety
config. The generic [desktops.cosmic] profile names "greetd", which booted
marlin:cosmic to a text login (tunaOS#4537), so apk selects a cosmic-wolfi
profile the way pacman selects cosmic-arch. Wolfi also has no catch-all
`disable *` preset, so first-boot preset policy would enable greetd.service
beside cosmic-greeter.service; the wolffish preset names both.

Falsification: drop the apk branch of the resolver, the -wolfi.yaml selection
in install-desktop.sh, or a preset line, and a test fails.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config, tunaos_packages  # noqa: E402

PRESET = ROOT / "system_files_overrides/wolffish/usr/lib/systemd/system-preset/50-tunaos-wolffish.preset"


def _policy():
    document = tunaos_config.load(ROOT / "tunaos.toml")
    return {key: document[key] for key in ("package_groups", "desktops")}


def test_apk_resolves_cosmic_to_cosmic_greeter():
    result = tunaos_packages.resolve(_policy(), "cosmic", manager="apk", os_id="wolfi")
    assert result["profile"] == "cosmic-wolfi"
    assert result["display_manager"] == "cosmic-greeter"
    required = result["sections"][-1][1]["required"]
    for name in ("cosmic-session", "cosmic-greeter", "greetd", "orca"):
        assert name in required, name


def test_install_desktop_reads_the_wolfi_manifest_on_apk():
    text = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text(encoding="utf-8")
    assert re.search(r'"\$\{PKG_MGR:-\}" == "apk" && -f "[^"]*-wolfi\.yaml"', text)


def test_first_boot_presets_keep_one_display_manager():
    rows = [line.split() for line in PRESET.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")]
    assert ["enable", "cosmic-greeter.service"] in rows
    assert ["disable", "greetd.service"] in rows


def test_the_containerfile_has_a_cosmic_target():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    assert re.search(r"^FROM desktop AS cosmic$", text, re.M)
