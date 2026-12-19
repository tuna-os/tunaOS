"""tunaOS#5179: the dnf-path initramfs carries the TPM2 token plugin.

hummingbird:tuna installed and then asked for the LUKS passphrase (run
46235546660). Its initramfs held systemd-cryptsetup with only the fido2 and
pkcs11 token plugins. dracut's tpm2-tss check() runs `require_binaries tpm2`,
and Hummingbird has the token plugin but no tpm2-tools, so systemd-cryptsetup
leaves the module out. Naming tpm2-tss in add_dracutmodules there stops dracut
instead: "Module 'tpm2-tss' cannot be installed" (job 141641429962).
26-packages-post.sh now names tpm2-tss where /usr/bin/tpm2 exists and installs
dracut/73tunaos-tpm2 where it does not. checks/verify-initramfs-tpm2.sh stops
the build when an image with the plugin gets an initramfs without it.

The same PR's wahoo:tuna build died in 10-base-packages.sh: the pinned
eln-bootc carries fwupd-plugin-uefi-capsule-data-2.1.10-1.eln159, which pins
fwupd to eln159, and eln-baseos has fwupd eln160 and no capsule-data
(jobs 141641404531, 142859065939).

The real 26-packages-post.sh runs against the tunaOS#4104 fixture image. Its
dracut stub adds the plugin only for a module that can install it, and fails
the way dracut does for tpm2-tss without the tpm2 binary.

Falsification: behavioural. Name tpm2-tss unconditionally and the
no-tpm2-binary build fails like job 141641429962; drop the module and the
build fails in verify-initramfs-tpm2.sh. Make the module's check() require
tpm2, or drop tctildr/tcti-device from its install(), and the module tests
fail. Drop the ELN guard's removal and the fwupd test fails.
"""
import importlib.util
import os
from pathlib import Path
import re
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "build_scripts"
MODULE = SCRIPTS / "dracut/73tunaos-tpm2/module-setup.sh"
_spec = importlib.util.spec_from_file_location(
    "issue4104", Path(__file__).with_name("test_issue_4104_rawhide_boots_its_own_splash.py"))
issue4104 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(issue4104)
Build, INITRAMFS = issue4104.Build, issue4104.INITRAMFS

PLUGIN = "usr/lib64/cryptsetup/libcryptsetup-token-systemd-tpm2.so"

# Wraps the fixture dracut. Reads the tpm2 drop-in the way dracut would:
# tpm2-tss needs /usr/bin/tpm2, tunaos-tpm2 needs its module directory.
DRACUT_TPM2 = """#!/usr/bin/env python3
import os, subprocess, sys, tarfile
from pathlib import Path
root = Path({root!r})
conf = root / "etc/dracut.conf.d/tpm2.conf"
named = conf.read_text() if conf.exists() else ""
if "tpm2-tss" in named and not (root / "usr/bin/tpm2").exists():
    sys.exit("dracut[E]: Module 'tpm2-tss' cannot be installed.")
# The fixture dracut runs each module's install() without dracut's helpers;
# this module is judged here instead, by its presence.
module = root / "usr/lib/dracut/modules.d/73tunaos-tpm2"
installs = "tpm2-tss" in named or ("tunaos-tpm2" in named and (module / "module-setup.sh").exists())
if module.exists():
    module.rename((root / "73tunaos-tpm2.aside"))
try:
    subprocess.run([str(root / "usr/bin/dracut.real"), *sys.argv[1:]], check=True)
finally:
    if (root / "73tunaos-tpm2.aside").exists():
        (root / "73tunaos-tpm2.aside").rename(module)
if installs and {drop!r} != "yes":
    with tarfile.open(sys.argv[sys.argv.index("-f") + 1], "a") as tar:
        tar.add(root / {plugin!r}, arcname={plugin!r})
"""

# lsinitrd IMAGE lists the members; the fixture stub's -f and --unpack stay.
LSINITRD = issue4104.STUBS["lsinitrd"].replace(
    'args = sys.argv[1:]\n',
    'args = sys.argv[1:]\n'
    'if len(args) == 1:\n'
    '    print("\\n".join(tarfile.open(args[0]).getnames()))\n'
    '    sys.exit(0)\n', 1)
assert LSINITRD != issue4104.STUBS["lsinitrd"]

def tpm2_build(tmp_path, has_tpm2_binary, drop_plugin=False):
    build = Build(tmp_path, "hummingbird")
    r = build.root
    (r / PLUGIN).parent.mkdir(parents=True)
    (r / PLUGIN).write_bytes(b"\x7fELF fixture token plugin")
    if has_tpm2_binary:
        build._exe(r / "usr/bin/tpm2", "#!/bin/sh\nexit 0\n")
    (r / "usr/bin/dracut").rename(r / "usr/bin/dracut.real")
    build._exe(r / "usr/bin/dracut", DRACUT_TPM2.format(
        root=str(r), plugin=PLUGIN, drop="yes" if drop_plugin else "no"))
    build._exe(build.context / "checks/verify-initramfs-tpm2.sh",
               (SCRIPTS / "checks/verify-initramfs-tpm2.sh").read_text())
    build._exe(build.stubs / "lsinitrd", LSINITRD)
    return build


def plugin_in_initramfs(build):
    import tarfile
    with tarfile.open(build.root / INITRAMFS) as tar:
        return PLUGIN in tar.getnames()


def test_without_the_tpm2_binary_the_build_installs_tunaos_tpm2(tmp_path):
    build = tpm2_build(tmp_path, has_tpm2_binary=False)
    result = build.post_packages()
    assert result.returncode == 0, result.stdout + result.stderr
    conf = (build.root / "etc/dracut.conf.d/tpm2.conf").read_text()
    assert re.search(r"add_dracutmodules\+=.*\btunaos-tpm2\b", conf)
    assert "tpm2-tss" not in conf
    assert (build.root / "usr/lib/dracut/modules.d/73tunaos-tpm2/module-setup.sh").read_bytes() \
        == MODULE.read_bytes()
    assert plugin_in_initramfs(build)


def test_with_the_tpm2_binary_the_build_keeps_dracuts_own_module(tmp_path):
    build = tpm2_build(tmp_path, has_tpm2_binary=True)
    result = build.post_packages()
    assert result.returncode == 0, result.stdout + result.stderr
    conf = (build.root / "etc/dracut.conf.d/tpm2.conf").read_text()
    assert re.search(r"add_dracutmodules\+=.*\btpm2-tss\b", conf)
    assert not (build.root / "usr/lib/dracut/modules.d/73tunaos-tpm2").exists()
    assert plugin_in_initramfs(build)


def test_an_initramfs_without_the_plugin_stops_the_build(tmp_path):
    build = tpm2_build(tmp_path, has_tpm2_binary=False, drop_plugin=True)
    result = build.post_packages()
    assert result.returncode != 0
    assert "libcryptsetup-token-systemd-tpm2.so" in result.stderr


# ------------------------------------------------------------ the module --

def run_module(tmp_path, function, with_plugin):
    sysroot = tmp_path / "sysroot"
    lib = sysroot / "usr/lib64/cryptsetup"
    lib.mkdir(parents=True, exist_ok=True)
    if with_plugin:
        (lib / "libcryptsetup-token-systemd-tpm2.so").write_bytes(b"")
    initdir = tmp_path / "initdir"
    (initdir / "etc").mkdir(parents=True, exist_ok=True)
    calls = tmp_path / "calls"
    script = f"""
require_binaries() {{ echo "require_binaries $*" >>{calls}; return 1; }}
inst_multiple() {{ echo "inst_multiple $*" >>{calls}; }}
inst_libdir_file() {{ printf 'inst_libdir_file %s\\n' "$@" >>{calls}; }}
instmods() {{ echo "instmods $*" >>{calls}; }}
optional_hostonly() {{ :; }}
. {MODULE}
{function}
"""
    env = {"PATH": os.environ["PATH"], "dracutsysrootdir": str(sysroot),
           "initdir": str(initdir), "udevrulesdir": "/usr/lib/udev/rules.d",
           "systemdutildir": "/usr/lib/systemd",
           "systemdsystemunitdir": "/usr/lib/systemd/system"}
    result = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
    return result, calls.read_text() if calls.exists() else ""


def test_the_module_is_installable_without_tpm2_tools(tmp_path):
    result, calls = run_module(tmp_path, "check", with_plugin=True)
    assert result.returncode == 255, result.stderr
    assert "require_binaries" not in calls


def test_the_module_refuses_an_image_without_the_plugin(tmp_path):
    result, _ = run_module(tmp_path, "check", with_plugin=False)
    assert result.returncode == 1


@pytest.mark.parametrize("wanted", [
    "cryptsetup/libcryptsetup-token-systemd-tpm2.so",
    "libtss2-esys.so.*", "libtss2-mu.so.*", "libtss2-rc.so.*",
    "libtss2-tctildr.so.*", "libtss2-tcti-device.so.*",
])
def test_the_module_installs_what_systemd_cryptsetup_loads(tmp_path, wanted):
    result, calls = run_module(tmp_path, "install", with_plugin=True)
    assert result.returncode == 0, result.stderr
    assert f"inst_libdir_file {wanted}" in calls.splitlines()


def test_the_module_installs_the_tpm_drivers(tmp_path):
    result, calls = run_module(tmp_path, "installkernel", with_plugin=True)
    assert result.returncode == 0, result.stderr
    assert "instmods =drivers/char/tpm" in calls


# ------------------------------------------------------- ELN fwupd skew --

def eln_fwupd_guard():
    text = (SCRIPTS / "10-base-packages.sh").read_text()
    eln = text[text.index("elif [[ ${IS_ELN:-false} == true ]]"):]
    eln = eln[:eln.index("\nelif ")]
    guard = re.search(r"\tif rpm -q fwupd-plugin-uefi-capsule-data.*?\n\tfi\n", eln, re.S)
    assert guard, "the ELN branch has no capsule-data guard"
    install = re.search(r"dnf -y install \\\n(?:\t\t.*\n)*?\t\tfwupd \\\n", eln)
    assert install and guard.start() < install.start()
    return guard.group(0)


@pytest.mark.parametrize("installed,available,removed", [
    (True, False, True),    # eln-bootc eln159 vs eln-baseos eln160, 2026-12-01
    (True, True, False),    # ELN builds it again: keep it
    (False, False, False),  # a base without it
])
def test_eln_drops_the_capsule_data_only_while_no_repo_has_it(tmp_path, installed, available, removed):
    log = tmp_path / "dnf.log"
    stubs = tmp_path / "bin"
    stubs.mkdir()
    (stubs / "rpm").write_text(f"#!/bin/sh\nexit {0 if installed else 1}\n")
    (stubs / "dnf").write_text(
        "#!/bin/sh\n"
        f"case \"$*\" in *repoquery*) {'echo fwupd-plugin-uefi-capsule-data-0:2.1.10-1.eln160.noarch' if available else ':'};;\n"
        f"*) echo \"$*\" >>{log};; esac\n")
    for stub in stubs.iterdir():
        stub.chmod(0o755)
    result = subprocess.run(["bash", "-euo", "pipefail", "-c", eln_fwupd_guard()],
                            env={"PATH": f"{stubs}:/usr/bin:/bin"}, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    ran = log.read_text() if log.exists() else ""
    assert ("remove fwupd-plugin-uefi-capsule-data" in ran) == removed
