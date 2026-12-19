"""tunaOS#5327: the medium's dracut run must not stop on tpm2-tss.

The hummingbird:gnome medium build failed in the dracut step of
installer-medium/Containerfile.live (image-installer run 46932483440):

    dracut[E]: Module 'tpm2-tss' cannot be installed.

GNOME images take /usr/lib/dracut/dracut.conf.d/90-passkeys-tpm.conf from
projectbluefin/common (`add_dracutmodules+=" fido2 tpm2-tss pkcs11 pcsc "`).
dracut's 73tpm2-tss check() needs the tpm2 binary, and Hummingbird has no
tpm2-tools. hummingbird:tuna has no such file and passed (run 46932511653).
The medium now omits tpm2-tss when the image has no tpm2 binary; the
tunaos-tpm2 module of tunaOS#5187 carries the TPM2 token plugin instead.

Falsification: behavioural for the script. It runs on scratch roots: with the
tpm2-tss module and no tpm2 binary it must print `--omit tpm2-tss`, and with
the binary it must print nothing. Structural for the wiring: remove the omit
arguments from the dracut command of Containerfile.live, or the COPY of the
script before that RUN, and the wiring test fails.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "installer-medium/live-dracut-omit.sh"
LIVE = ROOT / "installer-medium/Containerfile.live"


def _root(tmp_path: Path, *, module: bool, binary: str | None) -> Path:
    root = tmp_path / "root"
    (root / "usr/lib/dracut/modules.d").mkdir(parents=True)
    if module:
        (root / "usr/lib/dracut/modules.d/73tpm2-tss").mkdir()
    if binary:
        path = root / binary
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n")
        path.chmod(0o755)
    return root


def _omit(root: Path) -> list[str]:
    out = subprocess.run(
        ["sh", str(SCRIPT)],
        check=True,
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "DRACUT_OMIT_ROOT": str(root)},
    )
    return out.stdout.split()


def test_tpm2_tss_is_omitted_without_the_tpm2_binary(tmp_path: Path) -> None:
    """Hummingbird: module present, tpm2-tools absent."""
    assert _omit(_root(tmp_path, module=True, binary=None)) == ["--omit", "tpm2-tss"]


@pytest.mark.parametrize("binary", ["usr/bin/tpm2", "usr/sbin/tpm2"])
def test_tpm2_tss_stays_where_the_binary_exists(tmp_path: Path, binary: str) -> None:
    """EL10, Fedora: the module installs, so the TPM unlock keeps it."""
    assert _omit(_root(tmp_path, module=True, binary=binary)) == []


def test_no_module_no_omit(tmp_path: Path) -> None:
    assert _omit(_root(tmp_path, module=False, binary=None)) == []


def _code(path: Path) -> str:
    return "\n".join(line for line in path.read_text().splitlines() if not line.lstrip().startswith("#"))


def test_containerfile_passes_the_omit_arguments_to_dracut() -> None:
    code = _code(LIVE)
    copy = re.search(r"^COPY live-dracut-omit\.sh (\S+)$", code, re.M)
    assert copy, "Containerfile.live does not copy live-dracut-omit.sh"
    dest = copy.group(1)
    run = code.index("dracut --force", copy.end())
    block = code[copy.end() : run]
    var = re.search(r'(\w+)="\$\(sh ' + re.escape(dest) + r'\)"', block)
    assert var, "the dracut RUN does not read the script's output"
    line = code[run : code.index("\n", run)]
    assert "${" + var.group(1) + "}" in line, f"dracut does not get the omit arguments: {line}"
