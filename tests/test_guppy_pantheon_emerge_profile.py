"""tuna-os/tunaos#5436: the emerge section of the pantheon profile.

The overlay ebuilds resolve only with the keyword and USE flags that
scripts/probe-gentoo-overlay.sh sets, and no ebuild pulls in the artwork or
the Switchboard plugs.
"""

import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_packages  # noqa: E402

CONFIG = tomllib.loads((ROOT / "tunaos.toml").read_text())
PANTHEON = CONFIG["desktops"]["pantheon"]
OVERLAY = ROOT / "gentoo-overlay"


def required():
    return PANTHEON["packages"]["emerge"]["required"]


def overlay_atoms(pattern):
    return {f"{p.parent.parent.name}/{p.parent.name}" for p in OVERLAY.glob(f"{pattern}/*.ebuild")}


def test_the_list_names_what_no_ebuild_depends_on():
    wanted = overlay_atoms("x11-misc/switchboard-plug-*") | {
        "pantheon-base/icons",
        "pantheon-base/stylesheet",
        "pantheon-base/wallpapers",
        "x11-misc/lightdm",
        "app-accessibility/orca",
        "sys-boot/plymouth",
    }
    assert wanted <= set(required()), wanted - set(required())


def test_every_overlay_atom_exists():
    local = ("pantheon-base/", "pantheon-extra/", "x11-wm/gala", "x11-misc/switchboard", "x11-misc/wingpanel")
    named = {a for a in required() if a.startswith(local)}
    assert named
    assert named <= overlay_atoms("*/*"), named - overlay_atoms("*/*")
    assert len(required()) == len(set(required()))


def test_the_overlay_is_keyworded():
    assert PANTHEON["emerge_accept_keywords"] == ["*/*::tunaos"]


def test_the_use_list_is_the_probes():
    script = (ROOT / "scripts/probe-gentoo-overlay.sh").read_text()
    body = re.search(r"^PANTHEON_GENTOO_USE=\(\n(.*?)^\)$", script, re.M | re.S).group(1)
    assert PANTHEON["emerge_package_use"] == re.findall(r'^\s*"([^"]+)"$', body, re.M)


@pytest.mark.parametrize("entry", ["x11-misc/lightdm", "lightdm non-root", "x11-misc/lightdm non-root,vala"])
def test_a_malformed_use_entry_is_rejected(entry):
    document = {k: CONFIG[k] for k in ("package_groups", "desktops")}
    document["desktops"] = {"pantheon": {**PANTHEON, "emerge_package_use": [entry]}}
    with pytest.raises(tunaos_packages.PolicyError, match="emerge_package_use"):
        tunaos_packages.validate(document)


def run_emerge_branch(tmp_path, satisfied_after):
    """Run the production emerge branch. `satisfied_after` is the number of
    emerge calls after which the installed package has the flags."""
    text = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
    branch = re.search(r"^# ── Emerge path .*?\n(if .*?^fi)\n", text, re.M | re.S).group(1)
    branch = branch.replace("/etc/portage", str(tmp_path / "portage"))
    log = tmp_path / "calls"
    script = f"""set -euo pipefail
_TD_OS=emerge _TD_DESKTOP=pantheon _TD_MANIFEST=x _TD_CTX={tmp_path}
yq() {{ case "$*" in
  *'| type'*) echo '!!seq' ;;
  *'packages.emerge[]'*) echo pantheon-base/session-settings ;;
  *emerge_package_use*) echo 'x11-misc/lightdm non-root vala' ;;
esac; }}
YQ=yq
emerge() {{ echo "emerge $* [$(cat {tmp_path}/portage/package.use/tunaos-pantheon)]" >>{log}; }}
portageq() {{ echo "portageq $*" >>{log}; (($(grep -c '^emerge ' {log}) >= {satisfied_after})); }}
{branch}
"""
    (tmp_path / "build_scripts/desktop").mkdir(parents=True)
    lock = tmp_path / "build_scripts/desktop/gentoo-binhost-version-lock.sh"
    lock.write_text("#!/bin/sh\n")
    lock.chmod(0o755)
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=os.environ, check=False)
    return result, log.read_text().splitlines()


def test_the_flags_are_written_before_the_emerge(tmp_path):
    result, calls = run_emerge_branch(tmp_path, satisfied_after=1)
    assert result.returncode == 0, result.stderr
    assert calls == [
        "emerge --verbose --binpkg-respect-use=y pantheon-base/session-settings [x11-misc/lightdm non-root vala]",
        "portageq has_version / x11-misc/lightdm[non-root,vala]",
    ]


def test_a_binary_without_the_flags_is_rebuilt_from_source(tmp_path):
    result, calls = run_emerge_branch(tmp_path, satisfied_after=2)
    assert result.returncode == 0, result.stderr
    assert calls[2].startswith("emerge --oneshot --verbose --usepkg=n --getbinpkg=n x11-misc/lightdm ")


def test_flags_that_never_take_effect_fail_the_build(tmp_path):
    result, _ = run_emerge_branch(tmp_path, satisfied_after=9)
    assert result.returncode != 0
    assert "x11-misc/lightdm[non-root,vala]" in result.stderr
