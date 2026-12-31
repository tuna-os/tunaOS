"""Companion packages: a few packages out of a large Tideforge index.

Satty, Valent, iio-niri, cardwire and the Maple fonts are in the indexes that
also hold other desktops' stacks. install-desktop.sh takes only the listed
packages, only on an image that the index serves, and does not ship the repo
file: repo.tunaos.org is gone, so on a booted host it would fail every
transaction (docs/adr/0019-packages-from-ghcr.md).

These tests run the shipped functions, with stand-ins for yq and the package
managers.
"""
import json
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

from scripts.lib import tunaos_packages

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
FUNCTIONS = INSTALLER[INSTALLER.index("_td_companion_serves() {"):
                      INSTALLER.index("\n}\n", INSTALLER.index("_td_install_companions() {")) + 3]
DESKTOPS = tomllib.loads((ROOT / "tunaos.toml").read_text())["desktops"]

FAKE_YQ = r"""#!/usr/bin/env python3
import json, re, sys
expr, path = sys.argv[2:4]
repos = json.load(open(path))["packages"]
m = re.fullmatch(r"\.packages\.(\w+)\.repos // \[\] \| length", expr)
if m:
    print(len(repos[m[1]].get("repos", []))); sys.exit()
m = re.fullmatch(r"\.packages\.(\w+)\.repos\[(\d+)\]\.packages // \[\] \| \.\[\]", expr)
if m:
    for package in repos[m[1]]["repos"][int(m[2])].get("packages", []):
        print(package)
    sys.exit()
m = re.fullmatch(r'\.packages\.(\w+)\.repos\[(\d+)\]\.(\w+)(?: // "")?', expr)
print(repos[m[1]]["repos"][int(m[2])].get(m[3], ""))
"""


def run(tmp_path, family, repos, arch="x86_64", fedora="44", v2=False, zypper="true",
        installed="satty valent", signed=False):
    (tmp_path / "m.json").write_text(json.dumps({"packages": {family: {"repos": repos}}}))
    yq = tmp_path / "yq"
    yq.write_text(FAKE_YQ)
    yq.chmod(0o755)
    for directory in ("yum", "zypp"):
        (tmp_path / directory).mkdir()
    body = FUNCTIONS.replace("/etc/yum.repos.d", str(tmp_path / "yum")).replace(
        "/etc/zypp/repos.d", str(tmp_path / "zypp"))
    script = f"""set -euo pipefail
source "{ROOT}/build_scripts/lib/tunaos-repo.sh"
source "{ROOT}/build_scripts/lib/packages.sh"
getent() {{ return {0 if signed else 2}; }}
YQ="{yq}" _TD_MANIFEST="{tmp_path}/m.json"
uname() {{ echo {arch}; }}
is_x86_64_v2() {{ {"true" if v2 else "false"}; }}
detect_fedora_ver() {{ echo {fedora}; }}
rpm() {{ [[ "$1" != -q ]] || [[ " {installed} " == *" ${{*: -1}} "* ]]; }}
show() {{ cat "{tmp_path}"/yum/*.repo "{tmp_path}"/zypp/*.repo 2>/dev/null || true; }}
install_available() {{ echo "install $*"; show; }}
zypper() {{ echo "zypper $*"; show; {zypper}; }}
record_package_wishlist() {{ echo "missing $*"; }}
{body}
_td_install_companions {family}
"""
    out = subprocess.run(["bash", "-c", script], check=True, capture_output=True, text=True,
                         env={"PATH": "/usr/bin:/bin", "TUNAOS_REPO_SHIM_PRESENT": "1"}).stdout
    assert not [*tmp_path.glob("yum/*"), *tmp_path.glob("zypp/*")], "the repo file ships"
    return out


REPO = {"name": "tools", "baseurl": "https://repo.tunaos.org/xfce/44-x86_64/", "packages": ["satty", "valent"]}


def test_only_the_listed_packages_come_from_the_index(tmp_path):
    out = run(tmp_path, "fedora", [{"name": "tier", "baseurl": "https://repo.tunaos.org/a/"}, REPO])
    assert "install satty valent" in out
    assert "includepkgs=satty valent" in out
    # Signed packages. The index itself has no signature file.
    assert "\ngpgcheck=1\nrepo_gpgcheck=0\n" in out
    assert "baseurl=http://tunaos-repo.internal:8735/xfce/44-x86_64/" in out
    assert "tier" not in out, "a repo without packages belongs to the desktop transaction"


@pytest.mark.parametrize("signed", [True, False])
def test_the_signed_index_qualification_checks_companion_metadata(tmp_path, signed):
    url = "https://repo.tunaos.org/hummingbird/20251124-x86_64/"
    out = run(tmp_path, "fedora", [REPO | {"baseurl": url}], signed=signed)
    assert f"\nrepo_gpgcheck={int(signed)}\n" in out


@pytest.mark.parametrize("keys, image, installs", [
    ({"arch": "x86_64"}, {}, True),
    ({"arch": "x86_64"}, {"arch": "aarch64"}, False),
    ({"arch": "aarch64"}, {"arch": "aarch64"}, True),
    # The EL10 x86_64 packages are x86-64-v3 code.
    ({"arch": "x86_64"}, {"v2": True}, False),
    ({"release": "44"}, {}, True),
    ({"release": "44"}, {"fedora": "rawhide"}, False),
    ({"release": "rawhide"}, {"fedora": "rawhide"}, True),
])
def test_an_image_that_the_index_does_not_serve_goes_without(tmp_path, keys, image, installs):
    out = run(tmp_path, "fedora", [REPO | keys], **image)
    assert ("install satty valent" in out) == installs
    assert ("Skipping tools" in out) != installs


def test_dnf_records_a_package_that_it_left_out(tmp_path):
    """install_available ends with `dnf install --skip-broken`, which exits 0
    without the packages whose dependencies are missing."""
    out = run(tmp_path, "fedora", [REPO], installed="satty")
    assert "missing install-desktop.sh:tools valent" in out


def test_zypper_records_a_package_that_does_not_install(tmp_path):
    out = run(tmp_path, "zypper", [REPO], zypper='[[ "$*" == *" satty" ]]')
    assert "zypper --non-interactive install -y satty valent" in out
    assert "priority=200" in out and "pkg_gpgcheck=1" in out
    assert "missing install-desktop.sh:tools valent" in out
    assert "missing install-desktop.sh:tools satty" not in out


def test_the_desktop_transaction_does_not_read_a_companion_repo():
    for marker in ('for ((i = 0; i < _TD_ZYPPER_REPO_COUNT; i++)); do',
                   'for ((i = 0; i < _TD_REPO_COUNT; i++)); do\n\t\t_TD_RN=$($YQ -r ".packages.${_TD_OS}'):
        loop = INSTALLER[INSTALLER.index(marker):]
        loop = loop[:loop.index("\n\tdone\n")]
        skip = '.packages | length" "${_TD_MANIFEST}" 2>/dev/null || echo 0)" == 0 ]] || continue'
        assert skip in loop
        assert loop.index(skip) < loop.index("echo \"[${_TD_RN}]\"")


@pytest.mark.parametrize("change", [
    {"baseurl": "https://example.org/x/"}, {"packages": []}, {"arch": "amd64"},
    {"release": "next"}, {"unsigned": True}, {"priority": 1},
])
def test_the_config_check_rejects_a_bad_companion_repo(change):
    tunaos_packages.validate_source_records([REPO], "repos", "fedora", "x")
    with pytest.raises(tunaos_packages.PolicyError):
        tunaos_packages.validate_source_records([REPO | change], "repos", "fedora", "x")


def test_every_niri_base_gets_zirconiums_tools():
    """James's request of 2026-12-25. cardwire does not build for EL10."""
    tools = {"cardwire", "iio-niri", "maple-mono-nf-fonts", "satty", "valent"}
    assert tools <= set(DESKTOPS["niri-arch"]["packages"]["pacman"]["required"])
    for family, wanted in (("fedora", tools | {"ghostty"}), ("zypper", tools), ("el10", tools - {"cardwire"} | {"niri", "dgop", "danksearch"})):
        repos = DESKTOPS["niri"]["packages"][family]["repos"]
        assert repos and all(set(repo["packages"]) == wanted for repo in repos), family


def test_the_arch_image_does_not_keep_the_repository():
    stage = (ROOT / "Containerfile.arch").read_text().split("FROM base-no-de AS niri\n")[1].split("\nFROM ")[0]
    assert re.search(r"install-desktop\.sh niri && \\\n +\S+/arch-tunaos-repo\.sh remove", stage)
