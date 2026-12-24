"""Scripts that start no Tuna image build must not be read by one.

tuna-pr-images.yml builds every Tuna cell when a pull request changes
`scripts/`. The matrix board, promotion, gate reports and CI checks live there
too, and one edit to them started 15 image builds. They are listed by
name as inert, in the workflow's `paths` and in tuna-pr-build-inputs.sh, so a
script that is not listed still builds.

This test keeps the list honest. It starts from the Containerfiles, the build
scripts, the build recipes, the image workflows and their local actions, and
follows every script that those name or import. An inert script must not be
reached.
"""

from __future__ import annotations

import ast
import fnmatch
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ".github/workflows/"
DETECTOR = ROOT / ".github/scripts/tuna-pr-build-inputs.sh"

ROOTS = (
    "Containerfile*", "build_scripts/*", "Justfile", "just/qcow2-build.just",
    "just/custom-overlay.just", "just/vm-pipeline.just",
    f"{WORKFLOWS}tuna-pr-images.yml", f"{WORKFLOWS}build-variant.yml",
    f"{WORKFLOWS}reusable-build-image.yml",
    ".github/actions/ghcr-login/*", ".github/actions/prepare-config/*",
    ".github/actions/setup-yq/*", ".github/actions/setup-just/*",
    ".github/scripts/install-oras.sh", ".github/scripts/tunaos-config-scope.py",
)

# Inert scripts that the image workflows do run, in jobs that a pull request
# never reaches: nothing is published there. Not followed further.
AFTER_PUBLISH = {
    "scripts/dispatch-live-overlay.sh": "live_overlay job, after Promote",
    "scripts/installer-walkthrough.py": "iso-e2e.sh installer mode; the Gate boots a disk",
    "scripts/install-checkpoints.py": "iso-e2e.sh installer mode; the Gate boots a disk",
}


@pytest.fixture(scope="module")
def tracked() -> list[str]:
    return subprocess.run(["git", "ls-files"], cwd=ROOT, check=True, text=True,
                          capture_output=True).stdout.splitlines()


def _leaves(value) -> list[str]:
    if isinstance(value, dict):
        return [leaf for item in value.values() for leaf in _leaves(item)]
    if isinstance(value, list):
        return [leaf for item in value for leaf in _leaves(item)]
    return [str(value)]


def _references(path: str, text: str) -> tuple[str, set[str]]:
    """(text that can run, imported module names) of one file.

    Comments and docstrings name scripts without using them. In a workflow only
    the jobs count: `paths` lists the inert scripts themselves.
    """
    if path.endswith(".py"):
        tree = ast.parse(text)
        docstrings = {
            id(node.value) for node in ast.walk(tree)
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        }
        strings, modules = [], set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                strings.append(node.value)
                if re.fullmatch(r"\w+(\.\w+)+", node.value):  # import_module("lib.x")
                    modules.add(node.value.rsplit(".", 1)[1])
            elif isinstance(node, ast.Import):
                modules.update(part for alias in node.names for part in alias.name.split("."))
            elif isinstance(node, ast.ImportFrom):
                modules.update((node.module or "").split("."))
                modules.update(alias.name for alias in node.names)
        return "\n".join(strings), modules
    if path.startswith(WORKFLOWS):
        text = "\n".join(_leaves(yaml.safe_load(text)["jobs"]))
    return "\n".join(line for line in text.splitlines() if not re.match(r"\s*#(?!!)", line)), set()


def reached_scripts(root: Path, files: list[str], stop=()) -> dict[str, str]:
    """script -> the file that uses it, for all that the image build can reach."""
    scripts = [f for f in files if f.startswith("scripts/") and not f.endswith(".md")]
    queue = [f for f in files if any(fnmatch.fnmatchcase(f, pattern) for pattern in ROOTS)]
    found: dict[str, str] = {}
    while queue:
        user = queue.pop(0)
        text, modules = _references(user, (root / user).read_text(errors="replace"))
        for script in scripts:
            name = script.rsplit("/", 1)[-1]
            used = re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", text) or (
                name.endswith(".py") and name[:-3] in modules)
            if used and script not in found and script != user:
                found[script] = user
                if script not in stop:
                    queue.append(script)
    return found


def _selects(path: str) -> bool:
    return subprocess.run(["bash", str(DETECTOR)], input=path + "\n", text=True,
                          capture_output=True, cwd=ROOT).returncode == 0


@pytest.fixture(scope="module")
def inert(tracked) -> set[str]:
    return {f for f in tracked if f.startswith("scripts/") and not _selects(f)}


def test_no_image_build_reads_an_inert_script(tracked, inert):
    reached = reached_scripts(ROOT, tracked, stop=AFTER_PUBLISH)
    used = {s: reached[s] for s in sorted(inert & set(reached)) if s not in AFTER_PUBLISH}
    assert not used, (
        "an image build uses these scripts, so tuna-pr-images.yml must build when they "
        f"change; take them out of both inert lists: {used}")


def test_the_walk_finds_the_known_build_inputs(tracked):
    """Guard the test above: a walk that finds nothing would always pass."""
    reached = reached_scripts(ROOT, tracked)
    assert {
        "scripts/build-image-inner.sh",       # Justfile
        "scripts/bootc-candidate.py",         # Containerfile.arch COPY
        "scripts/config.py",                  # prepare-config action
        "scripts/lib/tunaos_config.py",       # import
        "scripts/lib/flatpak_preinstall.py",  # loaded by file name
        "scripts/iso-delivery-policy.py",     # build-variant.yml
        "scripts/ghcr-repo-shim.py",          # build-image-inner.sh
        *AFTER_PUBLISH,
    } <= set(reached)


@pytest.mark.parametrize("user, text", [
    ("Containerfile.el10", "COPY scripts/board.py /x\n"),
    ("build_scripts/a.sh", "python3 scripts/board.py\n"),
    (f"{WORKFLOWS}reusable-build-image.yml", "jobs: {a: {steps: [{run: ./scripts/board.py}]}}\n"),
    ("scripts/tool.py", "import board\n"),
    ("scripts/tool.py", "from lib import board\n"),
])
def test_a_new_use_of_an_inert_script_is_found(tmp_path, user, text):
    files = {"Justfile": "    ./scripts/tool.py\n", "scripts/tool.py": "pass\n",
             "scripts/board.py": "pass\n", user: text}
    for name, body in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(body)
    assert reached_scripts(tmp_path, list(files))["scripts/board.py"] == user


def test_a_comment_is_not_a_use(tmp_path):
    files = {"Justfile": "# scripts/board.py reads this\n    ./scripts/tool.py\n",
             "scripts/tool.py": '"""Like board.py."""\n# board.py\n', "scripts/board.py": "pass\n"}
    (tmp_path / "scripts").mkdir()
    for name, body in files.items():
        (tmp_path / name).write_text(body)
    assert set(reached_scripts(tmp_path, list(files))) == {"scripts/tool.py"}


def test_both_inert_lists_name_the_same_scripts():
    """The `paths` filter starts the run and the detector picks the cells."""
    doc = yaml.safe_load((ROOT / WORKFLOWS / "tuna-pr-images.yml").read_text())
    paths = {p[1:].replace("/**", "/*") for p in doc[True]["pull_request"]["paths"] if p.startswith("!")}
    listed = set(re.findall(r"(?<![\w/.])scripts/[\w./*-]+(?= \||\)$)", DETECTOR.read_text(), re.MULTILINE))
    assert paths == listed - {"scripts/*"}


@pytest.mark.parametrize("path", [
    "scripts/gen-matrix-status.py", "scripts/promote-stable.py",
    "scripts/check-gate-liveness.py", "scripts/generate-catalog-snapshot.py"])
def test_board_and_promotion_scripts_start_no_build(path):
    assert not _selects(path)


def test_the_manual_overlay_probe_starts_no_build():
    """Only guppy-pantheon-overlay-probe.yml, a manual workflow, runs it (#5436)."""
    path = "scripts/probe-gentoo-overlay.sh"
    assert (ROOT / path).is_file()
    assert not _selects(path)


def test_the_arm64_boot_probe_starts_no_build():
    """It tests published images, from a dispatch-only workflow (#5425)."""
    assert not _selects("scripts/arm64-boot-probe.sh")


@pytest.mark.parametrize("path", [
    "scripts/live-media-preflight.sh", "scripts/live-media-preflight.pin"])
def test_the_live_media_preflight_starts_no_build(path):
    """It checks an ISO that is already built (#6104)."""
    assert not _selects(path)


@pytest.mark.parametrize("path", ["scripts/brand-new.py", "scripts/lib/brand_new.sh"])
def test_an_unknown_script_still_builds(path):
    assert _selects(path)
