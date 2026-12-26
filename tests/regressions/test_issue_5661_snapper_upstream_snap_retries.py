"""Issue #5661: one apt timeout in the KDE session snap build failed the gate.

Run 51872247692, ``gate (kde)``: inside the LXD instance of the upstream
plasma-desktop-session recipe, snapcraft said ``Failed to refresh package
list: failed to run apt update`` and the job stopped. The recipe's apt source,
origin.archive.neon.kde.org, times out on some requests. The in-house snaps of
``snaps()`` already try three times; ``build_upstream`` tried once.

Falsification: behavioral. Run the build once in ``build_upstream`` of
snapper/ci.sh and test_a_build_that_fails_once_is_tried_again fails.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CI = (ROOT / "snapper/ci.sh").read_text()


def build(tmp_path: Path, failures: int) -> tuple[subprocess.CompletedProcess, int]:
    """Run build_upstream with a recipe whose first `failures` runs fail."""
    function = re.search(r"^build_upstream\(\) \{\n.*?^\}$", CI, re.MULTILINE | re.DOTALL).group(0)
    recipe = tmp_path / "here/snaps/demo/upstream.env"
    recipe.parent.mkdir(parents=True)
    recipe.write_text(
        "REPO=repo COMMIT=commit ASSET=demo.snap OUTPUT=demo.snap\n"
        f"BUILD='echo x >>{tmp_path}/tries; [ $(wc -l <{tmp_path}/tries) -gt {failures} ] && touch demo.snap'\n"
    )
    (tmp_path / "local").mkdir()
    script = f"""set -euo pipefail
HERE={tmp_path}/here W={tmp_path} EV={tmp_path} LOCAL={tmp_path}/local USER=nobody
log() {{ :; }}; lxd_setup() {{ :; }}; sleep() {{ :; }}; unsquashfs() {{ echo "version: 1"; }}
git() {{ [ "$1" != init ] || mkdir -p "$3"; }}
sudo() {{ case "$1" in -u) shift 2; "$@" ;; rm) "$@" ;; esac; }}
{function}
build_upstream demo
"""
    run = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    return run, len((tmp_path / "tries").read_text().splitlines())


def test_a_build_that_fails_once_is_tried_again(tmp_path):
    run, tries = build(tmp_path, failures=1)
    assert run.returncode == 0, run.stdout + run.stderr
    assert tries == 2
    assert (tmp_path / "local/demo.snap").is_file()


def test_a_build_that_always_fails_stops_after_three_tries(tmp_path):
    run, tries = build(tmp_path, failures=99)
    assert run.returncode != 0
    assert tries == 3
    assert "upstream snap demo failed to build" in run.stderr
