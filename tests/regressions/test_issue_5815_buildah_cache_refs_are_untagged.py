"""tunaOS#5815: Build Image failed within seconds on every variant (run 50590332186).

buildah's --cache-from/--cache-to take a bare repository of cache entries and
reject a reference with a tag or digest. 4bfd346 added a tagged published
image as a second --cache-from. Falsification: with that flag present the
operand ends in `:<tag>` and this test fails.
"""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/reusable-build-image.yml"
STEP = "Configure buildah registry layer cache"


def _script():
    data = yaml.safe_load(WORKFLOW.read_text())
    for job in data["jobs"].values():
        for step in job.get("steps", []):
            if step.get("name") == STEP:
                return step["run"]
    raise AssertionError(f"step {STEP!r} not found")


def _flag_operands(script):
    lines = [l for l in script.splitlines() if not l.lstrip().startswith("#")]
    text = "\n".join(lines)
    return re.findall(r"--cache-(?:from|to)[ =](\S+)", text)


def test_cache_operands_exist():
    ops = _flag_operands(_script())
    assert any(o.startswith("${CACHE_REPO}") for o in ops)


def test_cache_operands_have_no_tag_or_digest():
    for op in _flag_operands(_script()):
        op = op.strip("\"'")
        last = op.rsplit("/", 1)[-1]
        assert "@" not in op, f"{op}: digest in cache reference"
        assert ":" not in last, f"{op}: tag in cache reference"
