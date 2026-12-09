"""tunaOS#5350: installed wolffish:gnome skipped Initial Setup and showed an empty login screen.

image-installer run 48200005422 (wolffish:gnome) installed and unlocked on
both lanes, then the first boot showed a GDM greeter instead of GNOME Initial
Setup. No account was created, so the session, desktop and rollback stages
found only the greeter. GDM skips Initial Setup when AccountsService lists any
user. Wolfi's base image ships "nonroot" (uid 65532, shell /bin/sh), and
ListCachedUsers returned exactly that account. After userdel it returned none.

Containerfile.wolfi now deletes the account and its group in the base stage
and fails the build if either remains.

Falsification: delete the userdel RUN and test_the_base_stage_removes_nonroot fails.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _base_stage() -> str:
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    return text[text.index("AS base\n"):text.index("AS system\n")]


def _runs() -> list[str]:
    stage = re.sub(r"\\\n", " ", _base_stage())
    return [line for line in stage.splitlines() if line.startswith("RUN ")]


def test_the_base_stage_removes_nonroot():
    runs = [run for run in _runs() if re.search(r"\buserdel\s+nonroot\b", run)]
    assert runs, "the base stage no longer deletes Wolfi's nonroot account"
    assert re.search(r"\bgroupdel\s+nonroot\b", runs[0])


def test_the_build_fails_if_the_account_survives():
    run = next(run for run in _runs() if "userdel nonroot" in run)
    # A check by uid catches a renamed account too.
    assert re.search(r"getent passwd nonroot 65532", run)
    assert re.search(r"getent group nonroot 65532", run)
