"""Snapshots that exist only as artifacts must reach the repository."""

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/collect-adoption-snapshots.sh"

# Runs 2 (current) and 1 hold an artifact; run 3's artifact has expired.
GH = r"""#!/usr/bin/env bash
case "$1 $2" in
"api repos/o/r/actions/workflows/"*) printf '1\n3\n' ;;
"api repos/o/r/actions/runs/3/"*) echo 0 ;;
"api repos/o/r/actions/runs/"*) echo 1 ;;
"run download")
	dir="${@: -1}"
	mkdir -p "$dir"
	if [[ "$3" == 1 ]]; then
		echo old >"$dir/2026-11-01.md"
		echo changed >"$dir/2026-10-22.md"
		echo no >"$dir/notes.txt"
	else
		echo new >"$dir/2027-01-01.md"
	fi
	;;
*) exit 1 ;;
esac
"""


def test_missing_snapshots_are_added_and_existing_ones_are_kept(tmp_path):
    gh = tmp_path / "bin/gh"
    gh.parent.mkdir()
    gh.write_text(GH)
    gh.chmod(0o755)
    dest = tmp_path / "snapshots"
    dest.mkdir()
    (dest / "2026-10-22.md").write_text("kept\n")
    subprocess.run(
        ["bash", str(SCRIPT), str(dest)],
        env={
            "PATH": f"{gh.parent}:{os.environ['PATH']}",
            "GITHUB_REPOSITORY": "o/r",
            "GITHUB_RUN_ID": "2",
        },
        check=True,
    )
    assert sorted(p.name for p in dest.iterdir()) == ["2026-10-22.md", "2026-11-01.md", "2027-01-01.md"]
    assert (dest / "2026-10-22.md").read_text() == "kept\n"
