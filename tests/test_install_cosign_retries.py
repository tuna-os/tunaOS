"""#5812: install-cosign.sh must survive a transient 504 and verify the checksum."""
import hashlib, os, stat, subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / ".github/scripts/install-cosign.sh"


def _run(tmp_path, bad_sum=False, fails=2):
    asset = {"x86_64": "cosign-linux-amd64", "aarch64": "cosign-linux-arm64"}[os.uname().machine]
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
