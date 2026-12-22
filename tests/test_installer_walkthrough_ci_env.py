"""CI callers must preserve the job-summary path through sudo."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("workflow", "invocation"),
    [
        (
            ".github/workflows/iso-e2e.yml",
            r"sudo\s+--preserve-env=[^\n]*\bGITHUB_STEP_SUMMARY\b[^\n]*"
            r"\n\s*\./scripts/iso-e2e\.sh",
        ),
        (
            ".github/workflows/installer-smoke.yml",
            r"sudo\s+--preserve-env=[^\n]*\bGITHUB_STEP_SUMMARY\b[^\n]*"
            r"\n\s*python3 scripts/installer-walkthrough\.py",
        ),
    ],
)
def test_walkthrough_ci_caller_preserves_job_summary(workflow, invocation):
    source = (ROOT / workflow).read_text(encoding="utf-8")

    assert re.search(invocation, source), (
        f"{workflow} must preserve GITHUB_STEP_SUMMARY through its walkthrough sudo"
    )


def test_installer_smoke_passes_the_variant_to_the_walkthrough():
    """A dev ISO can show a local image ref, so the Image row cannot name it."""
    source = (ROOT / ".github/workflows/installer-smoke.yml").read_text(encoding="utf-8")
    step = source.split("- name: Installer walkthrough + verification", 1)[1]
    step = step.split("- name:", 1)[0]

    assert "VARIANT: ${{ matrix.variant }}" in step
    assert re.search(
        r"sudo\s+--preserve-env=[^\n]*\bVARIANT\b[^\n]*"
        r"\n\s*python3 scripts/installer-walkthrough\.py", step)
