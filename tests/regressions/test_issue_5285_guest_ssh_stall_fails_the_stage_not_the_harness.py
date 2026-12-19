"""tunaOS#5285: a guest that stops answering SSH fails a stage, not the harness.

Image-installer run 46703632252: during the install copy step ("Copying the
installer image"), the AT-SPI dumps of grouper:kde, guppy:gnome and guppy:kde
got "Connection timed out during banner exchange", then one ssh ran past its
60 s limit. `dump()` caught only ValueError and TypeError, so
subprocess.TimeoutExpired crashed run_e2e.py and the USB lane never ran.

In the same run, `daemon_state()` kept the last 9000 characters of one capture
whose first section was the fishermand journal. Qt's AT-SPI
"GetApplicationBusAddress" warnings filled the rest, so the KDE cells recorded
internal_error with no reason (yellowfin:kde: 9000 characters, no fishermand
line).

Falsification: behavioural. On the unfixed run_e2e.py there is no GuestAtspi,
the dump lets TimeoutExpired through, run_stages lets it through to run_boot,
and daemon_state returns the tail of the capture without the fishermand lines.
Each test below fails on that tree.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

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
DriverError = load("driver").DriverError
ARGS = SimpleNamespace(ssh_port=2222, ssh_key="/nonexistent/id_ed25519")
QT_SPAM = (
    "Dec 01 18:02:01 host medium-live-installer[4494]: qt.accessibility.atspi: "
    'AtSpiAdaptor::applicationInterface does not implement "GetApplicationBusAddress" '
    '"/org/a11y/atspi/accessible/root"\n'
)
REASON = "fishermand[1234]: install failed: code=internal_error: mkfs.ext4 exited 1"


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def timing_out(*_a, **kw):
    raise subprocess.TimeoutExpired(_a[0], kw.get("timeout"))


def test_a_dump_that_times_out_reads_as_an_empty_screen(monkeypatch):
    monkeypatch.setattr(run_e2e.subprocess, "run", timing_out)
    guest = run_e2e.GuestAtspi(ARGS, stall_timeout=600, clock=Clock())
    assert guest.dump("installer") == []
    assert guest.misses == 1


def test_banner_timeouts_until_the_stall_limit_fail_with_a_clear_error(monkeypatch):
    banner = subprocess.CompletedProcess(
        [], 255, "", "Connection timed out during banner exchange\n"
    )
    monkeypatch.setattr(run_e2e.subprocess, "run", lambda *_a, **_k: banner)
    clock = Clock()
    guest = run_e2e.GuestAtspi(ARGS, stall_timeout=600, clock=clock)
    for t in range(0, 600, 60):
        clock.now = t
        assert guest.dump("installer") == []
    clock.now = 600
    with pytest.raises(DriverError, match="did not answer SSH for 600 s"):
        guest.dump("installer")


def test_an_answer_resets_the_stall(monkeypatch):
    replies = iter(
        [
            subprocess.CompletedProcess([], 255, "", "banner"),
            subprocess.CompletedProcess([], 0, "[]", ""),
        ]
    )
    monkeypatch.setattr(run_e2e.subprocess, "run", lambda *_a, **_k: next(replies))
    guest = run_e2e.GuestAtspi(ARGS, stall_timeout=600, clock=Clock())
    guest.dump("installer")
    guest.dump("installer")
    assert guest.silent_since is None and guest.misses == 0


def test_a_timeout_in_the_stages_fails_the_stage_and_returns(monkeypatch, tmp_path):
    def stages(_args, _boot, _shots, _evidence, _restart, stage_results, _a11y):
        stage_results += [
            {"id": "live-boot", "status": "pass"},
            {"id": "installer-pages", "status": "pass"},
        ]
        raise subprocess.TimeoutExpired(["ssh", "true"], 120)

    monkeypatch.setattr(run_e2e, "_run_stages", stages)
    code = run_e2e.run_stages(ARGS, "cdrom", tmp_path, tmp_path, lambda: None)
    assert code == 1
    record = (tmp_path / "cdrom-stages.json").read_text()
    assert '"id": "install"' in record and "did not end in 120 s" in record


def test_daemon_state_keeps_the_fishermand_reason_under_qt_spam(monkeypatch):
    sections = {name: "" for name, _, _ in run_e2e.DAEMON_SECTIONS}
    sections["journal"] = QT_SPAM * 200
    sections["frontend"] = QT_SPAM * 200
    sections["fishermand"] = REASON + "\nfailed\n"
    out = "".join(f"{run_e2e.SECTION_MARK}{n}\n{t}" for n, t in sections.items())
    # The guest grep drops the spam; the cap must hold without it, too.
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (0, out))
    state = run_e2e.daemon_state(ARGS)
    assert REASON in state
    assert state.rstrip().endswith("failed")


def test_daemon_state_command_filters_the_qt_spam():
    assert run_e2e.QT_ATSPI_NOISE in run_e2e.daemon_state_command()
    # The fishermand section is the last one kept.
    assert run_e2e.DAEMON_SECTIONS[-1][0] == "fishermand"
