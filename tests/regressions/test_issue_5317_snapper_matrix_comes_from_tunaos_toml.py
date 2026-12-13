"""tunaOS#5317: the Snapper build matrix comes from the snapper record of tunaos.toml.

build-snapper.yml carried its desktops three times (`desktop: [gnome, kde]` in
the gate job, a gnome/kde fromJSON chain in the publish job, and
`options: [all, gnome, kde]` on dispatch), and pushed to a hardcoded
`ghcr.io/<owner>/snapper`, while the `snapper` record of `[[sibling_images]]`
declared `desktops = ["GNOME", "KDE"]` and the image. A desktop added to the
record built nothing until someone edited the workflow too. Now a resolve job
reads the record with scripts/sibling-flavors.py (the reader Icefish uses),
both matrices and the push target come from its outputs, and snapper/ci.sh
refuses a DESKTOP that the record does not declare.

Falsification: behavioural for the resolver, the resolve step and ci.sh (each
runs with a record that gains or lacks a desktop); structural for the
workflow, which fails if any matrix or the dispatch input names a desktop
literal again (put `desktop: [gnome, kde]` back in the gate job).
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/build-snapper.yml"
RESOLVER = ROOT / "scripts/sibling-flavors.py"
CI = ROOT / "snapper/ci.sh"
SPEC = importlib.util.spec_from_file_location("snapper_matrix_config", ROOT / "scripts/lib/tunaos_config.py")
config = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(config)


def record() -> dict:
    return next(s for s in config.load()["sibling_images"] if s["id"] == "snapper")


def desktops() -> list[str]:
    return [d.lower() for d in record()["desktops"]]


def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())


def resolve(*args: str, root: Path = ROOT) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(RESOLVER), "--root", str(root), "--id", "snapper", *args],
                          capture_output=True, text=True)


def with_desktop(tmp_path: Path, desktop: str) -> Path:
    source = (ROOT / "tunaos.toml").read_text()
    head, sep, tail = source.partition('id = "snapper"')
    assert sep, "tunaos.toml has a snapper record"
    tail = re.sub(r'^desktops = \[', f'desktops = ["{desktop}", ', tail, count=1, flags=re.M)
    (tmp_path / "tunaos.toml").write_text(head + sep + tail)
    return tmp_path


# ── the reader ─────────────────────────────────────────────────────────────


def test_the_resolver_prints_the_lowercased_desktops_of_the_record():
    proc = resolve()
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == desktops()


def test_the_resolver_follows_a_desktop_added_to_the_record(tmp_path):
    proc = resolve(root=with_desktop(tmp_path, "Exampledesk"))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == ["exampledesk"] + desktops()


def test_the_push_target_is_the_image_of_the_record():
    proc = resolve("--field", "image")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == record()["image"]


def test_icefish_reads_the_same_records_through_the_same_reader():
    proc = subprocess.run([sys.executable, str(ROOT / "scripts/icefish-flavors.py")], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    icefish = next(s for s in config.load()["sibling_images"] if s["id"] == "icefish")
    assert json.loads(proc.stdout) == ["base"] + [d.lower() for d in icefish["desktops"]]
    assert "sibling-flavors.py" in (ROOT / "scripts/icefish-flavors.py").read_text()


# ── the workflow ───────────────────────────────────────────────────────────


def test_both_matrices_come_from_the_resolve_job():
    jobs = workflow()["jobs"]
    for job in ("gate", "publish"):
        assert jobs[job]["needs"] == "resolve", job
        assert jobs[job]["strategy"]["matrix"]["desktop"] == "${{ fromJSON(needs.resolve.outputs.desktops) }}", job
    run = "\n".join(str(step.get("run", "")) for step in jobs["resolve"]["steps"])
    assert "scripts/sibling-flavors.py --id snapper" in run


def test_the_workflow_names_no_desktop_of_its_own():
    doc = workflow()
    on = doc.get("on", doc.get(True))
    assert "options" not in on["workflow_dispatch"]["inputs"]["desktop"]
    # No desktop literal outside comments: not in a matrix, an input or a step.
    # Strip the self-hosted runner label (`runs-on: tuna-iso-gpu`), whose
    # `tuna-` prefix otherwise triggers `\btuna\b`.
    code = "\n".join(line.split("#", 1)[0] for line in WORKFLOW.read_text().splitlines())
    code = re.sub(r"runs-on:\s*tuna-iso-gpu\b", "", code)
    for desktop in desktops():
        assert not re.search(rf"\b{re.escape(desktop)}\b", code, re.I), f"build-snapper.yml names {desktop}"
    assert not re.search(r"ghcr\.io/[^\s\"']*/snapper", code), "the push target is the record's image"


def resolve_step(wanted: str, tmp_path: Path) -> subprocess.CompletedProcess:
    step = next(s for s in workflow()["jobs"]["resolve"]["steps"] if s.get("id") == "desktops")
    out = tmp_path / "github_output"
    out.write_text("")
    env = {**os.environ, "WANTED": wanted, "GITHUB_OUTPUT": str(out)}
    proc = subprocess.run(["bash", "-c", step["run"]], cwd=ROOT, env=env, capture_output=True, text=True)
    proc.outputs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    return proc


def test_the_resolve_step_builds_every_desktop_or_the_one_asked_for(tmp_path):
    proc = resolve_step("all", tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.outputs["desktops"]) == desktops()
    assert proc.outputs["image"] == record()["image"].lower()
    one = desktops()[-1]
    proc = resolve_step(one, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.outputs["desktops"]) == [one]


def test_the_resolve_step_refuses_a_desktop_the_record_lacks(tmp_path):
    proc = resolve_step("not-a-desktop", tmp_path)
    assert proc.returncode != 0
    assert "desktops" not in proc.outputs


# ── snapper/ci.sh ──────────────────────────────────────────────────────────


def ci(desktop: str, tmp_path: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "DESKTOP": desktop, "WORK": str(tmp_path / "work"), "EVIDENCE": str(tmp_path / "ev")}
    # `true` as the stage: only the prologue runs.
    return subprocess.run(["bash", str(CI), "true"], env=env, capture_output=True, text=True)


def test_ci_accepts_each_desktop_of_the_record_and_refuses_others(tmp_path):
    for desktop in desktops():
        proc = ci(desktop, tmp_path)
        assert proc.returncode == 0, proc.stderr
    proc = ci("not-a-desktop", tmp_path)
    assert proc.returncode != 0
    assert "tunaos.toml" in proc.stderr


def test_each_desktop_of_the_record_has_its_snap_inputs():
    text = CI.read_text()
    body = text[text.index("desktop_specs() {"):]
    body = body[:body.index("\n}\n")]
    cases = set(re.findall(r"^\t(\w[\w-]*)\)$", body, re.M))
    missing = [d for d in desktops() if d not in cases]
    assert not missing, f"snapper/ci.sh desktop_specs has no snap inputs for {missing}"
