"""#5812: a transient 504 on the cosign download must not fail a Promote job.

Run 49887451608 (sailfin:cosmic Promote, "Install cosign for the promoted
index") died on one `curl: (22) ... error: 504` from sigstore/cosign-installer.

Falsification: drop the retry loop from install-cosign.sh and
test_retries_transient_failure fails; skip the sha256 check and
test_checksum_mismatch_fails_closed fails. The ratchet test fails if a workflow
adds a retry-less sigstore/cosign-installer call site, or if one is fixed and
still listed.
"""
import hashlib
import os
import platform
import re
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".github/scripts/install-cosign.sh"
ASSETS = {
    "x86_64": "cosign-linux-amd64",
    "amd64": "cosign-linux-amd64",
    "aarch64": "cosign-linux-arm64",
    "arm64": "cosign-linux-arm64",
}


def _run(tmp_path, bad_sum=False, fails=2):
    # Fail, not skip, on an unknown arch: the fake release must be named the
    # asset install-cosign.sh will request, and CI runs only x86_64/aarch64.
    # A skip here pushed the Ratchet python-skips count to 43 over a budget
    # of 42 (main, 2026-12-18); skipping hides an untested platform.
    machine = platform.machine().lower()
    assert machine in ASSETS, f"install-cosign.sh has no asset for arch {machine!r}"
    asset = ASSETS[machine]
    body = b"#!/bin/sh\necho cosign fake\n"
    digest = "0" * 64 if bad_sum else hashlib.sha256(body).hexdigest()
    rel = tmp_path / "rel" / "v9"
    rel.mkdir(parents=True)
    (rel / asset).write_bytes(body)
    (rel / "cosign_checksums.txt").write_text(f"{digest}  {asset}\n")
    # fake curl: fail the first N calls with exit 22, then copy from the file tree
    bindir = tmp_path / "bin"
    bindir.mkdir()
    counter = tmp_path / "count"
    curl = bindir / "curl"
    curl.write_text(
        f'#!/bin/bash\nn=$(cat {counter} 2>/dev/null || echo 0); echo $((n+1)) > {counter}\n'
        f'[ "$n" -lt {fails} ] && exit 22\n'
        'url=; out=; while [ $# -gt 0 ]; do case $1 in -o) out=$2; shift;; http*|file*) url=$1;; esac; shift; done\n'
        'cp "${url#file://}" "$out"\n'
    )
    curl.chmod(curl.stat().st_mode | stat.S_IEXEC)
    dest = tmp_path / "dest"
    dest.mkdir()
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "COSIGN_INSTALL_DELAY": "0",
           "COSIGN_RELEASE_BASE": f"file://{tmp_path}/rel"}
    r = subprocess.run([str(SCRIPT), "v9", str(dest)], env=env, capture_output=True, text=True)
    return r, dest


def test_retries_transient_failure(tmp_path):
    r, dest = _run(tmp_path)
    assert r.returncode == 0, r.stderr
    assert (dest / "cosign").exists()


def test_checksum_mismatch_fails_closed(tmp_path):
    r, dest = _run(tmp_path, bad_sum=True, fails=0)
    assert r.returncode != 0
    assert not (dest / "cosign").exists()


# Call sites of the retry-less sigstore/cosign-installer action, per file.
# .github/workflows/ is off limits to hive-lite, so these 9 are still open
# (#5812). A maintainer PR replaces each with
# `run: .github/scripts/install-cosign.sh v3.1.6` and deletes its entry here.
# The test is a ratchet, not an xfail: a new call site fails it, and so does a
# fixed one that stays listed. When this dict is empty it is a plain assertion.
KNOWN_RETRYLESS_CALL_SITES = {
    ".github/workflows/attest-sbom.yml": 1,
    ".github/workflows/build-icefish.yml": 1,
    ".github/workflows/build-snapper.yml": 1,
    ".github/workflows/image-installer.yml": 1,
    ".github/workflows/publish-iso-groups.yml": 1,
    ".github/workflows/reusable-build-artifacts.yml": 1,
    ".github/workflows/reusable-build-image.yml": 2,
    ".github/workflows/ubuntu-core-desktop-publish.yml": 1,
}


def test_retryless_cosign_installer_call_sites_only_shrink():
    found = {}
    for p in sorted([*(ROOT / ".github").rglob("*.yml"), *(ROOT / ".github").rglob("*.yaml")]):
        n = sum(
            1
            for line in p.read_text().splitlines()
            if re.search(r"^\s*(-\s+)?uses:\s*sigstore/cosign-installer", line)
        )
        if n:
            found[str(p.relative_to(ROOT))] = n
    assert found == KNOWN_RETRYLESS_CALL_SITES, (
        "retry-less sigstore/cosign-installer call sites changed. Do not add new ones: "
        "use .github/scripts/install-cosign.sou replaced one, remove it from "
        f"KNOWN_RETRYLESS_CALL_SITES. found={found}"
    )
