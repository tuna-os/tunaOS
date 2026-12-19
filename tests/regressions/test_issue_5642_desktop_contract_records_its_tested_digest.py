"""tunaOS#5642: the build's Desktop contract job records the image it tested.

What shipped: e3f585a51 made docs/MATRIX-STATUS.md score desktop,
no_silent_omissions and parity from the build's Desktop contract job, but only
through that job's `tested-digest:` step. Its `Resolve tested platform digest`
step ran a user-level `skopeo login` after the job's `sudo podman login`, which
had left /run/user/1001/containers/auth.json unreadable by the runner user:

    level=fatal msg="get credentials: reading JSON file
    \"/run/user/1001/containers/auth.json\": ... permission denied"

(run 48073096053, job 147546403367; also runs 48176505948, 48070091015 and
48098990016). `continue-on-error` hid the failure, the tested-digest step was
skipped, and 23 cells (marlin, sailfin, skipjack, grouper, flounder, the cosmic
cells) kept a digest-mismatch from an older sweep on the 2026-12-08 board.

What the test holds: the step's own shell, run against a `skopeo` that refuses
the runner user's credentials and a `sudo` that runs it as root, prints the
amd64 digest spec to GITHUB_OUTPUT.

Falsification: behavioural. Restore the step from origin/main 5c9e93621 (a
user-level `skopeo login` and no SKOPEO) and the stub skopeo exits 1 with the
permission-denied message, so no `spec=` line is written.
"""

import json
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/reusable-build-image.yml"

INDEX = {
    "schemaVersion": 2,
    "mediaType": "application/vnd.oci.image.index.v1+json",
    "manifests": [
        {"digest": "sha256:" + "a" * 64, "platform": {"os": "linux", "architecture": "amd64"}},
        {"digest": "sha256:" + "b" * 64, "platform": {"os": "linux", "architecture": "arm64"}},
    ],
}


def _step(job: str, name: str) -> dict:
    doc = yaml.safe_load(WORKFLOW.read_text())
    steps = doc["jobs"][job]["steps"]
    return next(s for s in steps if s.get("name") == name)


def _stubs(bindir: Path, raw: Path) -> None:
    # skopeo as the runner user cannot read the root-written auth.json; as
    # root (ROOT_STUB=1, set by the sudo stub) it can.
    (bindir / "skopeo").write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "${ROOT_STUB:-}" != 1 ]]; then\n'
        '  echo "level=fatal msg=\\"get credentials: reading JSON file '
        '\\\\\\"/run/user/1001/containers/auth.json\\\\\\": permission denied\\"" >&2\n'
        "  exit 1\n"
        "fi\n"
        'case "$1" in\n'
        "  login) cat >/dev/null ;;\n"
        f'  inspect) cat "{raw}" ;;\n'
        "esac\n"
    )
    (bindir / "sudo").write_text('#!/usr/bin/env bash\nROOT_STUB=1 exec "$@"\n')
    for f in ("skopeo", "sudo"):
        (bindir / f).chmod(0o755)


def test_desktop_contract_resolves_its_tested_digest_after_a_root_login(tmp_path):
    raw = tmp_path / "index.json"
    raw.write_bytes(json.dumps(INDEX).encode())
    digest = "sha256:" + subprocess.run(
        ["sha256sum", str(raw)], capture_output=True, text=True, check=True
    ).stdout.split()[0]
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _stubs(bindir, raw)
    out = tmp_path / "out"
    out.touch()

    step = _step("verify_desktop", "Resolve tested platform digest")
    env = {
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "GITHUB_OUTPUT": str(out),
        "GITHUB_ACTOR": "ci",
        "IMAGE_REGISTRY": "ghcr.io/tuna-os",
        "REF": f"ghcr.io/tuna-os/marlin@{digest}",
        "INDEX_DIGEST": digest,
        "GITHUB_TOKEN": "token",
    }
    for key, value in (step.get("env") or {}).items():
        if "${{" not in str(value):
            env[key] = str(value)

    result = subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        cwd=ROOT, env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert out.read_text() == f"spec=amd64=sha256:{'a' * 64}\n"
