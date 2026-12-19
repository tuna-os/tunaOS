"""tunaOS#4505: the amd64 ISO job must pass its variables through sudo-rs.

ubuntu-latest is Ubuntu 26.04, and its sudo is sudo-rs. sudo-rs ignores `-E`
and a bare `--preserve-env`:

    sudo: preserving the entire environment is not supported, '-E' is ignored

The ISO job in reusable-build-artifacts.yml ran
`sudo -E bash ./scripts/build-iso-tacklebox.sh`. On the amd64 leg,
TACKLEBOX_FROM_SOURCE=1 did not reach the script, so tacklebox ran from
ghcr.io/tuna-os/tacklebox:latest ("Using tacklebox image" in the log). The
live-customize container nested in it could not resolve a host name, and
gurnard:pantheon stopped at ensure_polkit with "Temporary failure resolving
'archive.ubuntu.com'" (Build Gurnard run 46164859591, job 141046998142; also
run 46152211971). The arm64 leg runs on ubuntu-24.04-arm with classic sudo and
passed in both runs. `--preserve-env=LIST` keeps the named variables on both
sudo implementations (hanthor/tunaos-999 run 44951232425, PR #4888).

These tests run each step's real `run:` script under a fake sudo that acts
like sudo-rs: it keeps only the variables named in `--preserve-env=LIST`. The
fake records the environment that the command would receive.

Falsification: behavioural. Put `sudo -E` (or a bare `--preserve-env`) back on
the Build Live ISO step, and the fake drops TACKLEBOX_FROM_SOURCE and
TBOX_CUSTOMIZE_NETWORK, so test_build_live_iso_reaches_the_script_with_its_variables
fails. Put the bare `--preserve-env` back on the boot gate, and LIVE_MARKER
is dropped, so test_boot_gate_reaches_iso_e2e_with_its_marker fails.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "reusable-build-artifacts.yml"

# sudo-rs 0.2.x: -E and a bare --preserve-env are ignored with a warning;
# --preserve-env=A,B keeps A and B. Everything else is reset.
FAKE_SUDO_RS = r"""#!/bin/bash
keep=()
while [[ $# -gt 0 ]]; do
	case "$1" in
	-E | --preserve-env)
		echo "sudo: preserving the entire environment is not supported, '$1' is ignored" >&2
		shift ;;
	--preserve-env=*)
		IFS=, read -r -a names <<<"${1#--preserve-env=}"
		keep+=("${names[@]}")
		shift ;;
	-*) echo "fake sudo-rs: unexpected option $1" >&2; exit 2 ;;
	*) break ;;
	esac
done
python3 -I -c '
import json, os, sys
keep = sys.argv[2:]
env = {k: os.environ[k] for k in keep if k in os.environ}
with open(sys.argv[1], "w") as f:
    json.dump({"env": env}, f)
' "$SUDO_RECORD" "${keep[@]}"
printf "%s\n" "$@" > "$SUDO_RECORD.argv"
"""


def _job_and_step(name: str) -> tuple[dict, dict]:
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    for job in doc["jobs"].values():
        for step in job.get("steps", []):
            if step.get("name") == name:
                return job, step
    raise AssertionError(f"no step named {name!r} in {WORKFLOW.name}")


def _resolve(value) -> str:
    # The workflow's ${{ ... }} expressions are not evaluated here. Each one
    # becomes a fixed value so the test can see whether it gets through sudo.
    return re.sub(r"\$\{\{[^}]*\}\}", "from-expression", str(value))


def _run_step(tmp_path: Path, name: str, extra_env: dict[str, str]) -> dict:
    job, step = _job_and_step(name)
    work = tmp_path / "work"
    work.mkdir()
    # The boot gate sources scripts/lib/hardware-live.sh, which reads
    # build_scripts/lib/hardware-profiles.json beside it.
    for d in ("scripts", "build_scripts"):
        (work / d).symlink_to(ROOT / d)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    sudo = bindir / "sudo"
    sudo.write_text(FAKE_SUDO_RS, encoding="utf-8")
    sudo.chmod(0o755)
    record = tmp_path / "sudo.json"

    env = {
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "SUDO_RECORD": str(record),
        "GITHUB_REPOSITORY_OWNER": "tuna-os",
    }
    env.update({k: _resolve(v) for k, v in (job.get("env") or {}).items()})
    env.update({k: _resolve(v) for k, v in (step.get("env") or {}).items()})
    env.update(extra_env)
    r = subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert r.returncode == 0, r.stderr
    assert record.exists(), f"{name}: the step never called sudo\n{r.stderr}"
    out = json.loads(record.read_text())
    out["argv"] = Path(f"{record}.argv").read_text().splitlines()
    out["stderr"] = r.stderr
    return out


def test_build_live_iso_reaches_the_script_with_its_variables(tmp_path):
    got = _run_step(
        tmp_path,
        "Build Live ISO",
        {"VARIANT": "gurnard", "FLAVOR": "pantheon", "IMAGE_TAG": "pantheon-linux-amd64"},
    )
    assert got["argv"][:2] == ["bash", "./scripts/build-iso-tacklebox.sh"], got["argv"]
    env = got["env"]
    # Without it, tacklebox runs from its container image, and nested podman
    # there has no resolver (job 141046998142).
    assert env.get("TACKLEBOX_FROM_SOURCE") == "1", env
    assert env.get("TBOX_CUSTOMIZE_NETWORK") == "host", env
    # scripts/publish-destination.sh picks the registry from these two.
    assert "IMAGE_REGISTRY" in env, env
    assert env.get("GITHUB_REPOSITORY_OWNER") == "tuna-os", env
    assert "is ignored" not in got["stderr"], got["stderr"]


def test_boot_gate_reaches_iso_e2e_with_its_marker(tmp_path):
    if not shutil.which("jq"):
        raise AssertionError("jq is required: scripts/lib/hardware-live.sh reads the profiles with it")
    got = _run_step(
        tmp_path,
        "Boot gate: verify ISO readiness",
        {"VARIANT": "gurnard", "FLAVOR": "pantheon", "PLATFORM": "linux/amd64"},
    )
    assert got["argv"][0] == "./scripts/iso-e2e.sh", got["argv"]
    env = got["env"]
    assert env.get("LIVE_MARKER"), env
    assert {"VARIANT", "FLAVOR", "PLATFORM"} <= env.keys(), env
    assert "is ignored" not in got["stderr"], got["stderr"]
