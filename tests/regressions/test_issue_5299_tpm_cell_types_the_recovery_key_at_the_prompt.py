"""tunaOS#5299: a TPM cell whose installed boot asks for the passphrase must not stop blind.

marlin:kde run 46703632252: stage 4 read the recovery key from the AT-SPI tree
(`recovery-key-present: true`). The installed boot then showed "Please enter
passphrase for disk root" for 15 minutes. On a TPM cell `unlock()` typed
nothing, so stage 5 recorded only "the VM did not boot the installed system".
`finish()` then wrote "the key was not read" on stage 4.

The test holds three facts:
- at the prompt, after the grace time, the harness types the key that it read;
- the stage 4 record then says the TPM did not unlock the disk (a fail);
- a key that was read is never reported as "not read".

Falsification: behavioural. On the unfixed tree `TpmFallback` does not exist
(the first two tests fail on import), and `unlock_verdict` writes "the key was
not read" for a record with `recovery-key-present: true`.
"""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"
KEY = "khejtnkf-ijdunnti-jvhcbhlu-kurhnlcv-hjjnunec-jdcvncbi-eeijeigb-etjerjul"


def load(name):
    """Load a scripts/installer-e2e module; run_e2e imports its siblings by name."""
    if str(E2E) not in sys.path:
        sys.path.insert(0, str(E2E))
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, E2E / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


run_e2e = load("run_e2e")


class FakeQmp:
    def __init__(self):
        self.lines = []

    def screendump(self, path):
        pass

    def type_line(self, text):
        self.lines.append(text)

    def send_keys(self, *keys):
        raise AssertionError("a TPM cell never types the e2e password")


def prompt(monkeypatch, screen):
    monkeypatch.setattr(run_e2e, "to_png", lambda ppm, png: png)
    monkeypatch.setattr(run_e2e.ocr_fallback, "ocr_text", lambda _p: screen)


def test_the_recovery_key_is_typed_at_the_prompt_after_the_grace_time(tmp_path, monkeypatch):
    prompt(monkeypatch, "please enter passphrase for disk root (luks-5d062b91):")
    qmp, ppm = FakeQmp(), tmp_path / "probe.ppm"
    fallback = run_e2e.TpmFallback([KEY], start=0.0)
    # The TPM gets its time first: nothing is typed early.
    assert not fallback.step(qmp, ppm, now=run_e2e.TPM_GRACE - 1)
    assert qmp.lines == []
    assert fallback.step(qmp, ppm, now=run_e2e.TPM_GRACE + 1)
    assert qmp.lines == [KEY]
    # One key: it is not typed again.
    assert not fallback.step(qmp, ppm, now=run_e2e.TPM_GRACE + 600)
    assert qmp.lines == [KEY]


def test_a_prompt_on_a_tpm_cell_fails_stage_4(tmp_path, monkeypatch):
    prompt(monkeypatch, "please enter passphrase for disk root (luks-5d062b91):")
    fallback = run_e2e.TpmFallback([KEY], start=0.0)
    fallback.step(FakeQmp(), tmp_path / "probe.ppm", now=run_e2e.TPM_GRACE + 1)
    record = {"id": "unlock", "status": "pass", "recovery-key-present": True}
    fallback.verdict(record, installed=True)
    assert record["status"] == "fail"
    assert record["tpm-unlock"] == "fail"

    prompt(monkeypatch, "marlin login screen")
    quiet = run_e2e.TpmFallback([KEY], start=0.0)
    quiet.step(FakeQmp(), tmp_path / "probe.ppm", now=run_e2e.TPM_GRACE + 1)
    record = {"id": "unlock", "status": "pass", "recovery-key-present": True}
    quiet.verdict(record, installed=True)
    assert record["status"] == "pass"
    assert record["tpm-unlock"] == "pass"


def test_a_key_that_was_read_is_not_reported_as_not_read(tmp_path):
    stages = [
        {"id": "live-boot", "status": "pass"},
        {"id": "unlock", "status": "pass", "recovery-key-present": True},
    ]
    run_e2e.finish(tmp_path, "usb", stages, 1)
    assert stages[1]["status"] == "unverified"
    assert "not read" not in stages[1]["note"]
