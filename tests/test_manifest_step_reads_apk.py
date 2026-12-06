"""`Publish package manifest` must read wolffish's apk database (tunaOS#5357).

Without an apk branch the step exits 1 on `UNKNOWN-PACKAGE-MANAGER`, the
manifest is never published, and the SBOM fallback has nothing to read.
"""

import re
import subprocess
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/reusable-build-image.yml"


def _apk_line() -> str:
    m = re.search(r"elif command -v apk .*?then (apk info -v \| .*?done)$", WORKFLOW.read_text(), re.M)
    assert m, "the manifest step has no apk branch"
    return m.group(1)


def test_manifest_step_has_an_apk_branch():
    assert "apk info -v" in _apk_line()


def test_apk_branch_emits_name_tab_version():
    cmd = _apk_line().replace("apk info -v", "printf 'libstdc++-15.2.0-r3\\nca-certificates-bundle-20250911-r0\\n'", 1)
    out = subprocess.run(["sh", "-c", cmd], capture_output=True, text=True, check=True).stdout
    assert out.splitlines() == [
        "libstdc++\t15.2.0-r3",
        "ca-certificates-bundle\t20250911-r0",
    ]
