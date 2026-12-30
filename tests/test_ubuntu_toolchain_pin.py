"""The bootc toolchain of the Ubuntu images is the build that links OpenSSL 3.

build-toolchain.yml re-pushes the same version tag. The v1.16.11 push of
2026-12-29 links libssl.so.4, which Ubuntu 26.04 does not have
(docs/ci-troubleshooting/failures/2026-12-30-sid-toolchain-openssl-4-ubuntu-build.md).
This runs the selection of each Containerfile and reads the reference it pulls.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FILES = {"Containerfile.ubuntu": ("amd64", "arm64"), "snapper/Containerfile": ("amd64",)}


def pulled(path, version, arch):
    text = (ROOT / path).read_text().replace("\\\n", " ")
    step = re.search(r'case "\$\{BOOTC_VERSION\}[^"]*" in(?:(?!esac).)*DIGEST.*?esac', text, re.S)[0]
    ref = re.search(r'oras pull ("[^"]*bootc-toolchain-sid[^"]*")', text)[1]
    script = f"BOOTC_VERSION={version} TARGETARCH={arch}; {step}; echo {ref}"
    return subprocess.run(["bash", "-euc", script], check=True, capture_output=True, text=True).stdout.strip()


@pytest.mark.parametrize(("path", "arch"), [(p, a) for p, arches in FILES.items() for a in arches])
def test_the_republished_version_is_taken_by_digest_and_others_by_tag(path, arch):
    base = "ghcr.io/tuna-os/bootc-toolchain-sid"
    assert re.fullmatch(re.escape(f"{base}:v1.16.11-{arch}") + r"@sha256:[0-9a-f]{64}", pulled(path, "v1.16.11", arch))
    assert pulled(path, "v9.9.9", arch) == f"{base}:v9.9.9-{arch}"


def test_both_files_use_the_same_amd64_build_and_no_architecture_shares_one():
    amd64, arm64 = (pulled("Containerfile.ubuntu", "v1.16.11", arch) for arch in ("amd64", "arm64"))
    assert amd64 == pulled("snapper/Containerfile", "v1.16.11", "amd64")
    assert amd64.split("@")[1] != arm64.split("@")[1]
