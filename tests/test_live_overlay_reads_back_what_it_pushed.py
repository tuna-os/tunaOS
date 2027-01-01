"""GHCR can answer with "manifest unknown", or with the old manifest of an
overwritten tag, just after a push. Three of the first 31 overlay builds of run
51192711616 failed on that, two of them without a message."""

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
BASE = "sha256:" + "a" * 64
OLD = json.dumps({"mediaType": "application/vnd.oci.image.manifest.v1+json"})

SKOPEO = r"""#!/usr/bin/env bash
ref="${@: -1}"; echo "$ref" >> "$STATE/reads"
n=$(grep -cxF "$ref" "$STATE/reads")
((n > FAILURES)) || { echo "manifest unknown" >&2; exit 1; }
# The tag keeps naming the old manifest; only the digest finds the new one.
if [[ "$ref" == *@sha256:* ]]; then
  [[ -f "$STATE/pushed" && "$ref" == *"@sha256:$(sha256sum "$STATE/pushed" | cut -d' ' -f1)" ]] && cat "$STATE/pushed"
else
  cat "$STATE/old"
fi
"""
CURL = r"""#!/usr/bin/env bash
cat >/dev/null
for a in "$@"; do [[ "$a" == @* ]] && { cp "${a#@}" "$STATE/pushed"; exit; }; done
echo '{"token":"t"}'
"""


def annotate_and_read_back(tmp_path, failures):
    workflow = yaml.safe_load((REPO / ".github/workflows/live-overlay.yml").read_text())
    step = next(s["run"] for s in workflow["jobs"]["overlay"]["steps"]
                if s.get("name") == "Run live customize and publish overlay")
    block = re.search(r'^PLATFORM_DIGEST="\$\(\n.*?^\)"\n', step, re.S | re.M).group(0)
    for name, body in {"skopeo": SKOPEO, "curl": CURL}.items():
        (tmp_path / name).write_text(body)
        (tmp_path / name).chmod(0o755)
    (tmp_path / "old").write_text(OLD)
    env = os.environ | {
        "PATH": f"{tmp_path}:{os.environ['PATH']}", "STATE": str(tmp_path), "FAILURES": str(failures),
        "PLATFORM_DIGEST_RETRY_WAITS": "0 0", "OUT": "ghcr.io/tuna-os/live-overlay:x", "BASE_DIGEST": BASE,
        "GITHUB_ACTOR": "a", "GH_TOKEN": "t",
    }
    script = f'set -euo pipefail\nsource scripts/lib/platform-digest.sh\n{block}\necho "$PLATFORM_DIGEST"'
    return subprocess.run(["bash", "-c", script], cwd=REPO, env=env, capture_output=True, text=True)


@pytest.mark.parametrize("failures", [0, 2])
def test_the_receipt_names_the_annotated_manifest_while_the_tag_is_old(tmp_path, failures):
    result = annotate_and_read_back(tmp_path, failures)
    assert result.returncode == 0, result.stderr
    pushed = (tmp_path / "pushed").read_bytes()
    assert result.stdout.strip() == "sha256:" + hashlib.sha256(pushed).hexdigest()
    assert json.loads(pushed)["annotations"] == {"org.tunaos.live-overlay.base-digest": BASE}


def test_a_manifest_that_never_appears_fails_with_a_reason(tmp_path):
    result = annotate_and_read_back(tmp_path, failures=9)
    assert result.returncode != 0
    assert "still not readable after the push" in result.stderr
