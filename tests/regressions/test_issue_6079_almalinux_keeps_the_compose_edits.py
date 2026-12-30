"""tunaOS#6079: the AlmaLinux bases lost the compose edits of their base image.

The package transactions of 10-base-packages.sh upgrade systemd on yellowfin
(systemd-resolved and its siblings need the current version). The package then
wrote its own /usr/lib/kernel/install.conf (no layout=ostree), its tmpfiles rule
for /root, and enabled systemd-firstboot.service again.

Falsification: the real AlmaLinux branch of 10-base-packages.sh runs against
stub dnf and rpm. The stub upgrade of systemd and systemd-udev overwrites the
three files, adds the packaged enabling link of the firstboot unit that the
compose had removed, and adds the link that a scriptlet writes to
/etc/systemd/system, which no package owns. Take the save or the restore out of
the script and the edits come back as the package has them.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
UNIT = "systemd-firstboot.service"
# path: (the base's content, the old package's content, the upgrade's content)
FILES = {
    "usr/lib/kernel/install.conf": ("layout=ostree\n", "#layout=bls\n", "#layout=bls\n# 258\n"),
    "usr/lib/tmpfiles.d/provision.conf": ("d /var/roothome/.ssh\n", "d /root/.ssh\n", "d /root/.ssh\n# 258\n"),
}
PACKAGED_LINK = f"usr/lib/systemd/system/sysinit.target.wants/{UNIT}"
SCRIPTLET_LINK = f"etc/systemd/system/sysinit.target.wants/{UNIT}"


def branch() -> str:
    """The `else` branch of 10-base-packages.sh that installs on EL10."""
    script = (ROOT / "build_scripts/10-base-packages.sh").read_text(encoding="utf-8")
    block = script.split("\t\tsystemd-oomd-defaults \\\n\t\tunzip\nelse\n", 1)[1]
    return block.split("\nfi\n\ndnf -y remove console-login-helper-messages", 1)[0]


def run_branch(tmp_path, flags, enabled_before=False):
    root, packaged, upgraded = (tmp_path / name for name in ("root", "packaged", "upgraded"))
    for name, (base, old, new) in FILES.items():
        for tree, text in ((root, base), (packaged, old), (upgraded, new)):
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            (tree / name).write_text(text)
    # The compose removed the packaged link; the old package has it.
    (packaged / PACKAGED_LINK).parent.mkdir(parents=True)
    (packaged / PACKAGED_LINK).symlink_to(f"../{UNIT}")
    (upgraded / PACKAGED_LINK).parent.mkdir(parents=True)
    (upgraded / PACKAGED_LINK).symlink_to(f"../{UNIT}")
    (upgraded / SCRIPTLET_LINK).parent.mkdir(parents=True)
    (upgraded / SCRIPTLET_LINK).symlink_to(f"/usr/lib/systemd/system/{UNIT}")
    if enabled_before:
        for name in (PACKAGED_LINK, SCRIPTLET_LINK):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).symlink_to(f"../{UNIT}")
        (packaged / PACKAGED_LINK).unlink(missing_ok=True)
        (packaged / PACKAGED_LINK).symlink_to(f"../{UNIT}")
    # What selinux-home-labels.sh and its check read.
    files = root / "etc/selinux/targeted/contexts/files"
    files.mkdir(parents=True)
    (files / "file_contexts.subs_dist").write_text("/var/run /run\n/home /var/home\n")
    (files / "file_contexts.homedirs").write_text("/var/home/[^/]+/.+ unconfined_u:object_r:user_home_t:s0\n")
    (root / "etc/default").mkdir()
    (root / "etc/default/useradd").write_text("HOME=/var/home\n")
    (tmp_path / "build_scripts").symlink_to(ROOT / "build_scripts")

    stubs = f'''set -euo pipefail
{flags}
MAJOR_VERSION_NUMBER=10
export TUNAOS_SELINUX_ROOT={root} TUNAOS_UNIT_ROOT={root}
# `rpm -Va`: each file of a package that differs from the package.
rpm() {{
  [[ "$1" == -Va ]] || return 1
  local path name status=0
  while read -r path; do
    name="{root}/${{path#"{packaged}/"}}"
    if [[ ! -e "$name" && ! -L "$name" ]]; then
      echo "missing     $name"; status=1
    elif [[ -L "$path" ]]; then
      [[ "$(readlink "$path")" == "$(readlink "$name")" ]] || {{ echo "....L....    $name"; status=1; }}
    else
      cmp -s "$path" "$name" || {{ echo "S.5....T.  c $name"; status=1; }}
    fi
  done < <(find {packaged} ! -type d)
  return $status
}}
# The install of systemd-resolved and its siblings upgrades systemd.
upgrade_systemd() {{
  echo "dnf $*" >>{tmp_path}/log
  [[ " $* " == *" systemd-resolved "* ]] || return 0
  cp -a {upgraded}/. {root}/
  # The link in /etc is not packaged: a scriptlet writes it.
  cp -a {upgraded}/. {packaged}/
  rm -rf {packaged}/etc
}}
dnf() {{ upgrade_systemd "$@"; }}
dnf_retry() {{ upgrade_systemd "$@"; }}
crb() {{ :; }}
curl() {{ :; }}
sed() {{ :; }}
ffmpeg() {{ echo " h264  hevc "; }}
is_x86_64_v2() {{ return 1; }}
'''
    body = branch().replace("/run/context/", f"{tmp_path}/").replace("/usr/bin/crb", "crb")
    return subprocess.run(["bash", "-c", f"{stubs}{body}\necho reached-the-end"],
                          check=False, text=True, capture_output=True)


@pytest.mark.parametrize("flags", [
    "IS_ALMALINUX=true IS_ALMALINUXKITTEN=false IS_RHEL=false",
    "IS_ALMALINUX=false IS_ALMALINUXKITTEN=true IS_RHEL=false",
])
def test_the_package_transactions_keep_the_compose_edits(tmp_path, flags):
    result = run_branch(tmp_path, flags.replace(" IS", "\nIS"))
    assert result.returncode == 0 and "reached-the-end" in result.stdout, result.stderr
    root = tmp_path / "root"
    for name, (base, _old, _new) in FILES.items():
        assert (root / name).read_text() == base, name
    assert not (root / PACKAGED_LINK).is_symlink()
    assert not (root / SCRIPTLET_LINK).is_symlink()
    # The check of the home labels ran after the restore.
    assert "selinux-home: /home/tunaos-check/.ssh/authorized_keys" in result.stdout


def test_the_upgrade_ran_in_the_stub(tmp_path):
    """Without the restore the package's files stay: the stub does upgrade."""
    result = run_branch(tmp_path, "IS_ALMALINUX=false\nIS_ALMALINUXKITTEN=false\nIS_RHEL=false")
    assert result.returncode == 0 and "reached-the-end" in result.stdout, result.stderr
    root = tmp_path / "root"
    for name, (_base, _old, new) in FILES.items():
        assert (root / name).read_text() == new, name
    assert (root / PACKAGED_LINK).is_symlink() and (root / SCRIPTLET_LINK).is_symlink()


def test_a_unit_that_was_enabled_stays_enabled(tmp_path):
    result = run_branch(tmp_path, "IS_ALMALINUX=true\nIS_ALMALINUXKITTEN=false\nIS_RHEL=false", enabled_before=True)
    assert result.returncode == 0 and "reached-the-end" in result.stdout, result.stderr
    root = tmp_path / "root"
    assert (root / SCRIPTLET_LINK).is_symlink()
    assert (root / PACKAGED_LINK).is_symlink()
