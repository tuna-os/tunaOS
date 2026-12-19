"""tunaOS#5661: a first-boot dump that never works names its reason, and ends early.

snapper:gnome run 48599498654: the installed system showed Ubuntu's "Welcome
to Ubuntu" wizard, and stage 5 recorded `steps: []` after the whole 600 s
timeout: every dump failed inside a `continue` that logged nothing. The
stage stays `unverified` (the wizard was not driven); the record now says why.

Falsification: behavioural. With the old loop `log` stays empty and the
loop runs to the timeout.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"


def load():
    sys.path.insert(0, str(E2E))
    spec = importlib.util.spec_from_file_location("run_e2e_5661", E2E / "run_e2e.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_failure_reason_is_the_exit_code_and_the_last_stderr_line():
    run_e2e = load()
    proc = SimpleNamespace(returncode=1, stderr="Traceback\nModuleNotFoundError: No module named 'gi'\n")
    assert run_e2e.dump_failure(proc, ValueError()) == "rc=1 ModuleNotFoundError: No module named 'gi'"
    assert run_e2e.dump_failure(SimpleNamespace(returncode=9, stderr=""), ValueError()) == "rc=9 ValueError"


def test_a_timeout_is_named_as_no_answer():
    run_e2e = load()
    reason = run_e2e.dump_failure(None, subprocess.TimeoutExpired("ssh", 60))
    assert "no answer" in reason


def test_the_dump_that_never_works_is_logged_and_stops_early(monkeypatch):
    run_e2e = load()
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=9, stdout="", stderr="")

    monkeypatch.setattr(run_e2e.subprocess, "run", fake_run)
    monkeypatch.setattr(run_e2e.time, "sleep", lambda s: None)
    args = SimpleNamespace(ssh_port=1, ssh_key="k")
    done, log, login = run_e2e.drive_initial_setup(args, lambda *a: None, lambda *k: None)
    assert (done, login) == (False, False)
    assert log == ["atspi dump failed: rc=9 ValueError"] or log[0].startswith("atspi dump failed: rc=9")
    assert len(calls) == run_e2e.DUMP_ERROR_LIMIT
