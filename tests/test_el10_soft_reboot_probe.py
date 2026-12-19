"""Contract for the EL10 soft-reboot probe (tunaOS#4909 spike).

The EL10 cells are plain ostree on xfs. Upstream ostree's
`prepare-soft-reboot` refuses a deployment without composefs
("soft reboot not supported without composefs"), so the probe must not call
such a target viable just because the kernel and systemctl look ready.
"""

import os
import subprocess
from pathlib import Path

PROBE = Path(__file__).resolve().parent.parent / "installer-medium/hooks/el10-soft-reboot-probe"

# The text evidence/images.json records for albacore:gnome.
PLAIN_OSTREE = "[composefs]\nenabled = no\n\n[sysroot]\nreadonly = true\n"
COMPOSEFS = "[composefs]\nenabled = yes\n\n[sysroot]\nreadonly = true\n"


def run(tmp_path, cmdline, *, modules=True, init=True, help_text="soft-reboot",
        prepare_root=PLAIN_OSTREE, etc_prepare_root=None):
    root = tmp_path / "root"
    if modules:
        (root / "usr/lib/modules" / os.uname().release).mkdir(parents=True)
    if init:
        sd = root / "usr/lib/systemd"
        sd.mkdir(parents=True, exist_ok=True)
        (sd / "systemd").write_text("#!/bin/sh\n")
        (sd / "systemd").chmod(0o755)
    root.mkdir(exist_ok=True)
    if prepare_root is not None:
        conf = root / "usr/lib/ostree"
        conf.mkdir(parents=True, exist_ok=True)
        (conf / "prepare-root.conf").write_text(prepare_root)
    if etc_prepare_root is not None:
        conf = root / "etc/ostree"
        conf.mkdir(parents=True, exist_ok=True)
        (conf / "prepare-root.conf").write_text(etc_prepare_root)
    cl = tmp_path / "cmdline"
    cl.write_text(cmdline)
    env = {**os.environ, "PROBE_CMDLINE": str(cl), "PROBE_SYSTEMCTL_HELP": help_text,
           "PROBE_KEXEC_SYSCTL": str(tmp_path / "none")}
    return subprocess.run([str(PROBE), str(root)], env=env, capture_output=True, text=True)


def test_plain_ostree_target_falls_back(tmp_path):
    """Every EL10 cell is composeFsBackend=false; soft reboot cannot work."""
    r = run(tmp_path, "quiet rhgb")
    assert r.returncode == 10
    assert "target_composefs=0" in r.stdout
    assert "verdict=normal-reboot" in r.stdout
    assert "requires composefs" in r.stdout


def test_composefs_target_soft_reboots(tmp_path):
    r = run(tmp_path, "quiet rhgb", prepare_root=COMPOSEFS)
    assert r.returncode == 0
    assert "target_composefs=1" in r.stdout
    assert "verdict=soft-reboot" in r.stdout


def test_etc_prepare_root_conf_overrides_usr_lib(tmp_path):
    """otcore_load_config merges usr/lib then etc/ostree: the later value wins."""
    r = run(tmp_path, "quiet", prepare_root=PLAIN_OSTREE,
            etc_prepare_root="[composefs]\nenabled = yes\n")
    assert r.returncode == 0
    assert "target_composefs=1" in r.stdout


def test_missing_prepare_root_conf_falls_back(tmp_path):
    r = run(tmp_path, "quiet", prepare_root=None)
    assert r.returncode == 10
    assert "target_composefs=0" in r.stdout


def test_live_args_are_reported(tmp_path):
    r = run(tmp_path, "quiet utah.live=1 rd.live.image root=live:LABEL=x")
    assert "cmdline_needs_ignore_rule=1" in r.stdout
    assert "utah.live=1" in r.stdout


def test_tunaos_live_is_reported(tmp_path):
    r = run(tmp_path, "root=UUID=1 ro tunaos.live quiet")
    assert "tunaos.live" in r.stdout
    assert "cmdline_needs_ignore_rule=1" in r.stdout


def test_missing_kernel_modules_fall_back(tmp_path):
    r = run(tmp_path, "quiet", modules=False, prepare_root=COMPOSEFS)
    assert r.returncode == 10
    assert "verdict=normal-reboot" in r.stdout


def test_old_systemctl_falls_back(tmp_path):
    r = run(tmp_path, "quiet", help_text="reboot poweroff", prepare_root=COMPOSEFS)
    assert r.returncode == 10


def test_no_target_is_usage_error(tmp_path):
    r = subprocess.run([str(PROBE)], capture_output=True, text=True)
    assert r.returncode == 2
