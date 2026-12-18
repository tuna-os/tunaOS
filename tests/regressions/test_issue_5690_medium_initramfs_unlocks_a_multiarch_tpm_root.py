"""tunaOS#5690: the medium's initramfs opens a TPM-enrolled root on tromso.

tromso:kde installed on both lanes, then asked for the LUKS passphrase on
the first boot of the installed system, and the harness typed the recovery
key (image-installer run 48740689074). The installed system boots the
medium's initramfs, whose dracut log reads:

    Arguments: --no-hostonly --add 'bootc' --omit 'tpm2-tss' --kver '7.3.7'

crypttab has tpm2-device=auto and the LUKS root a tpm2 slot, but tromso has
no tpm2 binary, so live-dracut-omit.sh omitted tpm2-tss (tunaOS#5327) and
nothing put the TPM2 token plugin or the tss2 libraries in the initramfs.
tromso has both, in /usr/lib/x86_64-linux-gnu (image probe, run
48754273660), a directory 73tunaos-tpm2's check() did not look in.

The medium now installs 73tunaos-tpm2 when the image lacks it, the omit
script adds it where the image has the token plugin and no tpm2 binary, the
module finds the plugin and libraries in a multiarch directory, and the
dracut step checks the rebuilt initramfs for them.

Falsification: behavioural for the scripts. Drop the --add from
live-dracut-omit.sh, or the multiarch directory from its token check or from
the module's check() or install(), and the script and module tests fail on a
scratch tromso-like root. The Containerfile's own initramfs check runs on a
fake lsinitrd listing: drop any of the plugin or the six tss2 libraries from
it and the check must fail. Structural for the wiring: drop the build context
or the module's install in Containerfile.live and the wiring tests fail.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
OMIT = ROOT / "installer-medium/live-dracut-omit.sh"
LIVE = ROOT / "installer-medium/Containerfile.live"
BUILD = ROOT / "installer-medium/build-live-image.sh"
MODULE = ROOT / "build_scripts/dracut/73tunaos-tpm2/module-setup.sh"
MULTIARCH = "usr/lib/x86_64-linux-gnu"
TSS2 = ["esys", "mu", "rc", "sys", "tctildr", "tcti-device"]


def _root(
    tmp_path: Path,
    *,
    libdir: str = MULTIARCH,
    token: bool = True,
    binary: bool = False,
    tunaos_module: bool = True,
) -> Path:
    root = tmp_path / "root"
    modules = root / "usr/lib/dracut/modules.d"
    (modules / "73tpm2-tss").mkdir(parents=True)
    if tunaos_module:
        (modules / "73tunaos-tpm2").mkdir()
    lib = root / libdir
    (lib / "cryptsetup").mkdir(parents=True, exist_ok=True)
    if token:
        (lib / "cryptsetup/libcryptsetup-token-systemd-tpm2.so").write_bytes(b"")
    for name in TSS2:
        (lib / f"libtss2-{name}.so.0").write_bytes(b"")
    if binary:
        tpm2 = root / "usr/bin/tpm2"
        tpm2.parent.mkdir(parents=True, exist_ok=True)
        tpm2.write_text("#!/bin/sh\n")
        tpm2.chmod(0o755)
    return root


def _args(root: Path) -> list[str]:
    out = subprocess.run(
        ["sh", str(OMIT)],
        check=True,
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "DRACUT_OMIT_ROOT": str(root)},
    )
    return out.stdout.split()


# ---------------------------------------------------- live-dracut-omit --


def test_tromso_gets_tunaos_tpm2_in_place_of_tpm2_tss(tmp_path: Path) -> None:
    assert _args(_root(tmp_path)) == ["--omit", "tpm2-tss", "--add", "tunaos-tpm2"]


def test_a_lib64_image_gets_it_too(tmp_path: Path) -> None:
    """Hummingbird: plugin in /usr/lib64, no tpm2-tools."""
    args = _args(_root(tmp_path, libdir="usr/lib64"))
    assert args == ["--omit", "tpm2-tss", "--add", "tunaos-tpm2"]


def test_no_token_plugin_no_add(tmp_path: Path) -> None:
    """The module's check() would fail, and a failed --add stops dracut."""
    assert _args(_root(tmp_path, token=False)) == ["--omit", "tpm2-tss"]


def test_no_module_no_add(tmp_path: Path) -> None:
    assert _args(_root(tmp_path, tunaos_module=False)) == ["--omit", "tpm2-tss"]


def test_the_tpm2_binary_keeps_dracuts_own_module(tmp_path: Path) -> None:
    assert _args(_root(tmp_path, binary=True)) == []


# ---------------------------------------------------------- the module --


def _module(tmp_path: Path, function: str, *, token: bool = True):
    sysroot = _root(tmp_path, token=token)
    initdir = tmp_path / "initdir"
    (initdir / "etc").mkdir(parents=True)
    calls = tmp_path / "calls"
    script = f"""
inst_multiple() {{ :; }}
inst_libdir_file() {{ :; }}
inst_library() {{ echo "inst_library $1" >>{calls}; }}
instmods() {{ :; }}
optional_hostonly() {{ :; }}
. {MODULE}
{function}
"""
    env = {
        "PATH": os.environ["PATH"],
        "dracutsysrootdir": str(sysroot),
        "initdir": str(initdir),
        "udevrulesdir": "/usr/lib/udev/rules.d",
        "systemdutildir": "/usr/lib/systemd",
        "systemdsystemunitdir": "/usr/lib/systemd/system",
    }
    result = subprocess.run(
        ["bash", "-c", script], env=env, capture_output=True, text=True, check=False
    )
    return result, calls.read_text().splitlines() if calls.exists() else []


def test_the_module_finds_a_multiarch_plugin(tmp_path: Path) -> None:
    result, _ = _module(tmp_path, "check")
    assert result.returncode == 255, result.stderr


def test_the_module_still_refuses_an_image_without_the_plugin(tmp_path: Path) -> None:
    result, _ = _module(tmp_path, "check", token=False)
    assert result.returncode == 1


@pytest.mark.parametrize(
    "wanted",
    [
        f"/{MULTIARCH}/cryptsetup/libcryptsetup-token-systemd-tpm2.so",
        *(f"/{MULTIARCH}/libtss2-{name}.so.0" for name in TSS2),
    ],
)
def test_the_module_installs_multiarch_libraries_by_path(tmp_path: Path, wanted: str) -> None:
    result, calls = _module(tmp_path, "install")
    assert result.returncode == 0, result.stderr
    assert f"inst_library {wanted}" in calls


# -------------------------------------------------------------- wiring --


def _code(path: Path) -> str:
    return "\n".join(
        line for line in path.read_text().splitlines() if not line.lstrip().startswith("#")
    )


def test_build_passes_the_module_as_a_build_context() -> None:
    assert re.search(
        r'--build-context "tunaos-tpm2=\$\{HERE\}/\.\./build_scripts/dracut/73tunaos-tpm2"',
        _code(BUILD),
    )


def test_containerfile_installs_the_module_before_the_omit_script_runs() -> None:
    code = _code(LIVE)
    copy = re.search(r"^COPY --from=tunaos-tpm2 module-setup\.sh (\S+)$", code, re.MULTILINE)
    assert copy, "Containerfile.live does not copy the tunaos-tpm2 module"
    install = code.index(
        f"install -Dm0755 {copy.group(1)} /usr/lib/dracut/modules.d/73tunaos-tpm2/module-setup.sh",
        copy.end(),
    )
    assert install < code.index("sh /tmp/medium-live-dracut-omit.sh", copy.end())


def _initrd_check(tmp_path: Path, listing: list[str]) -> subprocess.CompletedProcess[str]:
    """Run the Containerfile's own initramfs check against a fake lsinitrd listing."""
    code = LIVE.read_text().replace("\\\n", "\n")
    start = code.index('case " ${omit} " in')
    block = code[start : code.index("esac;", start) + len("esac;")]
    listfile = tmp_path / "initrd.list"
    listfile.write_text("".join(f"{line}\n" for line in listing))
    script = 'set -eu\nomit="--omit tpm2-tss\n--add tunaos-tpm2"\n' + block.replace(
        "/tmp/medium-initrd.list", str(listfile)
    )
    return subprocess.run(["sh", "-c", script], capture_output=True, text=True, check=False)


FULL = [
    "usr/lib/x86_64-linux-gnu/cryptsetup/libcryptsetup-token-systemd-tpm2.so",
    *(f"usr/lib/x86_64-linux-gnu/libtss2-{name}.so.0" for name in TSS2),
]


def test_the_initramfs_check_passes_with_the_plugin_and_every_library(tmp_path: Path) -> None:
    result = _initrd_check(tmp_path, FULL)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("missing", FULL)
def test_the_initramfs_check_fails_without_any_one_of_them(tmp_path: Path, missing: str) -> None:
    result = _initrd_check(tmp_path, [line for line in FULL if line != missing])
    assert result.returncode != 0, f"the check passed without {missing}"
