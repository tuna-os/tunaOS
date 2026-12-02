"""#4739: Snapshot upstreams failed its size budget for weeks.

Run 46520146215 measured files=475/300, bytes=11328002/2097152,
changed_paths=271/150. bluefin-lts system_files alone held ~11 MiB of icons,
logos and ICC profiles. The sync now drops binary assets, and the budget leaves
room for the ~425 text files that remain.

Falsification: structural. Remove the binary-extension exclude loop from
sync-upstream-snapshots.sh, or move it after the first include, and
test_binary_assets_excluded_before_includes fails; put the old 300/150 budget
back in the workflow or the check script and test_budget_fits_measured_text_tree
fails.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SYNC = (ROOT / "scripts/sync-upstream-snapshots.sh").read_text()
WORKFLOW = (ROOT / ".github/workflows/snapshot-upstreams.yml").read_text()
CHECK = (ROOT / "scripts/check-upstream-snapshot-size.sh").read_text()


def test_binary_assets_excluded_before_includes():
    loop = SYNC.index("for ext in ")
    first_include = SYNC.index('echo "+ /${segs}"')
    assert loop < first_include  # rsync uses the first matching rule
    exts = SYNC[loop:SYNC.index("; do", loop)].split()
    assert {"png", "svg", "icc"} <= set(exts)


def test_budget_fits_measured_text_tree():
    files = int(re.search(r"MAX_SNAPSHOT_FILES: '(\d+)'", WORKFLOW).group(1))
    changed = int(re.search(r"MAX_SNAPSHOT_CHANGED_FILES: '(\d+)'", WORKFLOW).group(1))
    assert files >= 450 and changed >= 275
    assert f"MAX_SNAPSHOT_FILES:-{files}" in CHECK
    assert f"MAX_SNAPSHOT_CHANGED_FILES:-{changed}" in CHECK
