"""tunaOS#5666: moving an existing line between build scripts is not an addition.

The PR moved two unchanged `zypper --gpg-auto-import-keys refresh` lines from
`build_scripts/lib.sh` into `build_scripts/lib/packages.sh`. The unsigned-source
gate read every `+` line as new and failed Lint (run 50295917793). The gate
exists to stop NEW unsigned sources, so a line that the same diff removes with
the same text is a move. A move that adds one more copy still fails.

Falsification: remove the `moved` counter from `unsigned_source_errors`; the
first test then reports both moved lines.
"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).parents[2]
SPEC = importlib.util.spec_from_file_location(
    "check_package_sources", ROOT / "scripts" / "check-package-sources.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

LINE = "\tzypper) zypper_retry --non-interactive --gpg-auto-import-keys refresh ;;"


def move(removed, added):
    old = "".join(f"-{line}\n" for line in removed)
    new = "".join(f"+{line}\n" for line in added)
    return (f"--- a/build_scripts/lib.sh\n+++ b/build_scripts/lib.sh\n"
            f"@@ -170,{len(removed)} +169,0 @@\n{old}"
            f"--- /dev/null\n+++ b/build_scripts/lib/packages.sh\n"
            f"@@ -0,0 +78,{len(added)} @@\n{new}")


def test_a_line_moved_between_files_passes():
    assert MODULE.unsigned_source_errors(move([LINE], ["  " + LINE.strip()])) == []


def test_a_move_that_adds_a_second_copy_still_fails():
    errors = MODULE.unsigned_source_errors(move([LINE], [LINE, LINE]))
    assert len(errors) == 1 and errors[0].startswith("build_scripts/lib/packages.sh:79:")


def test_a_different_unsigned_line_is_not_covered_by_a_removal():
    other = "zypper --non-interactive --gpg-auto-import-keys addrepo https://x/ y"
    assert MODULE.unsigned_source_errors(move([LINE], [other]))
