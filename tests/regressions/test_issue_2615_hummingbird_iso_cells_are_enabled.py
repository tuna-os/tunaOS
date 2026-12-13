"""tunaOS#2615: the Hummingbird desktop cells must reach the ISO stage.

The flatpak/fuse3-libs transaction that blocked ``dnf5 install -y flatpak``
was fixed by PR #2314 and the published Hummingbird package closure
(tuna-os/tunaos-packages#520). The cells still produced no ISO because #4690
had set ``build_iso = false`` for gnome and cosmic while the variant was
dormant. Build Hummingbird is active again, so a disabled cell silently
skips the only stage that can prove a live ISO.

The behavioural test runs the real FULL_MATRIX jq program from
build-variant.yml against tunaos.toml. A source flag that is true must reach
the generated matrix as true; otherwise build_artifacts_s2 has no row and
the ISO job never runs.

Falsification: behavioural. Set either hummingbird desktop flavor back to
``build_iso = false`` and the matrix test gets no ISO row for that cell.
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "tunaos.toml"
WORKFLOW = ROOT / ".github" / "workflows" / "build-variant.yml"


def hummingbird_flavors() -> dict[str, dict]:
    config = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    variant = config["variants"]["hummingbird"]
    return {flavor["id"]: flavor for flavor in variant["flavors"]}


def test_desktop_flavors_are_configured_for_an_iso() -> None:
    flavors = hummingbird_flavors()
    for flavor in ("gnome", "cosmic"):
        assert flavors[flavor]["build_image"] is True
        assert flavors[flavor]["build_iso"] is True, (
            f"hummingbird:{flavor} has no ISO cell; the nightly cannot build "
            "or boot-verify the live medium"
        )
    # base is headless and Tuna Desktop adds no ISO cells.
    assert flavors["base"]["build_iso"] is False
    assert flavors["tuna"]["build_iso"] is False


def generated_hummingbird_rows(tmp_path: Path) -> list[dict]:
    """Run the workflow's own flatten step and return its hummingbird rows."""
    import sys

    sys.path.insert(0, str(ROOT / "scripts" / "lib"))
    import tunaos_config

    config = tunaos_config.load(CONFIG)
    config_json = tmp_path / "build-config.json"
    config_json.write_text(json.dumps(tunaos_config.matrix(config)), encoding="utf-8")

    workflow = WORKFLOW.read_text(encoding="utf-8")
    start = workflow.index("FULL_MATRIX=$(jq -c --arg event ")
    end = workflow.index("make_image_matrix()", start)
    flatten = workflow[start:end]

    script = f"""set -euo pipefail
CONFIG_JSON={shlex.quote(str(config_json))}
FILTER_VARIANT=hummingbird
FILTER_FLAVOR=all
EVENT_NAME=workflow_dispatch
TRIGGERING_ACTOR=test
SCHEDULE_CRON=''
DOW=5
{flatten}
printf '%s' "$FULL_MATRIX"
"""
    env = os.environ.copy()
    env.update({
        "FILTER_VARIANT": "hummingbird",
        "FILTER_FLAVOR": "all",
        "EVENT_NAME": "workflow_dispatch",
        "TRIGGERING_ACTOR": "test",
        "SCHEDULE_CRON": "",
        "DOW": "5",
    })
    result = subprocess.run(
        ["bash", "-c", script],
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )
    return [row for row in json.loads(result.stdout) if row["variant"] == "hummingbird"]


def test_the_real_matrix_schedules_both_iso_cells(tmp_path: Path) -> None:
    rows = {row["flavor"]: row for row in generated_hummingbird_rows(tmp_path)}
    assert rows["gnome"]["build_iso"] is True
    assert rows["cosmic"]["build_iso"] is True
    assert rows["gnome"]["stage"] == 2
    assert rows["cosmic"]["stage"] == 2
