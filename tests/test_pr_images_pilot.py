"""The cluster pilot (.tekton/) builds what the GitHub pull-request workflows build.

`tunaos-pr-images` and `tunaos-icefish` run beside tuna-pr-images.yml and
build-icefish.yml as a measured pilot (docs/PIPELINE.md). A comparison is
only worth something while both sides do the same work, so their cell lists
and file filters must not drift apart.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]


def _load(path: str) -> dict:
    return yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))


def _on(doc: dict) -> dict:
    # PyYAML resolves the bare key `on:` to the boolean True.
    return doc.get("on", doc.get(True))


def _step(pipeline: dict, task: str, step: str | None = None) -> dict:
    spec = next(t for t in pipeline["spec"]["pipelineSpec"]["tasks"] if t["name"] == task)
    steps = spec["taskSpec"]["steps"]
    return steps[0] if step is None else next(s for s in steps if s["name"] == step)


PR_IMAGES = _load(".tekton/pr-images.yaml")
ICEFISH = _load(".tekton/icefish.yaml")
DETECT_ENV = {e["name"]: e["value"] for e in _step(PR_IMAGES, "detect")["env"]}


def test_the_pilot_is_not_required_and_runs_on_pull_requests_only():
    for pipeline in (PR_IMAGES, ICEFISH):
        annotations = pipeline["metadata"]["annotations"]
        assert annotations["pipelinesascode.tekton.dev/on-cel-expression"].startswith(
            'event == "pull_request" && target_branch == "main"')
        assert annotations["pipelinesascode.tekton.dev/cancel-in-progress"] == "true"
    # The workflows it is measured against still run on pull requests.
    assert "pull_request" in _on(_load(".github/workflows/tuna-pr-images.yml"))
    assert "pull_request" in _on(_load(".github/workflows/build-icefish.yml"))


def test_the_boot_cells_are_the_workflow_s():
    expression = _load(".github/workflows/tuna-pr-images.yml")["jobs"]["tuna_pr_images"]["with"]["pr-boot-verify"]
    booted = json.loads(re.search(r"fromJSON\('(\[[^']*\])'\)", expression)[1])
    assert DETECT_ENV["BOOT_CELLS"].split() == booted


def test_the_canary_cells_are_the_workflow_s():
    include = _load(".github/workflows/tuna-pr-images.yml")["jobs"]["canary_cells"]["strategy"]["matrix"]["include"]
    assert DETECT_ENV["CANARY_CELLS"].split() == [f"{c['variant']}:{c['flavor']}" for c in include]


def test_the_pilot_asks_the_workflow_s_selectors():
    script = _step(PR_IMAGES, "detect")["script"]
    assert "bash .github/scripts/tuna-pr-build-inputs.sh --variants" in script
    assert "bash .github/scripts/canary-cell-inputs.sh" in script
    assert "!body.pull_request.draft" in PR_IMAGES["metadata"]["annotations"][
        "pipelinesascode.tekton.dev/on-cel-expression"]


def test_a_cell_never_publishes():
    script = _step(PR_IMAGES, "lane")["script"]
    for publish in ("podman push", "buildah push", "skopeo copy", "--cache-to", "podman login", "buildah login"):
        assert publish not in script, publish
    assert 'SKIP_RECHUNK=1' in script


def _icefish_matches(path: str) -> bool:
    cel = ICEFISH["metadata"]["annotations"]["pipelinesascode.tekton.dev/on-cel-expression"]
    return any(re.search(r, path) for r in re.findall(r"x\.matches\('([^']*)'\)", cel))


def test_icefish_starts_on_every_path_the_workflow_starts_on():
    paths = _on(_load(".github/workflows/build-icefish.yml"))["pull_request"]["paths"]
    for pattern in paths:
        assert _icefish_matches(pattern.replace("**", "some/file.nix")), pattern
    for inert in ("README.md", "docs/ICEFISH.md", "Containerfile.el10", "icefish.md"):
        assert not _icefish_matches(inert), inert


def test_icefish_runs_what_the_workflow_runs():
    script = _step(ICEFISH, "icefish", "icefish")["script"]
    for needed in ("nix fmt -- --ci",
                   "nix build -L --no-link .#checks.x86_64-linux.brand-follows-config",
                   "for p in fishermand gnome-setup medium-payload-gnome tuna-desktop; do",
                   'nix build -L ".#$f-image"',
                   "for t in published-boot install-boot; do"):
        assert needed in script, needed
    for publish in ("skopeo", "cosign", "docker://"):
        assert publish not in script, publish
