"""tunaOS#5351: wolffish's GDM showed no user list, so the tuna login check failed.

build-wolffish run 47491747552 (wolffish:tuna Gate, job 145593054009) booted
to a painted Wolffish greeter, but GDM offered only a "Username" entry, never
the /bin/bash test user, and the login check ended with "GDM did not start an
active Wayland session for tuna-ci-login". Wolfi's /etc/shells listed only
/bin/sh and /bin/ash. accounts-daemon reads that list with getusershell() and
classifies an account whose shell is missing from it as a system account, so
GDM had no user to list. The greeter restart in the same journal was the
check's own `systemctl restart gdm.service`, not a crash.

Containerfile.wolfi now registers bash with add-shell in the base stage and
fails the build if it is not listed.

Falsification: delete the add-shell RUN and test_the_base_stage_lists_bash fails.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _base_stage() -> str:
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    return text[text.index("AS base\n"):text.index("AS system\n")]


def test_the_base_stage_lists_bash():
    stage = re.sub(r"\\\n", " ", _base_stage())
    runs = [line for line in stage.splitlines() if line.startswith("RUN ")]
    adds = [run for run in runs if re.search(r"\badd-shell\b[^;]*\s/bin/bash\b", run)]
    assert adds, "the base stage no longer adds bash to /etc/shells"
    assert re.search(r"\badd-shell\b[^;]*\s/usr/bin/bash\b", adds[0])
    # The same RUN proves it worked, so a silent add-shell failure stops the build.
    assert "grep -qx /bin/bash /etc/shells" in adds[0]
    assert "grep -qx /usr/bin/bash /etc/shells" in adds[0]
