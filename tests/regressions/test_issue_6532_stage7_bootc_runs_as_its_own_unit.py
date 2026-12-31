"""tunaOS#6532: stage 7 starts bootc in the SELinux domain a user's bootc has.

Image-installer run 52766345781 (wahoo, skipjack, albacore, yellowfin):
`bootc switch` failed with `fsetxattr(security.selinux): Invalid argument`.
The harness ran it as `/bin/sh -c 'bootc switch ...'` in a transient unit, so
bootc stayed in unconfined_service_t. The policy moves a process into
install_t (which has mac_admin) only when unconfined_t or init_t executes
/usr/bin/bootc itself. systemd has to start bootc for that.

Falsification: on the unfixed run_e2e.py the script of the unit is
`if bootc switch ...`, with no systemd-run before bootc, so the test fails.
"""

import importlib.util
import shlex
import sys
from pathlib import Path

E2E = Path(__file__).resolve().parents[2] / "scripts/installer-e2e"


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


def test_the_shell_of_the_unit_does_not_execute_bootc():
    calls = []

    def root(command, timeout=120):
        calls.append(command)
        return (0, "") if len(calls) == 1 else (1, "no answer")

    run_e2e.watched_bootc_switch(
        root, "ghcr.io/tuna-os/wahoo:gnome", budget=1, poll=1,
        clock=iter(range(10**6)).__next__, sleep=lambda s: None,
    )
    start = calls[0]
    script = shlex.split(start[start.rindex("/bin/sh -c ") :])[2]
    words = shlex.split(script)
    bootc = words.index("bootc")
    assert "systemd-run" in words[:bootc], "the shell executes bootc itself"
    # --wait gives the exit code of bootc, --pipe keeps its output in the log.
    assert {"--wait", "--pipe"} <= set(words[:bootc])
