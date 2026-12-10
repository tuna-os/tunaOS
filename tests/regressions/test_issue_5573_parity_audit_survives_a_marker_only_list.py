"""tunaOS#5573: the daily parity audit died at the first marker-only list.

Package Parity runs 47930091284 and 48157818291 printed bonito-rawhide's row
and then exited 1 with no message. gurnard:base and grouper:base publish only
the "# NO PACKAGE DATABASE IN IMAGE" marker (tunaos-packages#135); names()
filtered the comments, grep matched nothing and exited 1, and pipefail with
set -e ended the whole --audit. Every cell after gurnard, and every desktop
after gnome, went unmeasured, so docs/MATRIX-STATUS.md kept parity evidence
from before the rebuilt images and withdrew it as digest-mismatch.

The audit now records a marker-only base or desktop as unmeasured (rendered
not-tested, never ok or BROKEN) and goes on to the next variant.

Falsification: restore the bare grep in names(), or drop the zero-count
branch, and a test fails.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/package-parity.sh"
MARKER = "# NO PACKAGE DATABASE IN IMAGE\n# ghcr.io/tuna-os/gurnard:base-linux-amd64\n"


def _packages(count: int) -> str:
    return "".join(f"pkg{i:03d}\t1\n" for i in range(count))


def _audit(tmp_path: Path, lists: dict[str, str]) -> tuple[subprocess.CompletedProcess, list[dict]]:
    # The roster comes from the fixture config only through yq (CI installs it).
    assert shutil.which("yq"), "yq is required"
    cache = tmp_path / "cache/tuna-parity"
    cache.mkdir(parents=True)
    for ref, text in lists.items():
        (cache / f"{ref.replace(':', '_')}.txt").write_text(text)
    config = tmp_path / "build-config.yml"
    config.write_text("variants:\n  - id: gurnard\n  - id: bonito\n")
    out = tmp_path / "parity.jsonl"
    env = {**os.environ, "XDG_CACHE_HOME": str(tmp_path / "cache"),
           "TUNAOS_BUILD_CONFIG": str(config), "PARITY_JSON": str(out),
           "TUNA_REGISTRY": "registry.invalid/tuna-os"}
    env.pop("TUNA_PARITY_REFRESH", None)
    result = subprocess.run(["bash", str(SCRIPT), "--audit", "gnome"], env=env,
                            capture_output=True, text=True, timeout=60)
    rows = [json.loads(line) for line in out.read_text().splitlines()] if out.exists() else []
    return result, rows


def test_a_marker_only_base_is_unmeasured_and_the_audit_goes_on(tmp_path):
    result, rows = _audit(tmp_path, {
        "gurnard:base": MARKER, "gurnard:gnome": _packages(300),
        "bonito:base": _packages(100), "bonito:gnome": _packages(500),
    })
    assert result.returncode == 0, result.stderr
    verdicts = {row["cell"]: row["verdict"] for row in rows}
    assert verdicts["gurnard:gnome"].startswith("unmeasured")
    assert verdicts["bonito:gnome"] == "ok"


def test_a_marker_only_desktop_is_unmeasured_not_broken(tmp_path):
    result, rows = _audit(tmp_path, {
        "gurnard:base": _packages(100), "gurnard:gnome": MARKER,
        "bonito:base": _packages(100), "bonito:gnome": _packages(500),
    })
    assert result.returncode == 0, result.stderr
    verdicts = {row["cell"]: row["verdict"] for row in rows}
    assert verdicts["gurnard:gnome"].startswith("unmeasured")
    assert not verdicts["gurnard:gnome"].startswith("BROKEN")
    assert verdicts["bonito:gnome"] == "ok"
