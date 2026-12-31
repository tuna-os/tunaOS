"""The opt-in visual qualification run fails closed (#4103).

Fixture receipts only: never runtime evidence for any image.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parent))
from test_installer_visual_receipt import load, run

ROOT = Path(__file__).resolve().parents[1]
REF = "ghcr.io/tuna-os/yellowfin:gnome-testing"
PINNED = "ghcr.io/tuna-os/yellowfin@sha256:" + "b" * 64


def lanes(tmp_path, monkeypatch, fault=None):
    """An evidence directory with the receipt of each lane, from the fixture guest."""
    monkeypatch.setenv("VISUAL_SOURCE_REF", REF)
    monkeypatch.setenv("MEDIUM_SOURCE_IMAGE", PINNED)
    work = tmp_path / "run"
    work.mkdir()
    receipt = run(work, monkeypatch, fault=fault, watch=True)
    for boot in ("cdrom", "usb"):
        (tmp_path / f"{boot}-visual-receipt.json").write_text(json.dumps({**receipt, "boot": boot}))
    return load()


def gate(module, evidence, ref=REF, image=PINNED):
    return module.main([str(evidence), "--boot", "both", "--source-ref", ref, "--source-image", image])


def edit(path, change):
    receipt = json.loads(path.read_text())
    change(receipt)
    path.write_text(json.dumps(receipt))


def test_all_passed_receipts_of_each_lane_pass(tmp_path, monkeypatch):
    module = lanes(tmp_path, monkeypatch)
    assert gate(module, tmp_path) == 0


def test_a_missing_receipt_fails(tmp_path, monkeypatch, capsys):
    module = lanes(tmp_path, monkeypatch)
    (tmp_path / "usb-visual-receipt.json").unlink()
    assert gate(module, tmp_path) == 1
    assert "usb: no readable visual receipt" in capsys.readouterr().out


@pytest.mark.parametrize("change", ["missing", "not-run", "blocked", "failed"])
def test_an_unproven_assertion_fails_even_under_a_passed_outcome(tmp_path, monkeypatch, change):
    module = lanes(tmp_path, monkeypatch)

    def spoil(receipt):
        rows = receipt["assertions"]
        splash = next(r for r in rows if r["id"] == "splash")
        if change == "missing":
            rows.remove(splash)
        else:
            splash["outcome"] = change

    edit(tmp_path / "cdrom-visual-receipt.json", spoil)
    assert gate(module, tmp_path) == 1


@pytest.mark.parametrize("fault", ["mark", "greeter-mark", "stale", "digest"])
def test_a_faulty_guest_fails(tmp_path, monkeypatch, fault):
    module = lanes(tmp_path, monkeypatch, fault=fault)
    assert gate(module, tmp_path) == 1


@pytest.mark.parametrize("ref,image", [
    (REF, PINNED.replace("b" * 64, "c" * 64)),
    ("ghcr.io/tuna-os/yellowfin:gnome", PINNED),
    ("", ""),
])
def test_another_source_fails(tmp_path, monkeypatch, ref, image):
    module = lanes(tmp_path, monkeypatch)
    assert gate(module, tmp_path, ref, image) == 1


def workflow():
    return yaml.safe_load((ROOT / ".github/workflows/image-installer.yml").read_text())


def test_the_input_never_publishes_and_gates_after_the_upload():
    doc = workflow()
    job = doc["jobs"]["e2e"]
    assert "!inputs.visual_qualify &&" in job["env"]["PUBLISH"]
    names = [s["name"] for s in job["steps"]]
    step = job["steps"][names.index("Visual qualification gate")]
    assert names.index("Visual qualification gate") > names.index("Upload evidence")
    assert step["if"] == "always() && env.VISUAL_QUALIFY == 'true'"
    triggers = doc[True]
    assert triggers["workflow_dispatch"]["inputs"]["visual_qualify"]["default"] is False
    assert "visual_qualify" not in triggers["workflow_call"]["inputs"]


@pytest.mark.parametrize("cell,code", [("yellowfin:gnome", 0), ("yellowfin:kde", 1), ("", 1), ("grid", 1)])
def test_another_cell_stops_in_resolve(tmp_path, cell, code):
    step = next(s for s in workflow()["jobs"]["resolve"]["steps"] if s.get("id") == "matrix")
    check = step["run"].split("# Empty filter")[0]
    env = {**os.environ, "VISUAL_QUALIFY": "true", "CELL_FILTER": cell}
    assert subprocess.run(["bash", "-c", check], check=False, env=env, capture_output=True).returncode == code


@pytest.mark.skipif(shutil.which("yq") is None, reason="resolve-cell-image.sh needs yq")
@pytest.mark.parametrize("cell,source,code", [
    ("yellowfin:gnome", PINNED, 0),
    ("yellowfin:gnome", REF, 1),
    ("yellowfin:gnome", PINNED.replace("yellowfin", "albacore"), 1),
    ("yellowfin:kde", PINNED, 1),
])
def test_the_live_layer_takes_only_a_digest_of_the_cell_repository(cell, source, code):
    env = {**os.environ, "MEDIUM_SOURCE_IMAGE": source}
    done = subprocess.run([str(ROOT / "installer-medium/build-live-image.sh"), cell, "--dry-run"],
                          check=False, env=env, capture_output=True, text=True)
    assert done.returncode == code, done.stderr
    if code == 0:
        assert f"(FROM {source})" in done.stdout
