"""The XFCE image runs one display manager (bonito:xfce run 46196856045)."""

import re
from pathlib import Path

SERVICES = Path(__file__).resolve().parents[1] / "build_scripts/40-services.sh"


def test_xfce_dnf_path_disables_gdm_and_presets_it_off():
    # gdm is installed as a dependency and Fedora's 85-display-manager.preset
    # enables every display manager: gdm.service and lightdm.service both
    # started on the installed system, lightdm exited 1 and the login failed.
    text = SERVICES.read_text()
    branch = re.search(r'elif \[\[ "\$\{DESKTOP_FLAVOR\}" == xfce\* \]\]; then\n(.*?)\nelse\n', text, re.S)
    assert branch, "no xfce branch in the dnf display-manager block"
    body = branch.group(1)
    assert "safe_disable gdm.service" in body
    assert "disable gdm.service" in body and "system-preset/10-" in body
