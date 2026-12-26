"""The guppy Pantheon overlay probe measures Portage; it never publishes (#5436).

`guppy-pantheon-overlay-probe.yml` runs `scripts/probe-gentoo-overlay.sh` in the
pinned Gentoo stage3. These tests cover the parts that need no Gentoo host: the
shape of the workflow, the package list, and the verdict. A stub `emerge` on
PATH stands in for Portage.

Falsification: add another trigger, a secret or a push to the workflow, hand-write the
package list, or let a failed or not-run package end green, and a test fails.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "guppy-pantheon-overlay-probe.yml"
SCRIPT = ROOT / "scripts" / "probe-gentoo-overlay.sh"
OVERLAY = ROOT / "gentoo-overlay"
CONTAINERFILE = ROOT / "Containerfile.gentoo"
GNOME_ONLY = "gnome-extra/gnome-initial-setup"


@pytest.fixture(scope="module")
def doc() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _steps(doc: dict) -> list[dict]:
    return [step for job in doc["jobs"].values() for step in job["steps"]]


def _code(path: Path) -> str:
    return "\n".join(
        line for line in path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    )


# ── Workflow ─────────────────────────────────────────────────────────────────


def test_triggers_are_dispatch_and_overlay_pull_requests(doc):
    # PyYAML resolves the bare key `on:` to the boolean True.
    triggers = doc.get("on", doc.get(True))
    assert set(triggers) == {"workflow_dispatch", "pull_request"}
    assert triggers["pull_request"] == {
        "paths": [
            "gentoo-overlay/**",
            "scripts/probe-gentoo-overlay.sh",
            ".github/workflows/guppy-pantheon-overlay-probe.yml",
        ]
    }


def test_a_newer_run_of_the_same_ref_cancels_the_older_one(doc):
    assert "github.ref" in doc["concurrency"]["group"]
    assert doc["concurrency"]["cancel-in-progress"] is True


def test_token_is_read_only(doc):
    assert doc["permissions"] == {"contents": "read"}
    assert not [name for name, job in doc["jobs"].items() if "permissions" in job]
    checkouts = [s for s in _steps(doc) if s.get("uses", "").startswith("actions/checkout@")]
    assert checkouts
    assert all(s["with"]["persist-credentials"] is False for s in checkouts)


@pytest.mark.parametrize("path", [WORKFLOW, SCRIPT], ids=["workflow", "script"])
def test_nothing_publishes_and_no_failure_is_hidden(path):
    code = _code(path)
    for pattern in (
        r"secrets\.",
        r"github\.token",
        r"\b(docker|podman|skopeo|buildah|oras)\b.*\b(push|login|copy)\b",
        r"gh release",
        r"packages:\s*write",
        r"continue-on-error",
        r"\|\|\s*true\b",
    ):
        assert not re.search(pattern, code), f"{path.name} matches {pattern!r}"


def test_image_comes_from_the_guppy_variant(doc):
    code = _code(WORKFLOW)
    assert "get-base-image.sh guppy" in code
    for path in (WORKFLOW, SCRIPT):
        assert not re.search(r"stage3[:@]|sha256:", _code(path)), "second image pin"


def test_the_input_never_reaches_a_run_block(doc):
    for step in _steps(doc):
        assert "${{" not in step.get("run", "")
    (job,) = doc["jobs"].values()
    assert "inputs.packages" in job["env"]["PROBE_PACKAGES"]


def test_reports_after_the_build_is_cut_off(doc):
    (job,) = doc["jobs"].values()
    assert job["timeout-minutes"] < 360
    steps = job["steps"]
    probe = next(i for i, s in enumerate(steps) if "timeout-minutes" in s)
    assert steps[probe]["timeout-minutes"] < job["timeout-minutes"]
    # The script stops the build itself before the step limit does.
    limit = int(steps[probe]["env"]["PROBE_LIMIT_SECONDS"])
    assert limit / 60 < steps[probe]["timeout-minutes"]
    report = next(s for s in steps if "probe-gentoo-overlay.sh report" in s.get("run", ""))
    upload = next(s for s in steps if s.get("uses", "").startswith("actions/upload-artifact@"))
    assert steps.index(report) > probe
    for step in (report, upload):
        assert "always()" in step["if"]
    assert upload["with"]["retention-days"] <= 7


# ── Portage setup ────────────────────────────────────────────────────────────


def test_portage_setup_matches_the_containerfile():
    """The probe answers for guppy only while it uses guppy's USE and pins."""
    container = CONTAINERFILE.read_text(encoding="utf-8")
    script = SCRIPT.read_text(encoding="utf-8")
    pins = re.findall(r'echo "([^"]+)" >> /etc/portage/package\.use/', container)
    (desktop,) = re.findall(
        r"printf '([^']+)' \\\n\s+>> /etc/portage/package\.use/tunaos-desktops", container
    )
    pins += [line for line in desktop.split("\\n") if line]
    assert len(pins) > 10
    (use,) = re.findall(r"echo '(USE=\"[^\"]+\")'", container)
    (binhost,) = re.findall(r"sync-uri = (https://\S+?)\\n", container)
    (features,) = re.findall(r"echo '(FEATURES=\"[^\"]+\")'", container)
    lines = {line.strip() for line in script.splitlines()}
    assert not [pin for pin in pins if pin not in lines]
    for value in (use, features):
        assert value in script
    assert f"sync-uri = {binhost}" in script


def test_testing_keywords_are_not_global():
    code = _code(SCRIPT)
    assert "*/*::tunaos ~amd64" in code
    assert not re.search(r"\*/\*\s+~amd64|ACCEPT_KEYWORDS", code)


def test_every_overlay_category_is_known_to_portage():
    """Portage refuses a category that no repository lists.

    Without profiles/categories, `emerge --pretend` on the pinned stage3 said
    "'pantheon-base/applications-menu' has a category that is not listed in
    /etc/portage/categories" and found no ebuild.
    """
    ours = (OVERLAY / "profiles" / "categories").read_text(encoding="utf-8").split()
    used = {p.parts[-3] for p in OVERLAY.glob("*/*/*.ebuild")}
    # Categories that ::gentoo, the overlay's master, already lists.
    gentoo = {"dev-libs", "gnome-extra", "x11-misc", "x11-wm"}
    assert used - gentoo == set(ours)


# ── Package list and verdict ─────────────────────────────────────────────────

STUB = """#!/usr/bin/env bash
# Stub emerge. FAIL_RESOLVE / FAIL_JOINT / FAIL_BUILD / SKIP_BUILD name packages.
echo "$*" >>"$STUB_CALLS"
atoms=()
for arg in "$@"; do [[ "$arg" == =* ]] && atoms+=("$arg"); done
if [[ " $* " == *" --pretend "* ]]; then
	((${#atoms[@]} > 1)) && [[ -n "${FAIL_JOINT:-}" ]] && exit 1
	for a in "${atoms[@]}"; do
		if [[ -n "${FAIL_RESOLVE:-}" && "$a" == *"$FAIL_RESOLVE"* ]]; then
			echo "- x/y-1::gentoo (Change USE: +vala)"; exit 1
		fi
	done
	exit 0
fi
[[ -n "${HANG_BUILD:-}" ]] && exec sleep 30
rc=0
for a in "${atoms[@]}"; do
	cpv="${a#=}"; cpv="${cpv%%::*}"
	[[ -n "${SKIP_BUILD:-}" && "$cpv" == *"$SKIP_BUILD"* ]] && { rc=1; continue; }
	if [[ -n "${FETCH_FAIL:-}" && "$cpv" == *"$FETCH_FAIL"* ]]; then
		echo " * The following package has failed to build, install, or execute postinst:"
		echo " *  ($cpv:0/0::tunaos, ebuild scheduled for merge)"
		for ((i = 0; i < 40000; i++)); do echo " * more output"; done
		rc=1; continue
	fi
	if [[ -n "${FAIL_BUILD:-}" && "$cpv" == *"$FAIL_BUILD"* ]]; then
		mkdir -p "$PROBE_LOGDIR"
		echo " * ERROR: $cpv::tunaos failed (compile phase):" >"$PROBE_LOGDIR/${cpv/\\//:}:20260101-000000.log"
		echo "the-last-line-of-the-log" >>"$PROBE_LOGDIR/${cpv/\\//:}:20260101-000000.log"
		rc=1; continue
	fi
	mkdir -p "$PROBE_VDB/$cpv"; echo "${VDB_REPO:-tunaos}" >"$PROBE_VDB/$cpv/repository"
done
exit $rc
"""


@pytest.fixture
def probe(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    stub = bindir / "emerge"
    stub.write_text(STUB)
    stub.chmod(0o755)
    calls = tmp_path / "calls"

    def run(command: str, packages: str = "", **env: str) -> subprocess.CompletedProcess:
        full = {
            "PATH": f"{bindir}:{os.environ['PATH']}",
            "PROBE_PACKAGES": packages,
            "PROBE_OUT": str(tmp_path / "out"),
            "PROBE_VDB": str(tmp_path / "vdb"),
            "PROBE_LOGDIR": str(tmp_path / "logs"),
            "STUB_CALLS": str(calls),
            "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
            **env,
        }
        return subprocess.run(
            ["bash", str(SCRIPT), command], env=full, capture_output=True, text=True, timeout=60
        )

    run.calls = calls
    run.tmp = tmp_path
    return run


def _ebuild_atoms() -> set[str]:
    return {
        f"={p.parts[-3]}/{p.stem}::tunaos"
        for p in OVERLAY.glob("*/*/*.ebuild")
        if f"{p.parts[-3]}/{p.parts[-2]}" != GNOME_ONLY
    }


def _rows(probe) -> dict[str, tuple[str, str]]:
    text = (probe.tmp / "summary.md").read_text()
    rows = re.findall(r"^\| `([^`]+)` \| ([^|]+) \| ([^|]+) \|$", text, re.M)
    return {name: (a, b) for name, a, b in rows}


def test_default_list_is_the_ebuilds_on_disk(probe):
    result = probe("list")
    assert result.returncode == 0, result.stderr
    listed = result.stdout.split()
    assert len(listed) == len(set(listed))
    assert set(listed) == _ebuild_atoms()
    assert len([a for a in listed if a.startswith("=dev-libs/granite-")]) == 2


def test_named_packages_select_every_version(probe):
    result = probe("list", "x11-wm/gala  dev-libs/granite")
    assert result.returncode == 0, result.stderr
    names = [re.sub(r"-[\d.]+::tunaos$", "", a) for a in result.stdout.split()]
    assert sorted(names) == ["=dev-libs/granite", "=dev-libs/granite", "=x11-wm/gala"]


@pytest.mark.parametrize(
    "bad",
    ["x11-wm/mutter", "gala", "x11-wm/*", "x11-wm/gala --version", "$(id)",
     "../x11-wm/gala", "x11-wm/gala\nx11-wm/nope", "=x11-wm/gala-8.6.2"],
)
def test_unknown_package_is_refused(probe, bad):
    result = probe("list", bad)
    assert result.returncode == 2
    assert result.stdout == ""


def test_all_built_is_green(probe):
    assert probe("probe").returncode == 0
    report = probe("report")
    assert report.returncode == 0, report.stdout
    rows = _rows(probe)
    whole = rows.pop("whole set")
    assert whole[0] == "pass"
    assert set(rows) == {a[1:].removesuffix("::tunaos") for a in _ebuild_atoms()}
    assert set(rows.values()) == {("pass", "built")}


def test_overlay_packages_are_built_from_source(probe):
    probe("probe")
    builds = [c for c in probe.calls.read_text().splitlines() if "--pretend" not in c]
    assert len(builds) == 1
    assert "--keep-going" in builds[0]
    assert "--usepkg-exclude" in builds[0] and "x11-wm/gala " in builds[0]


def test_one_unresolved_package_does_not_hide_the_others(probe):
    probe("probe", FAIL_RESOLVE="x11-wm/gala")
    report = probe("report")
    assert report.returncode != 0
    rows = _rows(probe)
    assert rows["x11-wm/gala-8.6.2"] == ("fail", "not run")
    assert rows["whole set"][0] == "fail"
    assert rows["dev-libs/granite-7.8.1"] == ("pass", "built")
    assert "Change USE: +vala" in report.stdout


def test_joint_conflict_is_red_and_still_builds_each_package(probe):
    probe("probe", FAIL_JOINT="1")
    assert probe("report").returncode != 0
    rows = _rows(probe)
    assert rows.pop("whole set")[0] == "fail"
    assert set(rows.values()) == {("pass", "built")}


def test_failed_build_is_red_and_shows_the_log(probe):
    probe("probe", FAIL_BUILD="x11-wm/gala", SKIP_BUILD="pantheon-base/greeter")
    report = probe("report")
    assert report.returncode != 0
    rows = _rows(probe)
    assert rows["x11-wm/gala-8.6.2"] == ("pass", "failed")
    assert rows["pantheon-base/greeter-8.1.2"] == ("pass", "not run")
    assert "the-last-line-of-the-log" in report.stdout
    # upload-artifact refuses a file name that holds a colon.
    assert not [p for p in (probe.tmp / "out").rglob("*") if ":" in p.name]


def test_a_failure_without_a_build_log_is_failed(probe):
    """A failed fetch or postinst appears only in the closing list of emerge."""
    probe("probe", "x11-wm/gala", FETCH_FAIL="x11-wm/gala")
    assert probe("report").returncode != 0
    assert _rows(probe)["x11-wm/gala-8.6.2"] == ("pass", "failed")


def test_not_run_alone_is_red(probe):
    probe("probe", "x11-wm/gala", SKIP_BUILD="x11-wm/gala")
    assert probe("report").returncode != 0
    assert _rows(probe)["x11-wm/gala-8.6.2"] == ("pass", "not run")


def test_a_package_from_another_repository_is_not_built(probe):
    probe("probe", "dev-libs/granite", VDB_REPO="gentoo")
    assert probe("report").returncode != 0
    assert "built" not in {b for _, b in _rows(probe).values()}


def test_build_past_the_limit_is_not_run(probe):
    probe("probe", "x11-wm/gala", HANG_BUILD="1", PROBE_LIMIT_SECONDS="3")
    assert probe("report").returncode != 0
    assert _rows(probe)["x11-wm/gala-8.6.2"] == ("pass", "not run")


def test_report_without_a_probe_is_red(probe):
    """The container never started, or the setup failed."""
    report = probe("report")
    assert report.returncode != 0
    rows = _rows(probe)
    assert len(rows) == len(_ebuild_atoms()) + 1
    assert set(rows.values()) == {("not run", "not run")}
