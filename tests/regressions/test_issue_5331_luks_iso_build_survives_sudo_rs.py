"""tunaOS#5331: the LUKS E2E ISO build must pass its variables through sudo-rs.

Every cell of scheduled LUKS E2E run 46805456909 failed in "Build dev ISO".
ubuntu-latest is Ubuntu 26.04, and its sudo is sudo-rs. The step ran
`sudo -E env "PATH=$PATH" just iso ...`, and the log shows:

    sudo: preserving the entire environment is not supported, '-E' is ignored
    ==> Using tacklebox image: ghcr.io/tuna-os/tacklebox:latest
    curl: (6) Could not resolve host: github.com
    error: Recipe `iso` failed with exit code 1

TACKLEBOX_FROM_SOURCE=1 did not reach the `iso` recipe, so tacklebox ran from
its container image, and the live-customize container nested in it had no
resolver (job 143223939394, yellowfin:gnome; the same on albacore, skipjack
and bonito cells). This is the #4505 failure in a different workflow.

The test runs the step's real `run:` script under a fake sudo that acts like
sudo-rs: it ignores -E and a bare --preserve-env, keeps only the variables
named in --preserve-env=LIST, and runs the command. A fake `just` records the
environment the recipe receives.

Falsification: behavioural. Put `sudo -E` back on the Build dev ISO step, and
the fake drops TACKLEBOX_FROM_SOURCE and TBOX_CUSTOMIZE_NETWORK, so the test
fails.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "luks-e2e.yml"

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
args=(PATH=/usr/sbin:/usr/bin:/sbin:/bin)
for n in "${keep[@]}"; do
	[[ -v "$n" ]] && args+=("$n=${!n}")
done
exec env -i "${args[@]}" "$@"
"""

FAKE_JUST = r"""#!/bin/bash
python3 -I -c '
import json, os, sys
json.dump({"env": dict(os.environ), "argv": sys.argv[2:]}, open(sys.argv[1], "w"))
' "$(dirname "$0")/../just.json" "$@"
mkdir -p .build/iso
: > .build/iso/test.iso
"""


def _step(name: str) -> dict:
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    for job in doc["jobs"].values():
        for step in job.get("steps", []):
            if step.get("name") == name:
                return step
    raise AssertionError(f"no step named {name!r} in {WORKFLOW.name}")


def _resolve(value) -> str:
    return re.sub(r"\$\{\{[^}]*\}\}", "from-expression", str(value))


def test_build_dev_iso_reaches_just_with_its_variables(tmp_path):
    step = _step("Build dev ISO")
    work = tmp_path / "work"
    work.mkdir()
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in (("sudo", FAKE_SUDO_RS), ("just", FAKE_JUST)):
        (bindir / name).write_text(body, encoding="utf-8")
        (bindir / name).chmod(0o755)
    record = tmp_path / "just.json"
    env = {
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "GITHUB_REPOSITORY_OWNER": "tuna-os",
        "GITHUB_ENV": str(tmp_path / "github_env"),
        "GITHUB_OUTPUT": str(tmp_path / "github_output"),
    }
    env.update({k: _resolve(v) for k, v in (step.get("env") or {}).items()})
    env.update({"VARIANT": "yellowfin", "FLAVOR": "gnome"})
    r = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=work, env=env,
                       capture_output=True, text=True, timeout=60, check=False)
    assert r.returncode == 0, r.stderr
    got = json.loads(record.read_text())
    assert got["argv"] == ["iso", "yellowfin", "gnome", "ghcr", "", "1"], got["argv"]
    seen = got["env"]
    # Without it, tacklebox runs from its container image, whose nested
    # live-customize container has no resolver (job 143223939394).
    assert seen.get("TACKLEBOX_FROM_SOURCE") == "1", seen
    assert seen.get("TBOX_CUSTOMIZE_NETWORK") == "host", seen
    assert seen.get("GITHUB_REPOSITORY_OWNER") == "tuna-os", seen
    # `just` resolves through the runner's PATH, not sudo's secure_path.
    assert str(bindir) in seen.get("PATH", ""), seen
    assert "is ignored" not in r.stderr, r.stderr
