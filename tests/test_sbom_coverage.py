"""Every published platform image has an SBOM attestation, and something checks.

On 2026-12-31, 62 of 243 published platform images had none. Attestation ran
only once, off the build that pushed the image, so a miss was permanent until
the image was rebuilt and promoted. These tests pin the two causes and the check.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"

_spec = importlib.util.spec_from_file_location(
    "sbom_coverage", ROOT / "scripts/check-sbom-coverage.py"
)
coverage = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(coverage)


def _workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text())


def test_no_workflow_run_filter_holds_a_character_class():
    """`Build Wahoo [experimental]` as a glob matches `Build Wahoo e`, not itself.

    No stingray, wahoo or wolffish build was ever attested or re-run.
    """
    bad = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        doc = yaml.safe_load(path.read_text())
        on = doc.get("on", doc.get(True)) or {}
        run = on.get("workflow_run") if isinstance(on, dict) else None
        bad += [
            f"{path.name}: {name}"
            for name in (run or {}).get("workflows", [])
            if re.search(r"[\[\]]", name)
        ]
    assert not bad, f"these names never match; take the brackets out: {bad}"


def test_the_backfill_signs_as_the_workflow_that_attests_builds():
    jobs = _workflow("attest-sbom.yml")["jobs"]
    assert {"plan", "backfill", "coverage"} <= set(jobs)
    assert jobs["backfill"]["permissions"]["id-token"] == "write"
    assert "refs/heads/main" in jobs["plan"]["if"]


def _rows(*platforms: str) -> list[dict]:
    return [
        {"publication": {"repository": "ghcr.io/o/img", "tag": "gnome"}, "target": {"platform": p}}
        for p in platforms
    ]


def _registry(monkeypatch, predicates: dict[str, str]):
    index = {
        "manifests": [
            {"digest": "sha256:aa", "platform": {"os": "linux", "architecture": "amd64"}},
            {
                "digest": "sha256:bb",
                "platform": {"os": "linux", "architecture": "arm64", "variant": "v8"},
            },
        ]
    }

    def manifest(repository: str, reference: str):
        if reference == "gnome":
            return index, ""
        if reference in predicates:
            return {
                "manifests": [
                    {"annotations": {"dev.sigstore.bundle.predicateType": predicates[reference]}}
                ]
            }, ""
        return None

    monkeypatch.setattr(coverage, "manifest", manifest)


def test_a_signature_alone_is_not_an_sbom(monkeypatch):
    _registry(
        monkeypatch,
        {"sha256-aa": coverage.SPDX, "sha256-bb": "https://sigstore.dev/cosign/sign/v1"},
    )
    rows = _rows("linux/amd64", "linux/arm64", "linux/amd64/v2")
    results = [coverage.check(row) for row in rows]
    assert [r["status"] for r in results] == ["attested", "missing", "unpublished"]
    assert coverage.backfill_matrix(results + results) == [
        {
            "ref": "ghcr.io/o/img@sha256:bb",
            "name": "img:gnome linux/arm64",
            "runner": "ubuntu-24.04-arm",
        }
    ]


def test_an_unreadable_registry_is_not_a_pass(monkeypatch):
    def manifest(repository: str, reference: str):
        raise TimeoutError("read timed out")

    monkeypatch.setattr(coverage, "manifest", manifest)
    assert coverage.check(_rows("linux/amd64")[0])["status"] == "error"
