"""tunaOS#5984: commands in the documentation that cannot work when copied.

`-bios OVMF_CODE.fd` cannot load a split OVMF build (e2e run 45557106112):
the firmware needs a read-only CODE pflash drive and a writable VARS copy.
Images are signed keyless, so `cosign verify --key cosign.pub` rejects them,
and a check proves the origin only when it names our identity and the issuer.

Scope: the Markdown in this repository. The VM, Building and CI/CD pages that
#5984 names are in tuna-os/docs, so this test says nothing about them.

Falsification: put `-bios` back in docs/adr/0003-mkosi-co-build-poc.md, or
delete the `--certificate-oidc-issuer` lines in docs/VERIFY-ARTIFACTS.md.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FENCE = re.compile(r"^[ \t]*```[^\n]*\n(.*?)^[ \t]*```", re.M | re.S)
COSIGN_VERIFY = re.compile(r"\bcosign verify(-\w+)*\s")
IDENTITY = "https://github.com/tuna-os/"
ISSUER = "https://token.actions.githubusercontent.com"


def commands() -> list[tuple[str, str]]:
    """Each fenced command of the tracked Markdown, with its lines joined."""
    names = subprocess.run(
        ["git", "ls-files", "-z", "*.md", "*.mdx"],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout.split("\0")
    return [
        (name, line)
        for name in names
        if name and (ROOT / name).is_file()
        for block in FENCE.findall((ROOT / name).read_text())
        for line in block.replace("\\\n", " ").splitlines()
    ]


def test_no_documented_qemu_command_loads_split_firmware_with_bios():
    qemu = [(name, line) for name, line in commands() if "qemu-system-x86_64" in line]
    assert qemu, "no QEMU command found, so this test reads nothing"
    assert [c for c in qemu if re.search(r"\s-bios\s", c[1])] == []


def test_each_documented_vm_uses_the_host_cpu():
    """The default QEMU CPU has no x86-64-v2, which the guest's glibc needs."""
    qemu = [(name, line) for name, line in commands() if "qemu-system-x86_64 -" in " ".join(line.split())]
    assert qemu, "no QEMU command found, so this test reads nothing"
    assert [c for c in qemu if not re.search(r"\s-cpu host\b", c[1])] == []


def test_a_documented_uefi_vm_has_read_only_code_and_a_writable_vars_copy():
    uefi = [(name, line) for name, line in commands()
            if "qemu-system-x86_64" in line and "OVMF" in line]
    assert uefi, "no UEFI QEMU command found, so this test reads nothing"
    for name, line in uefi:
        flash = [d for d in re.findall(r"-drive\s+(\S+)", line) if "if=pflash" in d]
        assert len(flash) == 2, name
        code, variables = flash
        assert "CODE" in code and "readonly=on" in code, name
        assert "VARS" in variables and "readonly=on" not in variables, name
        assert "file=/usr/" not in variables, f"{name}: use a copy, not the system file"


def flag_values(line: str, *flags: str) -> list[str]:
    """The value of each named flag, as `--flag value` or `--flag=value`."""
    words = shlex.split(line, comments=True)
    values = [after for word, after in zip(words, words[1:] + [""]) if word in flags]
    split = [word.partition("=") for word in words]
    return values + [value for flag, equals, value in split if equals and flag in flags]


def keyless_problems(line: str) -> list[str]:
    """Why a cosign check does not prove that tuna-os signed the artifact."""
    problems = []
    if flag_values(line, "--key"):
        problems.append("uses a key file")
    identities = flag_values(line, "--certificate-identity", "--certificate-identity-regexp")
    if not identities or not all(i.removeprefix("^").startswith(IDENTITY) for i in identities):
        problems.append("no tuna-os certificate identity")
    # An issuer regexp is looser than the one fixed issuer, so it does not count.
    if set(flag_values(line, "--certificate-oidc-issuer")) != {ISSUER}:
        problems.append("no GitHub Actions OIDC issuer")
    return problems


def test_each_documented_cosign_check_requires_our_keyless_identity_and_issuer():
    verify = [(name, line) for name, line in commands() if COSIGN_VERIFY.search(line)]
    assert verify, "no cosign check found, so this test reads nothing"
    bad = {f"{name}: {line}": p for name, line in verify if (p := keyless_problems(line))}
    assert bad == {}


GOOD_IDENTITY = f'--certificate-identity-regexp "{IDENTITY}"'
GOOD_ISSUER = f'--certificate-oidc-issuer "{ISSUER}"'


@pytest.mark.parametrize("flags, accepted", [
    (f"{GOOD_IDENTITY} {GOOD_ISSUER}", True),
    (f"--certificate-identity={IDENTITY}x --certificate-oidc-issuer={ISSUER}", True),
    ("", False),
    (GOOD_IDENTITY, False),
    (GOOD_ISSUER, False),
    (f"# {GOOD_IDENTITY} {GOOD_ISSUER}", False),
    (f'--certificate-identity-regexp ".*" {GOOD_ISSUER}', False),
    (f'--certificate-identity-regexp "https://github.com/tuna-os" {GOOD_ISSUER}', False),
    (f'{GOOD_IDENTITY} --certificate-oidc-issuer "https://example.com"', False),
    (f'{GOOD_IDENTITY} --certificate-oidc-issuer-regexp ".*"', False),
    (f"--key cosign.pub {GOOD_IDENTITY} {GOOD_ISSUER}", False),
    ("--key=cosign.pub", False),
])
def test_the_cosign_rule_rejects_an_unrestricted_check(flags, accepted):
    line = f"cosign verify ghcr.io/tuna-os/yellowfin:gnome {flags}"
    assert COSIGN_VERIFY.search(line)
    assert (keyless_problems(line) == []) is accepted
