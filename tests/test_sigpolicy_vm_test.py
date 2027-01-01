"""The VM test of the device signature policy (#4695, SECURITY.md precondition 2).

The test itself needs KVM and runs in sigpolicy-vm.yml. These checks cover what
can be checked without a VM: a rejection counts only when it is a signature
error that changes no deployment, a missing case fails the run, and the
workflow cannot publish anything.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/sigpolicy-vm-test.py"
WORKFLOW = ROOT / ".github/workflows/sigpolicy-vm.yml"


def load():
    spec = importlib.util.spec_from_file_location("sigpolicy_vm_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


UNSIGNED = "error: Source image rejected: A signature was required, but no signature exists"
WRONG_KEY = "error: Source image rejected: cryptographic signature verification failed: x"
SLOTS = {"booted": "sha256:a", "staged": None, "rollback": None}


@pytest.mark.parametrize("kind,output", [("unsigned", UNSIGNED), ("wrongkey", WRONG_KEY)])
def test_a_signature_rejection_passes(kind, output):
    load().check_rejection(kind, 1, output, SLOTS, dict(SLOTS))


@pytest.mark.parametrize(
    "kind,code,output,after",
    [
        ("unsigned", 0, UNSIGNED, SLOTS),
        ("unsigned", 1, "error: manifest unknown", SLOTS),
        ("unsigned", 1, "error: dial tcp 10.0.2.2:80: connect: connection refused", SLOTS),
        ("wrongkey", 1, UNSIGNED, SLOTS),
        ("unsigned", 1, UNSIGNED, {**SLOTS, "staged": "sha256:b"}),
    ],
    ids=["accepted", "not-found", "network", "signature-not-read", "deployment-changed"],
)
def test_anything_else_is_not_a_rejection(kind, code, output, after):
    module = load()
    with pytest.raises(module.CaseFailure):
        module.check_rejection(kind, code, output, SLOTS, after)


def test_a_missing_case_fails_the_run():
    module = load()
    assert len(module.CASES) == 6
    module.require_all_cases({case: "passed" for case in module.CASES})
    for case in module.CASES:
        results = {c: "passed" for c in module.CASES if c != case}
        with pytest.raises(module.CaseFailure, match=case):
            module.require_all_cases(results)


class FakeRegistry:
    repository = "tuna-os/yellowfin"

    def __init__(self):
        self.tags = {}

    def tag(self, tag, media_type, body):
        self.tags[tag] = body.decode()


class FakeGuest:
    """A VM whose bootc accepts t0 and t1, reporting digests the way bootc does."""

    def __init__(self, registry, images, *, setup_code=0):
        self.registry, self.images, self.setup_code = registry, images, setup_code
        self.slots = {"booted": "sha256:" + "0" * 64, "staged": None, "rollback": None}
        self.boots = 0

    def wait(self, previous_boot="", timeout=0):
        return f"boot-{self.boots}"

    def run(self, command, *, stdin="", check=True, timeout=0):
        code, out = 0, ""
        if command == "bash -s":
            code, out = self.setup_code, "+ the setup trace\n"
        elif command == "bootc status --format=json":
            status = {
                slot: digest and {"image": {"imageDigest": digest}}
                for slot, digest in self.slots.items()
            }
            out = json.dumps({"status": status})
        elif command == "systemctl reboot":
            self.boots += 1
            self.slots = {"booted": self.slots["staged"], "staged": None, "rollback": None}
        elif command.startswith("bootc "):
            tag = "track" if command == "bootc upgrade" else command.rsplit(":", 1)[1]
            name = self.registry.tags.get(tag, tag)
            if name in ("t0", "t1"):
                self.slots["staged"] = self.images[name][2]
            else:
                code, out = 1, {"unsigned": UNSIGNED, "wrongkey": WRONG_KEY}[name]
        done = subprocess.CompletedProcess(command, code, out, "")
        if check and code:
            raise subprocess.CalledProcessError(code, command)
        return done


def fake_vm(tmp_path, **kwargs):
    images = {
        name: ("type", name.encode(), "sha256:" + str(number) * 64)
        for number, name in enumerate(("t0", "t1", "unsigned", "wrongkey"), 1)
    }
    (tmp_path / "release.pub").write_text("key")
    registry = FakeRegistry()
    return FakeGuest(registry, images, **kwargs), registry, images


def test_all_six_cases_pass_against_a_well_behaved_vm(tmp_path):
    module = load()
    guest, registry, images = fake_vm(tmp_path)
    results, state = {}, {}
    module.run_cases(guest, registry, images, tmp_path, tmp_path, results, state)
    module.require_all_cases(results)


def test_a_failed_setup_keeps_its_log(tmp_path):
    module = load()
    guest, registry, images = fake_vm(tmp_path, setup_code=1)
    with pytest.raises(module.CaseFailure, match="setup"):
        module.run_cases(guest, registry, images, tmp_path, tmp_path, {}, {})
    assert "the setup trace" in (tmp_path / "setup.log").read_text()


def test_a_failure_is_reported_with_its_case_and_reason(tmp_path, monkeypatch, capsys):
    module = load()
    guest, registry, images = fake_vm(tmp_path)
    output = tmp_path / "evidence"

    def run(args, results, state):
        guest.images = {**images, "t1": images["t0"]}  # upgrade stages the wrong image
        module.run_cases(guest, registry, images, tmp_path, output, results, state)

    monkeypatch.setattr(module, "run", run)
    monkeypatch.setattr(sys, "argv", ["x", "--fixtures-only", "--output-dir", str(output)])
    with pytest.raises(module.CaseFailure):
        module.main()
    report = json.loads((output / "results.json").read_text())
    assert report["switch-accepts-signed"] == "passed"
    assert report["upgrade-accepts-signed"] == "failed"
    reason = (output / "failure.txt").read_text()
    assert reason.startswith("upgrade-accepts-signed: ")
    assert "not staged" in reason
    error = [line for line in capsys.readouterr().out.splitlines() if "::error::" in line]
    assert len(error) == 1
    assert "upgrade-accepts-signed" in error[0] and "not staged" in error[0]
    assert "%0A" in error[0]


def test_a_case_that_never_ran_is_not_reported_as_failed(tmp_path, monkeypatch):
    module = load()

    def run(args, results, state):
        state["phase"] = "fixtures"
        raise RuntimeError("cosign broke")

    monkeypatch.setattr(module, "run", run)
    monkeypatch.setattr(sys, "argv", ["x", "--fixtures-only", "--output-dir", str(tmp_path)])
    with pytest.raises(RuntimeError):
        module.main()
    report = json.loads((tmp_path / "results.json").read_text())
    assert set(report.values()) == {"not run"}
    assert (tmp_path / "failure.txt").read_text().startswith("fixtures: cosign broke")


def test_the_guest_state_is_saved_even_if_one_command_hangs(tmp_path):
    module = load()

    class Guest:
        def run(self, command, **kwargs):
            if command.startswith("bootc"):
                raise subprocess.TimeoutExpired(command, 60)
            return subprocess.CompletedProcess(command, 0, "the journal", "")

    module.save_diagnostics(Guest(), tmp_path)
    assert "the journal" in (tmp_path / "guest-journal.log").read_text()
    assert "timed out" in (tmp_path / "guest-bootc-status.json").read_text()


def test_a_dead_qemu_ends_the_wait(tmp_path):
    module = load()

    class Dead:
        def poll(self):
            return 1

    guest = module.Guest(tmp_path / "key", 1, Dead())
    with pytest.raises(module.CaseFailure, match="QEMU exited"):
        guest.wait(timeout=60)


def test_a_change_to_the_code_under_test_runs_the_vm_test():
    paths = yaml.safe_load(WORKFLOW.read_text())[True]["pull_request"]["paths"]
    for path in (
        ".github/workflows/sigpolicy-vm.yml",
        "scripts/sigpolicy-vm-test.py",
        "build_scripts/bootc/sigpolicy.sh",
        "build_scripts/lib/published-repositories.tsv",
        "icefish/ci/sign-key.sh",
        ".github/scripts/cosign-retry.sh",
        ".github/scripts/install-cosign.sh",
        "scripts/installed-lifecycle-pilot.py",
        "scripts/build-qcow2.sh",
        "scripts/lib/backend.sh",
        "system_files/usr/lib/bootc/install/00-tunaos.toml",
    ):
        assert (ROOT / path).is_file(), path
        assert path in paths, path


def test_the_workflow_publishes_nothing():
    text = WORKFLOW.read_text()
    workflow = yaml.safe_load(text)
    triggers = workflow[True]
    assert set(triggers) == {"workflow_dispatch", "pull_request"}
    assert workflow["permissions"] == {"contents": "read", "packages": "read"}
    assert all("permissions" not in job for job in workflow["jobs"].values())
    assert "secrets." not in text
    assert "podman push" not in text


def test_no_workflow_turns_enforcement_on():
    for path in (ROOT / ".github/workflows").glob("*.y*ml"):
        assert "TUNAOS_ENFORCE_SIGPOLICY" not in path.read_text(), path.name
