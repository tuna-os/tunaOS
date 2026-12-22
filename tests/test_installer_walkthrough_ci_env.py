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
