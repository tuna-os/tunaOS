"""tunaOS#5437: guppy:gnome lets GDM 50 start Initial Setup as its dynamic user.

Image-installer run 47232630499: the first boot of guppy:gnome stayed on a
blank console and no account was ever made, because

    pam_succeed_if(gdm-launch-environment:auth): requirement "user ingroup gdm"
    not met by user "gnome-initial-setup-2"

GDM 50 runs Initial Setup as gnome-initial-setup-N with group
gnome-initial-setup (daemon/gdm-dynamic-user-store.c). The sysusers line that
puts the static gnome-initial-setup user in group gdm does not cover it.

The test runs the Containerfile's own edit on Gentoo's gdm 50.3-r2 PAM file
(copied from the published image). Falsification: dropping the edit, or moving
it out of the gnome target, fails a test.
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTAINERFILE = (ROOT / "Containerfile.gentoo").read_text()

# /etc/pam.d/gdm-launch-environment from ghcr.io/tuna-os/guppy:gnome
# (gnome-base/gdm-50.3-r2), the file the failing run booted with.
GENTOO_PAM = """#%PAM-1.0

auth        required    pam_succeed_if.so audit quiet_success user ingroup gdm
auth        required    pam_env.so
auth        optional    pam_permit.so

account     required    pam_succeed_if.so audit quiet_success user ingroup gdm
account     optional    pam_permit.so

password    required    pam_deny.so

session     optional    pam_loginuid.so
session     optional    pam_keyinit.so force revoke
session     required    pam_succeed_if.so audit quiet_success user ingroup gdm
-session    optional    pam_systemd.so
-session    optional    pam_openrc.so
-session    optional    pam_elogind.so
session     optional    pam_permit.so
"""


def gnome_stage() -> str:
    start = CONTAINERFILE.index("FROM desktop AS gnome")
    end = CONTAINERFILE.index("\nFROM ", start + 1)
    return CONTAINERFILE[start:end]


def pam_run_step() -> str:
    """The gnome-stage RUN that edits gdm-launch-environment, joined."""
    joined = re.sub(r"\\\n", " ", gnome_stage())
    steps = [l for l in joined.splitlines() if l.startswith("RUN ") and "zz-tunaos-gnome-initial-setup-gdm" in l]
    assert steps, "the gnome target has no Initial Setup PAM step"
    return steps[0]


def test_the_gnome_target_edits_the_launch_environment_pam_file():
    assert "/etc/pam.d/gdm-launch-environment" in pam_run_step()


def test_the_edit_admits_the_gnome_initial_setup_group(tmp_path):
    pam = tmp_path / "gdm-launch-environment"
    pam.write_text(GENTOO_PAM)
    step = pam_run_step()
    sed = re.search(r"sed -i -E '([^']+)'", step)
    assert sed, "no sed edit in the PAM step"
    subprocess.run(["sed", "-i", "-E", sed.group(1), str(pam)], check=True)
    edited = pam.read_text()
    lines = [l for l in edited.splitlines() if "pam_succeed_if.so" in l]
    assert len(lines) == 3
    for line in lines:
        assert line.endswith("user ingroup gdm:gnome-initial-setup"), line
