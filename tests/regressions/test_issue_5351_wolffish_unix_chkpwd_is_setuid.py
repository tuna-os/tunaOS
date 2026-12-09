"""tunaOS#5351: the Tuna lock screen did not unlock on wolffish with the right password.

build-wolffish run 47507070800 (wolffish:tuna Gate, job 145647659701) logged
in and locked (TUNAOS_GDM_LOCK_OK), then failed with "the Tuna desktop did not
unlock with the test user's password". The journal said
"pam_unix(tuna-lock:auth): authentication failure; ... uid=1000 euid=1000".
The locker authenticates as the user, so pam_unix runs the unix_chkpwd helper,
which must be setuid root to read /etc/shadow (mode 000). Wolfi's linux-pam
installs it 0755: the helper exited 9 (PAM_AUTHINFO_UNAVAIL) for the right
password, 0 once setuid, and 7 for a wrong one.

Falsification: delete the chmod or its check and the tests fail.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _base_runs() -> list[str]:
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    stage = re.sub(r"\\\n", " ", text[text.index("AS base\n"):text.index("AS system\n")])
    return [line for line in stage.splitlines() if line.startswith("RUN ")]


def test_the_base_stage_makes_unix_chkpwd_setuid_root():
    runs = [run for run in _base_runs() if "unix_chkpwd" in run]
    assert runs, "the base stage no longer touches unix_chkpwd"
    assert re.search(r"\bchmod 4755 /usr/(s)?bin/unix_chkpwd\b", runs[0])


def test_the_build_fails_when_the_bit_is_missing():
    runs = [run for run in _base_runs() if "unix_chkpwd" in run]
    assert runs and re.search(r"\btest -u /usr/(s)?bin/unix_chkpwd\b", runs[0])
