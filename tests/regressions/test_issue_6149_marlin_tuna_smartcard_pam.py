"""tunaOS#6149: a smart card could not log in or unlock on marlin:tuna.

Arch GDM's gdm-smartcard service runs pam_pkcs11.so, which is in no Arch
repository (only the AUR). The tuna-arch profile installs sssd and replaces the
service in /etc with one that uses pam_sss.so with require_cert_auth, so it
denies when sssd is not set up. The password and fingerprint services stay
GDM's.

Reading a card also needs opensc, ccid, pcsclite and pcscd.socket. An upgraded
bootc system gets no new /var content and may allocate another sssd gid, so the
image declares /var/lib/sss in tmpfiles.d and pins the sssd id.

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


SYSUSERS = ROOT / "build_scripts/desktop/tuna-sssd.sysusers"
SSSD_ID = 780
# The directories of Arch's sssd 2.13.3-1 package under /var/lib/sss.
STATE_DIRS = {
    "": "0775", "db": "0770", "deskprofile": "0771", "gpo_cache": "0770", "keytabs": "0770",
    "mc": "0775", "pipes": "0775", "pipes/private": "0770", "pubconf": "0775",
    "pubconf/krb5.include.d": "0775", "secrets": "0770",
}


def image(root, *, without=(), sssd_gid=SSSD_ID):
    security = root / "usr/lib/security"
    security.mkdir(parents=True)
    for module in MODULES:
        if module not in without:
            (security / f"{module}.so").touch()
    vendor = root / "usr/lib/pam.d"
    vendor.mkdir(parents=True)
    for service in ("gdm-password", "gdm-fingerprint", "gdm-smartcard", "system-local-login"):
        (vendor / service).write_text(f"# vendor {service}\n")
    (root / "etc").mkdir()
    (root / "etc/group").write_text(f"root:x:0:\nsssd:x:{sssd_gid}:\n")
    return root


def hook(root):
    stubs = root / "stubs"
    stubs.mkdir(exist_ok=True)
    (stubs / "systemctl").write_text(f'#!/bin/sh\necho "$@" >>"{root}/systemctl.log"\n')
    (stubs / "systemctl").chmod(0o755)
    env = dict(os.environ, TUNAOS_GDM_SMARTCARD_ROOT=str(root), PATH=f"{stubs}:{os.environ['PATH']}")
    return subprocess.run(["bash", "-euo", "pipefail", str(HOOK)], env=env, capture_output=True, text=True)


def rules(root):
    text = (root / "etc/pam.d/gdm-smartcard").read_text()
    return [line.split() for line in text.splitlines() if line and not line.startswith("#")]


def test_the_marlin_tuna_profile_installs_the_card_stack_and_the_hook():
    profile = tunaos_config.load()["desktops"]["tuna-arch"]
    # sssd, its PKCS#11 module, the PC/SC daemon and the USB reader driver.
    assert {"sssd", "opensc", "pcsclite", "ccid"} <= set(profile["packages"]["pacman"]["required"])
    assert "tuna-gdm-smartcard" in profile["after_install"]


def test_the_card_is_the_only_way_through(tmp_path):
    root = image(tmp_path)
    result = hook(root)
    assert result.returncode == 0, result.stderr
    auth = [rule for rule in rules(root) if rule[0].lstrip("-") == "auth"]
    # requisite: a refused card ends the stack, so nothing later can let it in
    # or ask for a username.
    assert auth[0][:4] == ["auth", "requisite", "pam_sss.so", "require_cert_auth"]
    assert not any("pam_pkcs11.so" in rule or "include" in rule for rule in auth)
    assert ["account", "include", "system-local-login"] in rules(root)


def test_a_card_login_needs_no_username(tmp_path):
    # GDM starts this service with no username on card insertion. pam_sss
    # takes the name from the certificate only with allow_missing_name, and a
    # module that calls pam_get_user() before it would prompt for one.
    root = image(tmp_path)
    assert hook(root).returncode == 0
    auth = [rule for rule in rules(root) if rule[0].lstrip("-") == "auth"]
    index, sss = next((i, rule) for i, rule in enumerate(auth) if "pam_sss.so" in rule)
    assert "allow_missing_name" in sss
    assert {rule[-1] for rule in auth[:index]} <= {"pam_env.so", "pam_faildelay.so"}
    # The checks that moved behind the card still run.
    after = [rule[1:] for rule in auth[index + 1 :]]
    assert ["requisite", "pam_nologin.so"] in after
    assert ["requisite", "pam_faillock.so", "preauth"] in after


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


def test_the_pcsc_daemon_is_socket_activated(tmp_path):
    root = image(tmp_path)
    result = hook(root)
    assert result.returncode == 0, result.stderr
    assert (root / "systemctl.log").read_text().splitlines() == ["enable pcscd.socket"]


def test_an_upgraded_system_gets_the_sssd_state_directories(tmp_path):
    # bootc fills /var from the image at first install only.
    root = image(tmp_path)
    assert hook(root).returncode == 0
    text = (root / "usr/lib/tmpfiles.d/tunaos-sssd.conf").read_text()
    lines = [line.split() for line in text.splitlines() if line and not line.startswith("#")]
    expected = [["d", f"/var/lib/sss/{name}".rstrip("/"), mode, "sssd", "sssd", "-"] for name, mode in STATE_DIRS.items()]
    assert lines == expected


def test_the_sssd_id_is_pinned_before_the_package_is_installed():
    # sssd_pam is 0750 root:sssd in /usr: an upgraded system that allocates
    # another gid for sssd cannot run it.
    rule = [line for line in SYSUSERS.read_text().splitlines() if line and not line.startswith("#")]
    assert len(rule) == 1 and rule[0].split()[:3] == ["u!", "sssd", str(SSSD_ID)]
    stage = (ROOT / "Containerfile.arch").read_text().split("FROM base-no-de AS tuna\n")[1].split("\nFROM ")[0]
    pin = stage.index("tuna-sssd.sysusers /usr/lib/sysusers.d/00-tunaos-sssd.conf")
    create = stage.index("systemd-sysusers 00-tunaos-sssd.conf")
    assert pin < create < stage.index("install-desktop.sh tuna")


def test_another_sssd_gid_stops_the_build(tmp_path):
    root = image(tmp_path, sssd_gid=968)
    result = hook(root)
    assert result.returncode != 0
    assert "968" in result.stderr


@pytest.mark.parametrize("module", MODULES)
def test_a_module_the_image_lacks_stops_the_build(tmp_path, module):
    root = image(tmp_path, without=(module,))
    result = hook(root)
    assert result.returncode != 0
    assert f"{module}.so" in result.stderr
    assert not (root / "etc/pam.d/gdm-smartcard").exists()
