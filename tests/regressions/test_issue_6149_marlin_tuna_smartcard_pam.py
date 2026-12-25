"""tunaOS#6149: a smart card could not log in or unlock on marlin:tuna.

Arch GDM's gdm-smartcard service runs pam_pkcs11.so, which is in no Arch
repository (only the AUR). The tuna-arch profile installs sssd and replaces the
service in /etc with one that uses pam_sss.so with require_cert_auth, so it
denies when sssd is not set up. The password and fingerprint services stay
GDM's.

Falsification: behavioural for the hook, which runs on scratch trees. Remove
the hook or sssd from tuna-arch in tunaos.toml and the profile test fails.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from lib import tunaos_config  # noqa: E402

HOOK = ROOT / "build_scripts/desktop/tuna-gdm-smartcard.sh"
# What the image's pam, gdm, gnome-keyring and sssd packages provide.
MODULES = (
    "pam_nologin", "pam_faillock", "pam_sss", "pam_shells", "pam_permit",
    "pam_env", "pam_gdm", "pam_gnome_keyring", "pam_deny",
)


def image(root, *, without=()):
    security = root / "usr/lib/security"
    security.mkdir(parents=True)
    for module in MODULES:
        if module not in without:
            (security / f"{module}.so").touch()
    vendor = root / "usr/lib/pam.d"
    vendor.mkdir(parents=True)
    for service in ("gdm-password", "gdm-fingerprint", "gdm-smartcard", "system-local-login"):
        (vendor / service).write_text(f"# vendor {service}\n")
    return root


def hook(root):
    env = dict(os.environ, TUNAOS_GDM_SMARTCARD_ROOT=str(root))
    return subprocess.run(["bash", "-euo", "pipefail", str(HOOK)], env=env, capture_output=True, text=True)


def rules(root):
    text = (root / "etc/pam.d/gdm-smartcard").read_text()
    return [line.split() for line in text.splitlines() if line and not line.startswith("#")]


def test_the_marlin_tuna_profile_installs_sssd_and_the_hook():
    profile = tunaos_config.load()["desktops"]["tuna-arch"]
    assert "sssd" in profile["packages"]["pacman"]["required"]
    assert "tuna-gdm-smartcard" in profile["after_install"]


def test_the_card_is_the_only_way_through(tmp_path):
    root = image(tmp_path)
    result = hook(root)
    assert result.returncode == 0, result.stderr
    auth = [rule for rule in rules(root) if rule[0].lstrip("-") == "auth"]
    assert ["auth", "required", "pam_sss.so", "require_cert_auth"] in auth
    assert not any("pam_pkcs11.so" in rule or "include" in rule for rule in auth)
    assert ["account", "include", "system-local-login"] in rules(root)


def test_the_pam_gdm_jump_stays_inside_the_auth_stack(tmp_path):
    # Linux-PAM fails the whole stack on a jump past its last rule.
    root = image(tmp_path)
    assert hook(root).returncode == 0
    auth = [" ".join(rule) for rule in rules(root) if rule[0].lstrip("-") == "auth"]
    index, gdm = next((i, rule) for i, rule in enumerate(auth) if rule.endswith("pam_gdm.so"))
    jump = int(gdm.split("default=")[1].split("]")[0])
    assert jump == len(auth) - index - 1


def test_only_the_smartcard_service_changes(tmp_path):
    root = image(tmp_path)
    before = {path.name: path.read_text() for path in (root / "usr/lib/pam.d").iterdir()}
    assert hook(root).returncode == 0
    assert {path.name: path.read_text() for path in (root / "usr/lib/pam.d").iterdir()} == before
    assert [path.name for path in (root / "etc/pam.d").iterdir()] == ["gdm-smartcard"]


@pytest.mark.parametrize("module", MODULES)
def test_a_module_the_image_lacks_stops_the_build(tmp_path, module):
    root = image(tmp_path, without=(module,))
    result = hook(root)
    assert result.returncode != 0
    assert f"{module}.so" in result.stderr
    assert not (root / "etc/pam.d/gdm-smartcard").exists()
