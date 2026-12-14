"""tunaOS#5746: matrix board sections and provenance must agree after bind_build_contract().

What shipped: Matrix Status scheduled run 49161630510 (and workflow_run
49181780776) on 2026-12-13 failed in scripts/check-matrix-snapshot.py with:

    Invalid committed matrix snapshot: matrix parity headline disagrees with retained cells

scripts/gen-matrix-status.py copied contract, omissions, and parity into
composite_* dicts and ran bind_build_contract() only on those copies.
composite_section() wrote those bound verdicts into docs/matrix-provenance.json
(and summary), while parity_section(), omissions_section(), and the Desktop
Contract Sweep section still rendered the unbound sweep-only dicts. When a
build's Desktop contract job scored a cell whose sweep result was absent or
disagreed (skipjack:xfce, stingray:gnome, stingray:kde, yellowfin:cosmic in run
49161630510), the board headline disagreed with the provenance cells.

What the test holds: build_pair() with bind_build_contract() moving parity,
desktop, and no_silent_omissions verdicts produces a document and provenance
payload whose headlines, tables, summary, and retained cells agree under
matrix_snapshot.validate_snapshot().

Falsification: behavioural. Calling gms.build_pair() where a cell is missing
from parity_results() or stale-failing in contract_results() while its build's
Desktop contract job passes on the promoted digest, then validating the pair with
matrix_snapshot.validate_snapshot(), raises ValueError("matrix parity headline
disagrees with retained cells") or ValueError("matrix desktop headline disagrees
with retained cells") on the unfixed code and passes after the fix.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"

_GMS_SPEC = importlib.util.spec_from_file_location(
    "gen_matrix_status_5746", SCRIPTS / "gen-matrix-status.py"
)
assert _GMS_SPEC is not None and _GMS_SPEC.loader is not None
gms = importlib.util.module_from_spec(_GMS_SPEC)
sys.modules["gen_matrix_status_5746"] = gms
_GMS_SPEC.loader.exec_module(gms)

_MS_SPEC = importlib.util.spec_from_file_location(
    "matrix_snapshot_5746", SCRIPTS / "matrix_snapshot.py"
)
assert _MS_SPEC is not None and _MS_SPEC.loader is not None
ms = importlib.util.module_from_spec(_MS_SPEC)
sys.modules["matrix_snapshot_5746"] = ms
_MS_SPEC.loader.exec_module(ms)

NEW = "sha256:" + "a" * 64
OLD = "sha256:" + "b" * 64


def _render_and_validate(
    *,
    contract_raw: dict,
    omissions: dict,
    parity: dict,
    parity_cache_rows: list[dict],
    baseline_rows: list[dict],
    stage: dict,
) -> tuple[str, dict]:
    matrix = {"bonito": {"gnome"}}
    criteria = [
        {"id": "builds", "enforcement": "blocking"},
        {"id": "desktop", "enforcement": "blocking"},
        {"id": "parity", "enforcement": "blocking"},
        {"id": "no_silent_omissions", "enforcement": "advisory"},
        {"id": "install", "enforcement": "advisory"},
        {"id": "lifecycle", "enforcement": "advisory"},
        {"id": "iso", "enforcement": "advisory"},
    ]

    def fake_matrix(flag, desktops_only=False):
        return matrix

    def fake_collect(workflow, pattern, expected, key_fn):
        return {}, ""

    with (
        mock.patch.object(gms, "_matrix", side_effect=fake_matrix),
        mock.patch.object(gms, "iso_matrix", return_value=matrix),
        mock.patch.object(gms, "luks_matrix", return_value=matrix),
        mock.patch.object(gms, "lifecycle_sweep_jobs", return_value=set()),
        mock.patch.object(gms, "_collect_latest_results", side_effect=fake_collect),
        mock.patch.object(gms, "lifecycle_results", return_value={}),
        mock.patch.object(gms, "latest_results", return_value={}),
        mock.patch.object(gms, "overlay_tags", return_value=set()),
        mock.patch.object(gms, "contract_results", return_value=contract_raw),
        mock.patch.object(gms, "omissions_results", return_value=omissions),
        mock.patch.object(gms, "parity_results", return_value=parity),
        mock.patch.object(gms, "_baseline_cells", return_value=(baseline_rows, "2026-12-13", "100")),
        mock.patch.object(gms, "_PARITY_CACHE", (parity_cache_rows, "2026-12-13", "200")),
        mock.patch.object(gms, "build_stage_results", return_value=stage),
        mock.patch.object(gms, "load_green_criteria", return_value=criteria),
        mock.patch.object(gms, "load_digest_cutover", return_value=None),
    ):
        generated, provenance = gms.build_pair(None)

    payload = {
        "about": "test",
        "summary": gms.factory_health_summary(provenance, generated),
        "cells": provenance,
        "snapshot_context": {
            "kind": "live-collection",
            "configuration_sha256": {
                name: ms.configuration_digest(name, ROOT) for name in ms.CONFIGURATION_FILES
            },
        },
    }
    payload["snapshot"] = ms.snapshot_identity(generated, payload)
    # Round-trip through JSON to match check-matrix-snapshot.py's input types.
    payload = json.loads(json.dumps(payload))
    ms.validate_snapshot(generated, payload, ROOT)
    return generated, payload


def _stage(date: str = "2026-12-13", run_id: str = "900") -> dict:
    return {
        "bonito": {
            "jobs": {("gnome", "Promote"): "success", ("gnome", "Gate"): "success"},
            "date": date,
            "run_id": run_id,
            "cell_run": {"gnome": (date, run_id)},
            "tested": {"gnome": {"amd64": NEW}},
            "promoted": {"gnome": {"amd64": NEW}},
            "contract": {
                "gnome": {
                    "digest": {"amd64": NEW},
                    "desktop": "success",
                    "no_silent_omissions": "success",
                    "parity": "success",
                    "date": date,
                    "run_id": run_id,
                }
            },
        }
    }


def test_build_parity_verdict_matches_board_and_provenance_when_sweep_missed_cell():
    generated, payload = _render_and_validate(
        contract_raw={"bonito:gnome": ("pass", "2026-12-13", "100")},
        omissions={"bonito:gnome": ("success", "2026-12-13", "100")},
        parity={},
        parity_cache_rows=[],
        baseline_rows=[{"cell": "bonito:gnome", "tested_digest": f"amd64={NEW}"}],
        stage=_stage(),
    )
    assert "**1 of 1** cells at parity (1 measured, 0 never measured)." in generated
    assert payload["summary"]["parity"] == {"passed": 1, "tested": 1, "total": 1}
    assert payload["cells"]["bonito:gnome"]["parity"]["verdict"] == "pass"


def test_build_desktop_and_omissions_verdicts_match_board_when_sweep_was_stale_or_missing():
    generated, payload = _render_and_validate(
        contract_raw={"bonito:gnome": ("missing", "2026-12-12", "100")},
        omissions={},
        parity={"bonito:gnome": ("failure", "2026-12-12", "200")},
        parity_cache_rows=[{"cell": "bonito:gnome", "tested_digest": f"amd64={OLD}"}],
        baseline_rows=[{"cell": "bonito:gnome", "tested_digest": f"amd64={OLD}"}],
        stage=_stage(),
    )
    assert "**1 of 1** cells satisfy `build_scripts/checks/verify-desktop-experience.sh` (1 tested, 0 never tested)." in generated
    assert "**1 of 1** cells clean (1 read, 0 never read)." in generated
    assert "**1 of 1** cells at parity (1 measured, 0 never measured)." in generated
    assert "outside the counts above" not in generated
    assert payload["summary"]["desktop"] == {"passed": 1, "tested": 1, "total": 1}
    assert payload["summary"]["parity"] == {"passed": 1, "tested": 1, "total": 1}
    assert payload["cells"]["bonito:gnome"]["no_silent_omissions"]["verdict"] == "pass"
