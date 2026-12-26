"""Live-overlay cells skip platforms their base image does not publish, and the
customize container gets the GHCR package shim for repo.tunaos.org (#4506)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = "ghcr.io/example"


def row(image: str, arch: str) -> dict:
    variant, flavor = image.split(":")
    return {"variant": variant, "flavor": flavor, "image": image, "platform": f"linux/{arch}"}


def run(tmp_path: Path, rows: list[dict], indexes: dict):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps(indexes))
    (bin_dir / "skopeo").write_text(f"""#!{sys.executable}
import json, sys
ref = sys.argv[-1].removeprefix("docker://{DEST}/")
answer = json.load(open({str(answers)!r})).get(ref)
if answer is None:
    sys.exit("error: manifest unknown")
print(json.dumps(answer))
""")
    (bin_dir / "skopeo").chmod(0o755)
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts/live_overlay_platform_filter.py"), DEST],
        input=json.dumps({"include": rows}), text=True, capture_output=True,
        env=os.environ | {"PATH": f"{bin_dir}:{os.environ['PATH']}"})


def index(*arches: str) -> dict:
    return {"manifests": [{"platform": {"os": "linux", "architecture": a}} for a in arches]}


def cells(result) -> list[tuple[str, str]]:
    assert result.returncode == 0, result.stderr
    return [(r["image"], r["platform"]) for r in json.loads(result.stdout)["include"]]


def test_a_platform_the_base_does_not_publish_is_skipped_with_the_reason(tmp_path):
    result = run(tmp_path, [row("marlin:kde", "amd64"), row("marlin:kde", "arm64"),
                            row("marlin:gnome", "arm64")],
                 {"marlin:kde": index("amd64"), "marlin:gnome": index("amd64", "arm64")})
    assert cells(result) == [("marlin:kde", "linux/amd64"), ("marlin:gnome", "linux/arm64")]
    assert "skipping marlin:kde [linux/arm64]" in result.stderr


def test_an_unreadable_base_keeps_the_cell_so_the_build_reports_it(tmp_path):
    assert cells(run(tmp_path, [row("marlin:kde", "arm64")], {})) == [("marlin:kde", "linux/arm64")]


def test_the_workflow_filters_platforms_and_serves_the_repo_shim():
    text = (ROOT / ".github/workflows/live-overlay.yml").read_text()
    assert text.index("live_overlay_platform_filter.py") < text.index("python3 scripts/live_overlay_installer_pin.py")
    assert "ghcr-repo-shim.py" in text and "TUNA_REPO_SHIM_ADDR" in text
    assert "build_scripts/lib/tunaos-repo.sh" in text
