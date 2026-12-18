"""#5812: a transient 504 on the cosign download must not fail a Promote job.

Run 49887451608 (sailfin:cosmic Promote, "Install cosign for the promoted
index") died on one `curl: (22) ... error: 504` from sigstore/cosign-installer.

Falsification: drop the retry loop from install-cosign.sh and
test_retries_transient_failure fails; skip the sha256 check and
test_checksum_mismatch_fails_closed fails. The workflow test fails while any
workflow still uses the retry-less sigstore/cosign-installer action.
"""
import hashlib
import os
import platform
import re
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".github/scripts/install-cosign.sh"
ASSETS = {
    "x86_64": "cosign-linux-amd64",
    "amd64": "cosign-linux-amd64",
    "aarch64": "cosign-linux-arm64",
    "arm64": "cosign-linux-arm64",
}


def _run(tmp_path, bad_sum=False, fails=2):
    asset = ASSETS.get(platform.machine().lower())
    if asset is None:
        pytest.skip(f"unsupported arch {platform.machine()}")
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


@pytest.mark.xfail(
    reason="#5812: .github/workflows/ is off limits to hive-lite; a maintainer must replace "
    "each `uses: sigstore/cosign-installer@...` step with `run: .github/scripts/install-cosign.sh "
    "<version>`. Remove this marker in that PR.",
    strict=False,
)
def test_no_workflow_uses_retryless_cosign_installer():
    offenders = [
        f"{p.relative_to(ROOT)}:{i}"
        for p in sorted((ROOT / ".github").rglob("*.yml"))
        for i, line in enumerate(p.read_text().splitlines(), 1)
        if re.search(r"uses:\s*sigstore/cosign-installer", line)
    ]
    assert not offenders, f"retry-less cosign installer still used at: {offenders}"
