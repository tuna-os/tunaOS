"""tunaOS#5403: the negativo17 repo fetch failed on one refused connection.

`curl --retry` skips connection failures (exit 7), which is what an outage at
negativo17.org looks like. Only `--retry-all-errors` retries them.
Falsification: the old line, `curl --retry 3 -fsSL`, has no
`--retry-all-errors`, so this test fails on it.
"""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]


def test_negativo17_repo_fetch_retries_connection_failures():
    script = (ROOT / "build_scripts/10-base-packages.sh").read_text()
    # Join backslash continuations so the whole command is one line.
    text = re.sub(r"\\\n\s*", " ", script)
    fetches = [
        line
        for line in text.splitlines()
        if "curl" in line
        and "negativo17.org/repos" in line
        and not line.lstrip().startswith("#")
    ]
    assert fetches, "no curl fetch of the negativo17 repo file found"
    for line in fetches:
        assert "--retry-all-errors" in line, line
