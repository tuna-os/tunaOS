"""The verdict line of a failed stage keeps the end of a long error (#5394).

Run 52575176467: `bootc switch failed:` plus the bootc output was cut at 200
characters, before the `error:` line that names the failure.

Falsification: behavioural. With the head-only cut restored in
`short_error`, test_long_error_keeps_head_and_end is red because the returned
line does not end with the `error:` cause.
"""

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/installer-e2e/failed_lane_log.py"
SPEC = importlib.util.spec_from_file_location("failed_lane_log", SCRIPT)
log = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(log)

CAUSE = "error: Switching: Setting xattrs: fsetxattr(security.selinux): Invalid argument"
KEY = "-".join(["cbdefghi"] * 8)


def test_long_error_keeps_head_and_end():
    error = "bootc switch failed:  INFO Pulling\n" + "x" * 2000 + f"\n{CAUSE}\n"
    short = log.short_error({"error": error})
    assert short.startswith("bootc switch failed:")
    assert short.endswith(CAUSE)
    assert "\n" not in short and len(short) <= log.ERROR_HEAD + log.ERROR_TAIL + 5


def test_short_error_text_is_unchanged():
    assert log.short_error({"error": "ssh never answered"}) == "ssh never answered"
    assert log.short_error({"note": "no --candidate digest given"}) == "no --candidate digest given"


def test_recovery_key_on_either_cut_is_masked():
    # Slide the key across both cut points: no part of it may remain.
    for before in range(0, 700, 7):
        error = "a " * (before // 2) + KEY + " b" * ((700 - before) // 2)
        assert "cbdefghi" not in log.short_error({"error": error}), before
