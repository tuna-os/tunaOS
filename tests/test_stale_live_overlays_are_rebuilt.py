"""A moved installer pin rebuilds the live overlays that still carry the old one (#5971).

The fixed GNOME installer was pinned on main while every published overlay kept
the old one, because only the weekly run rebuilt them. These tests run
scripts/live_overlay_installer_pin.py against a stub registry.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/live-overlay.yml"
LABEL = "org.tunaos.live-overlay.installer-pin"
DEST = "ghcr.io/example"


def digest(char: str) -> str:
    return "sha256:" + char * 64


VERSIONS = {"downloads": {
    "bootc_installer_sha256": {"x86_64": "a" * 64, "aarch64": "b" * 64},
    "installer_image_digest": {"kde": {"x86_64": digest("c"), "aarch64": digest("d")}},
}}
GNOME_AMD = f"org.bootcinstaller.Installer@{digest('a')}"
GNOME_ARM = f"org.bootcinstaller.Installer@{digest('b')}"
KDE_AMD = f"org.tunaos.InstallerKde@{digest('c')}"
BASE_LABEL = "org.tunaos.live-overlay.base-digest"
BASES = {"amd64": digest("e"), "arm64": digest("f")}


def base_index(digests: dict = BASES) -> str:
    return json.dumps({"manifests": [
        {"digest": value, "platform": {"os": "linux", "architecture": arch}}
        for arch, value in digests.items()]})


def row(flavor: str, arch: str = "amd64") -> dict:
    return {"variant": "skipjack", "flavor": flavor, "image": f"skipjack:{flavor}",
            "platform": f"linux/{arch}"}


def run(tmp_path: Path, rows: list[dict], published: dict | None = None, bases: dict | None = None):
    """`published` maps "<tag> <arch>" to a pin, None (no label) or an error text,
    or to [pin, base digest]; by default an overlay is bound to the current base.
    `bases` maps a base "<name>:<tag>" to its raw index or an error text."""
    versions = tmp_path / "image-versions.yaml"
    versions.write_text(yaml.safe_dump(VERSIONS))
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps(published or {}))
    indexes = tmp_path / "bases.json"
    indexes.write_text(json.dumps(bases or {}))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "skopeo").write_text(f"""#!{sys.executable}
import json, sys
if "--raw" in sys.argv:
    image = sys.argv[-1].removeprefix("docker://{DEST}/")
    answer = json.load(open({str(indexes)!r})).get(image, {base_index()!r})
    if answer.startswith("error"):
        sys.exit(answer)
    sys.exit(print(answer))
arch = sys.argv[sys.argv.index("--override-arch") + 1]
tag = sys.argv[-1].removeprefix("docker://{DEST}/live-overlay:")
answer = json.load(open({str(answers)!r})).get(f"{{tag}} {{arch}}", "error: manifest unknown")
if isinstance(answer, str) and answer.startswith("error"):
    sys.exit(answer)
pin, base = answer if isinstance(answer, list) else (answer, {BASES!r}[arch])
labels = {{key: value for key, value in (("{LABEL}", pin), ("{BASE_LABEL}", base)) if value}}
print(json.dumps({{"config": {{"Labels": labels or None}}}}))
""")
    (bin_dir / "skopeo").chmod(0o755)
    command = [sys.executable, str(ROOT / "scripts/live_overlay_installer_pin.py"),
               "--versions", str(versions), "--retry-delay", "0"]
    if published is not None:
        command += ["--stale", DEST]
    return subprocess.run(command, input=json.dumps({"include": rows}), text=True, capture_output=True,
                          env=os.environ | {"PATH": f"{bin_dir}:{os.environ['PATH']}"})


def cells(result) -> list[tuple[str, str]]:
    assert result.returncode == 0, result.stderr
    return [(r["flavor"], r["platform"]) for r in json.loads(result.stdout)["include"]]


@pytest.mark.parametrize("flavor,arch,pin", [
    ("gnome", "amd64", GNOME_AMD),
    ("gnome-nvidia-hwe", "arm64", GNOME_ARM),
    ("pantheon", "amd64", GNOME_AMD),
    ("kde-hwe", "amd64", KDE_AMD),
])
def test_every_row_names_the_pin_of_its_desktop_and_architecture(tmp_path, flavor, arch, pin):
    result = run(tmp_path, [row(flavor, arch)])
    assert json.loads(result.stdout)["include"][0]["installer_pin"] == pin


def test_a_current_overlay_is_not_rebuilt(tmp_path):
    assert cells(run(tmp_path, [row("gnome"), row("kde")], {
        "skipjack-gnome amd64": GNOME_AMD, "skipjack-kde amd64": KDE_AMD})) == []


@pytest.mark.parametrize("old", [f"org.bootcinstaller.Installer@{digest('9')}", None])
def test_an_overlay_with_another_pin_or_none_is_rebuilt(tmp_path, old):
    assert cells(run(tmp_path, [row("gnome"), row("kde")], {
        "skipjack-gnome amd64": old, "skipjack-kde amd64": KDE_AMD})) == [("gnome", "linux/amd64")]


def test_one_stale_platform_rebuilds_the_whole_cell(tmp_path):
    """The workflow publishes a cell only with its complete platform set."""
    assert cells(run(tmp_path, [row("gnome"), row("gnome", "arm64")], {
        "skipjack-gnome amd64": GNOME_AMD, "skipjack-gnome arm64": None,
    })) == [("gnome", "linux/amd64"), ("gnome", "linux/arm64")]


@pytest.mark.parametrize("answer", ["error: manifest unknown", "error: timeout"])
def test_an_overlay_without_an_answer_is_reported_not_rebuilt(tmp_path, answer):
    result = run(tmp_path, [row("gnome"), row("kde")], {
        "skipjack-gnome amd64": answer, "skipjack-kde amd64": KDE_AMD})
    assert cells(result) == []
    assert "::warning::skipjack:gnome [linux/amd64]" in result.stderr


def test_an_unreachable_registry_fails(tmp_path):
    """Otherwise an outage reads as "nothing is stale"."""
    assert run(tmp_path, [row("gnome")], {"skipjack-gnome amd64": "error: timeout"}).returncode == 1


def test_a_registry_without_overlays_is_not_an_outage(tmp_path):
    assert cells(run(tmp_path, [row("gnome")], {})) == []


def test_every_real_cell_has_a_pin():
    """A new desktop without a pin must fail here, not in the weekly run."""
    matrix = subprocess.run(["bash", str(ROOT / "scripts/live-overlay-matrix.sh")],
                            check=True, capture_output=True, text=True).stdout
    result = subprocess.run([sys.executable, str(ROOT / "scripts/live_overlay_installer_pin.py")],
                            input=matrix, capture_output=True, text=True, check=True)
    rows = json.loads(result.stdout)["include"]
    assert rows
    assert all(re.fullmatch(r"[\w.]+@sha256:[0-9a-f]{64}", r["installer_pin"]) for r in rows)


def test_the_workflow_stamps_the_label_the_comparison_reads():
    text = WORKFLOW.read_text()
    assert f"LABEL {LABEL}=${{INSTALLER_PIN}}" in text
    jobs = yaml.safe_load(text)["jobs"]
    step = next(s for s in jobs["overlay"]["steps"] if s.get("name") == "Run live customize and publish overlay")
    assert step["env"]["INSTALLER_PIN"] == "${{ matrix.installer_pin }}"
    assert jobs["overlay"]["strategy"]["max-parallel"] <= 8


def test_a_moved_pin_starts_the_workflow_and_does_not_cancel_a_rebuild():
    workflow = yaml.safe_load(WORKFLOW.read_text())
    assert workflow[True]["push"] == {"branches": ["main"], "paths": ["image-versions.yaml"]}
    assert workflow["concurrency"]["cancel-in-progress"].startswith("${{ !(github.event_name == 'push'")
