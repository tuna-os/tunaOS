"""The contract sweep carries the scheduled bootc image checks (#5856).

daily-verify.yml pulled three images a day, on its own cron, that
desktop-contract-sweep.yml had to pull anyway. The sweep now runs the same
checks on every cell it pulls, and daily-verify.yml is manual only.

`bootc_status` is a separate axis: promote-stable.py and gen-matrix-status.py
read `status` and `omissions_status`, so a bootc failure must fail the sweep
run without changing either.

Falsification: behavioural. The sweep's own step scripts run against stub
`sudo`, `podman` and `skopeo` commands.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
REF = "ghcr.io/tuna-os/published:tag"
GOOD_LABELS = {"containers.bootc": "1", "ostree.bootable": "1"}

needs_jq = pytest.mark.skipif(not shutil.which("jq"), reason="jq not installed")

PODMAN = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$CALLS"
case "$*" in
"manifest inspect "*) [[ "$STUB_EXISTS" == yes ]] ;;
"image inspect "*)
	[[ "$STUB_EXISTS" == yes && "$STUB_INSPECT_RC" == 0 ]] || exit 1
	printf '[{"Config":{"Labels":%s}}]\\n' "$STUB_LABELS" ;;
"pull "*) exit "$STUB_PULL_RC" ;;
*/vde.sh*) echo "contract output"; exit "$STUB_CONTRACT_RC" ;;
*/vpw.sh*) echo "TUNAOS_WISHLIST_OK" ;;
*"bootc install print-configuration") echo "bootc says so"; exit "$STUB_BOOTC_RC" ;;
*) echo "unexpected podman call: $*" >&2; exit 99 ;;
esac
"""


def _load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _triggers(name: str) -> dict:
    doc = _load(name)
    return doc.get("on", doc.get(True))


def _script(workflow: str, job: str, step: str) -> str:
    return next(s["run"] for s in _load(workflow)["jobs"][job]["steps"] if s.get("name") == step)


def _bash(script: str, cwd: Path, **env: str) -> subprocess.CompletedProcess:
    # The flags GitHub uses for `shell: bash`.
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-e", "-o", "pipefail", "-c", script],
        cwd=cwd, env={**os.environ, **env}, text=True, capture_output=True,
    )


def _executable(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    path.chmod(0o755)


def _check_cell(tmp_path: Path, variant: str = "yellowfin", labels: dict | None = GOOD_LABELS,
                **stub: str) -> tuple[dict, list[str]]:
    """Run the per-cell step; return result.json and the podman calls."""
    bin_dir = tmp_path / "bin"
    _executable(bin_dir / "sudo", '#!/usr/bin/env bash\nexec "$@"\n')
    _executable(bin_dir / "podman", PODMAN)
    _executable(bin_dir / "skopeo", "#!/usr/bin/env bash\nexit 1\n")
    _executable(bin_dir / "sleep", "#!/usr/bin/env bash\n")
    _executable(tmp_path / "scripts/published-image-ref.sh", f"echo {REF}\n")
    _executable(tmp_path / "scripts/lib/platform-digest.sh",
                "platform_manifest_digest() { echo sha256:abc; }\n")
    calls = tmp_path / "calls"
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}", "CALLS": str(calls),
        "VARIANT": variant, "DESKTOP": "gnome", "CELL": f"{variant}:gnome",
        "STUB_EXISTS": "yes", "STUB_INSPECT_RC": "0", "STUB_PULL_RC": "0",
        "STUB_CONTRACT_RC": "0", "STUB_BOOTC_RC": "0",
        "STUB_LABELS": json.dumps(labels), **stub,
    }
    script = _script("desktop-contract-sweep.yml", "sweep",
                     "Run the contract against the published image")
    done = _bash(script, tmp_path, **env)
    assert done.returncode == 0, done.stderr
    return json.loads((tmp_path / "result.json").read_text()), calls.read_text().splitlines()


@needs_jq
def test_a_good_image_passes_with_one_pull_of_the_published_ref(tmp_path):
    result, calls = _check_cell(tmp_path)
    assert result["bootc_status"] == "pass"
    assert len([c for c in calls if c.startswith("pull ")]) == 1
    run = next(c for c in calls if c.endswith("bootc install print-configuration"))
    assert REF in run and "--privileged" in run
    assert re.search(r"system_files/usr/lib/bootc/install/00-tunaos\.toml:\S+:ro", run)


@needs_jq
@pytest.mark.parametrize(
    ("labels", "bootc_rc", "named"),
    [
        ({"ostree.bootable": "1"}, "0", "containers.bootc"),
        ({"containers.bootc": "1", "ostree.bootable": "0"}, "0", "ostree.bootable"),
        (None, "0", "containers.bootc"),
        (GOOD_LABELS, "3", "exited 3"),
    ],
)
def test_a_bootc_failure_leaves_the_other_verdicts_alone(tmp_path, labels, bootc_rc, named):
    result, _ = _check_cell(tmp_path, labels=labels, STUB_BOOTC_RC=bootc_rc)
    assert result["bootc_status"] == "fail"
    assert named in result["bootc_reason"]
    assert (result["status"], result["reason"]) == ("pass", "contract satisfied")
    assert result["omissions_status"] == "pass"


@needs_jq
def test_a_contract_failure_does_not_become_a_bootc_failure(tmp_path):
    result, _ = _check_cell(tmp_path, STUB_CONTRACT_RC="1")
    assert (result["status"], result["bootc_status"]) == ("fail", "pass")


@needs_jq
@pytest.mark.parametrize(
    ("stub", "status"),
    [({"STUB_EXISTS": "no"}, "missing"), ({"STUB_PULL_RC": "1"}, "error"),
     ({"STUB_INSPECT_RC": "1"}, "pass")],
)
def test_an_image_that_was_not_read_is_untested(tmp_path, stub, status):
    result, _ = _check_cell(tmp_path, **stub)
    assert (result["status"], result["bootc_status"]) == (status, "untested")
    assert result["bootc_reason"]


@needs_jq
def test_guppy_stays_excluded_and_says_so(tmp_path):
    result, calls = _check_cell(tmp_path, variant="guppy", labels={}, STUB_BOOTC_RC="1")
    assert result["bootc_status"] == "untested"
    assert "excluded" in result["bootc_reason"] and "#657" in result["bootc_reason"]
    assert not any("print-configuration" in c for c in calls)


def _collate(tmp_path: Path, bootc: dict[str, str], lost: tuple[str, ...] = ()):
    """Run the Baseline job's table and gate steps over synthetic cells."""
    for cell, status in bootc.items():
        variant, desktop = cell.split(":")
        out = tmp_path / "results" / f"contract-{variant}-{desktop}"
        out.mkdir(parents=True)
        (out / "result.json").write_text(json.dumps({
            "cell": cell, "variant": variant, "desktop": desktop, "status": "pass",
            "reason": "contract satisfied", "exit": "0", "omissions_status": "pass",
            "omissions_reason": "", "bootc_status": status, "bootc_reason": f"why {cell}",
        }))
    include = [dict(zip(("variant", "desktop"), c.split(":"))) for c in (*bootc, *lost)]
    built = _bash(_script("desktop-contract-sweep.yml", "collate", "Build the baseline table"),
                  tmp_path, MATRIX_JSON=json.dumps({"include": include}),
                  GITHUB_STEP_SUMMARY=str(tmp_path / "summary.md"))
    assert built.returncode == 0, built.stderr
    gate = _bash(_script("desktop-contract-sweep.yml", "collate", "Desktop completeness gate"),
                 tmp_path)
    rows = {r["cell"]: r for r in json.loads((tmp_path / "all.json").read_text())}
    return gate, rows, (tmp_path / "baseline.md").read_text()


@needs_jq
def test_a_bootc_failure_trips_the_gate_and_names_the_cell(tmp_path):
    gate, rows, table = _collate(
        tmp_path, {"a:gnome": "pass", "b:kde": "fail", "c:niri": "fail", "d:xfce": "untested"})
    assert gate.returncode == 1
    error = next(line for line in gate.stdout.splitlines() if line.startswith("::error::"))
    assert "b:kde" in error and "c:niri" in error
    assert "a:gnome" not in error and "d:xfce" not in error
    assert rows["b:kde"]["status"] == "pass"
    assert "| b:kde | why b:kde |" in table and "| d:xfce | why" not in table


@needs_jq
def test_an_untested_bootc_result_does_not_trip_the_gate(tmp_path):
    gate, _, _ = _collate(tmp_path, {"a:gnome": "pass", "guppy:gnome": "untested"})
    assert gate.returncode == 0, gate.stdout


@needs_jq
def test_a_lost_cell_is_untested_and_still_trips_the_gate(tmp_path):
    gate, rows, _ = _collate(tmp_path, {"a:gnome": "pass"}, lost=("b:kde",))
    assert rows["b:kde"]["status"] == "lost"
    assert rows["b:kde"]["bootc_status"] == "untested"
    assert gate.returncode == 1


def test_the_sweep_is_daily_and_daily_verify_is_manual():
    crons = [s["cron"] for s in _triggers("desktop-contract-sweep.yml")["schedule"]]
    assert any(re.fullmatch(r"\d+ \d+ \* \* \*", c) for c in crons), crons
    assert set(_triggers("daily-verify.yml")) == {"workflow_dispatch"}


@needs_jq
def test_the_manual_verify_reads_the_published_ref_and_reports_it(tmp_path):
    """bonito-rawhide:kde publishes as bonito:kde-rawhide."""
    _executable(tmp_path / "scripts/published-image-ref.sh",
                '[[ "$*" == "bonito-rawhide kde ghcr" ]] && echo ' + REF + "\n")
    _executable(tmp_path / "bin/skopeo",
                '#!/usr/bin/env bash\necho "$*" >> "$CALLS"\nexit 1\n')
    calls, output = tmp_path / "calls", tmp_path / "output"
    done = _bash(_script("daily-verify.yml", "verify", "Verify image"), tmp_path,
                 PATH=f"{tmp_path / 'bin'}:{os.environ['PATH']}", CALLS=str(calls),
                 GITHUB_OUTPUT=str(output), VARIANT="bonito-rawhide", FLAVOR="kde",
                 OWNER="tuna-os")
    assert done.returncode == 1  # the stub registry has no image
    assert calls.read_text().strip() == f"inspect docker://{REF}"
    # A failed step keeps its outputs, so the reporter can name the image.
    assert output.read_text().strip() == f"image_ref={REF}"
    reporter = next(s for s in _load("daily-verify.yml")["jobs"]["verify"]["steps"]
                    if s.get("name") == "Create Issue on Failure")
    assert reporter["env"]["IMAGE_REF"] == "${{ steps.run_verify.outputs.image_ref }}"
    assert "${IMAGE_REF" in reporter["run"]
