"""The VM test of the device signature policy (#4695, SECURITY.md precondition 2).

The test itself needs KVM and runs in sigpolicy-vm.yml. These checks cover what
can be checked without a VM: a rejection counts only when it is a signature
error that changes no deployment, a missing case fails the run, and the
workflow cannot publish anything.
"""

from __future__ import annotations

import importlib.util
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


def test_the_workflow_publishes_nothing():
    text = WORKFLOW.read_text()
    workflow = yaml.safe_load(text)
    triggers = workflow[True]
    assert set(triggers) == {"workflow_dispatch", "pull_request"}
    assert "build_scripts/bootc/sigpolicy.sh" in triggers["pull_request"]["paths"]
    assert workflow["permissions"] == {"contents": "read", "packages": "read"}
    assert all("permissions" not in job for job in workflow["jobs"].values())
    assert "secrets." not in text
    assert "podman push" not in text


def test_no_workflow_turns_enforcement_on():
    for path in (ROOT / ".github/workflows").glob("*.y*ml"):
        assert "TUNAOS_ENFORCE_SIGPOLICY" not in path.read_text(), path.name
