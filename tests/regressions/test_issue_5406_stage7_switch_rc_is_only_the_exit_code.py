"""tunaOS#5406: stage 7 reads bootc's exit code when bootc prints to stdout.

Image-installer runs 47207546351 (wahoo:gnome) and 47207559003 (wahoo:cosmic):
`bootc switch` succeeded in under 60 s, and stage 7 still waited 2400 s and
failed with "bootc switch did not end". Every sample read

    rc=Queued for next boot: ghcr.io/tuna-os/wahoo@sha256:...
      Version: 41e0d8b
      Digest: sha256:...
    0 boot=c12f1773 ...

The unit ran `if bootc switch T; then echo 0; else echo 1; fi > RC`. The
redirect applies to the whole `if`, so the stdout of bootc went into the
exit-code file too, and `rc=(\\d+) ` never matched.

These tests run the unit's shell command on this host, with a fake `bootc`
that prints what the ostree backend prints.

Falsification: on the unfixed run_e2e.py the exit-code file holds bootc's
stdout before the 0, so both tests fail.
"""

import importlib.util
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

E2E = Path(__file__).resolve().parents[2] / "scripts/installer-e2e"
TARGET = "ghcr.io/tuna-os/wahoo@sha256:" + "a6" * 32
QUEUED = f"Queued for next boot: {TARGET}\n  Version: 41e0d8b\n  Digest: sha256:{'97' * 32}\n"


def load(name):
    if name in sys.modules:
        return sys.modules[name]
    sys.path.insert(0, str(E2E))
    spec = importlib.util.spec_from_file_location(name, E2E / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


run_e2e = load("run_e2e")


def unit_command(monkeypatch, rc_path):
    """The /bin/sh script the switch unit runs, with SWITCH_RC at rc_path."""
    monkeypatch.setattr(run_e2e, "SWITCH_RC", str(rc_path))
    calls = []

    def root(command, timeout=120):
        calls.append(command)
        # End the watch at once: only the start command is wanted here.
        return (0, "") if len(calls) == 1 else (1, "no answer")

    run_e2e.watched_bootc_switch(root, TARGET, budget=1, poll=1, clock=iter(range(10**6)).__next__, sleep=lambda s: None)
    start = calls[0]
    words = shlex.split(start[start.rindex("/bin/sh -c ") :].removesuffix(" 2>&1"))
    assert words[:2] == ["/bin/sh", "-c"]
    return words[2]


def run_unit(script, tmp_path, exit_code):
    """Run the unit's script with a fake bootc; return the exit-code file."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "bootc"
    # Like bootc on the ostree backend: the summary on stdout, logs on stderr.
    fake.write_text(
        "#!/bin/sh\n"
        f"printf '%s' {shlex.quote(QUEUED)}\n"
        "echo ' INFO Starting cleanup of old images and deployments' >&2\n"
        f"exit {exit_code}\n"
    )
    fake.chmod(0o755)
    # The unit starts bootc through systemd-run (tunaOS#6532): drop its
    # options and run the command, with its stdout and exit code.
    run = bindir / "systemd-run"
    run.write_text('#!/bin/sh\nwhile [ "${1#--}" != "$1" ]; do shift; done\nexec "$@"\n')
    run.chmod(0o755)
    env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}")
    subprocess.run(["/bin/sh", "-c", script], env=env, check=True, capture_output=True)
    return (tmp_path / "rc").read_text()


@pytest.mark.parametrize("exit_code", [0, 1])
def test_the_exit_code_file_holds_only_the_exit_code(monkeypatch, tmp_path, exit_code):
    script = unit_command(monkeypatch, tmp_path / "rc")
    assert run_unit(script, tmp_path, exit_code) == f"{exit_code}\n"


def test_a_switch_that_succeeds_ends_the_watch_at_the_first_poll(monkeypatch, tmp_path):
    script = unit_command(monkeypatch, tmp_path / "rc")
    content = run_unit(script, tmp_path, 0)

    class Guest:
        now = 0.0
        polls = 0

        def clock(self):
            return self.now

        def sleep(self, seconds):
            self.now += seconds

        def __call__(self, command, timeout=120):
            if command == run_e2e.SWITCH_SAMPLE:
                self.polls += 1
                # What the guest's printf makes of "$(cat SWITCH_RC)".
                return 0, f"rc={content.rstrip(chr(10))} boot=c12f1773 rx_MiB=0 repo_MiB= load=0.5 avail_MiB=6631 last=done\n"
            return 0, ""

    guest = Guest()
    result = run_e2e.watched_bootc_switch(guest, TARGET, budget=2400, poll=60, clock=guest.clock, sleep=guest.sleep)
    assert result["rc"] == 0
    assert guest.polls == 1
    assert re.match(r"t=60s rc=0 ", result["samples"][0])
