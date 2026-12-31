"""Issue #6466: a KDE neon outage kept ``gate (kde)`` red for days.

Run 52889287451: all three tries of the plasma-desktop-session recipe ended at
``502 Bad Gateway`` on archive.neon.kde.org/release/dists/resolute/InRelease.
A gate now tests with the recipe's release asset, pinned by digest; a build
that publishes still fails.

Falsification: behavioral. Drop the UPSTREAM_FALLBACK condition of
build_upstream and test_publish_never_uses_the_release_asset fails; drop the
digest check and test_an_asset_with_another_digest_is_refused fails.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CI = (ROOT / "snapper/ci.sh").read_text()
ASSET = b"release asset"
DIGEST = hashlib.sha256(ASSET).hexdigest()


def build(tmp_path: Path, fallback: str, digest: str = DIGEST) -> subprocess.CompletedProcess:
    """Run build_upstream with a recipe that never builds."""
    functions = "\n".join(
        re.search(rf"^{name}\(\) \{{\n.*?^\}}$", CI, re.MULTILINE | re.DOTALL).group(0)
        for name in ("snapcraft_log_tail", "fallback_snap", "build_upstream")
    )
    recipe = tmp_path / "here/snaps/demo/upstream.env"
    recipe.parent.mkdir(parents=True)
    (tmp_path / "asset").write_bytes(ASSET)
    (tmp_path / "local").mkdir()
    recipe.write_text(
        "REPO=repo COMMIT=commit ASSET=demo.snap OUTPUT=demo.snap BUILD=false\n"
        f"FALLBACK_URL=file://{tmp_path}/asset FALLBACK_SHA256={digest}\n"
    )
    script = f"""set -euo pipefail
HOME={tmp_path} HERE={tmp_path}/here W={tmp_path} EV={tmp_path} LOCAL={tmp_path}/local USER=nobody
UPSTREAM_FALLBACK={fallback}
log() {{ :; }}; lxd_setup() {{ :; }}; sleep() {{ :; }}
git() {{ [ "$1" != init ] || mkdir -p "$3"; }}
sudo() {{ case "$1" in -u) shift 2; "$@" ;; rm) "$@" ;; esac; }}
{functions}
build_upstream demo
"""
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True)


def test_a_gate_uses_the_release_asset_and_records_it(tmp_path):
    run = build(tmp_path, fallback="1")
    assert run.returncode == 0, run.stdout + run.stderr
    assert (tmp_path / "local/demo.snap").read_bytes() == ASSET
    assert f"FALLBACK release asset demo.snap sha256 {DIGEST}" in (tmp_path / "facts.txt").read_text()


def test_publish_never_uses_the_release_asset(tmp_path):
    run = build(tmp_path, fallback="")
    assert run.returncode != 0
    assert not (tmp_path / "local/demo.snap").exists()


def test_an_asset_with_another_digest_is_refused(tmp_path):
    run = build(tmp_path, fallback="1", digest="0" * 64)
    assert run.returncode != 0
    assert not (tmp_path / "local/demo.snap").exists()


def test_only_the_gate_job_allows_the_fallback():
    jobs = yaml.safe_load((ROOT / ".github/workflows/build-snapper.yml").read_text())["jobs"]
    allowed = {
        name for name, job in jobs.items() for step in job["steps"]
        if "UPSTREAM_FALLBACK" in (step.get("env") or {})
    }
    assert allowed == {"gate"}
