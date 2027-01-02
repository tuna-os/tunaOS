"""tunaOS#6065: the attest step's log cap must not depend on `tail`.

ubuntu-26.04 ships uutils `tail`, which printed 27462 bytes for a 16384-byte
cap in the merge queue (run 51151725215). The step now cuts the string in
bash. Falsification: with a `tail` that ignores -c first on PATH, the old
`printf | tail -c` pipeline logs the whole payload; the bash cut does not.
"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "attest_tests", ROOT / "tests/test_sbom_attestation_cannot_colour_the_build.py"
)
attest_tests = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(attest_tests)

OVERPRINTING_TAIL = "#!/usr/bin/env bash\ncat\n"


def test_an_overprinting_tail_cannot_inflate_the_log_or_lose_the_marker(tmp_path):
    attest = attest_tests._load(attest_tests.ATTEST)
    proc, _, _ = attest_tests._run_attest_step(
        attest, tmp_path,
        "payload >&2; "
        "echo 'Post \"https://rekor.sigstore.dev/api\": status 502 Bad Gateway' >&2; "
        "exit 1",
        tail_stub=OVERPRINTING_TAIL,
    )
    step = next(
        s for s in attest["jobs"]["attest"]["steps"]
        if s.get("name") == "Attest SPDX SBOMs"
    )
    limit = int(step["env"]["LOG_TAIL_BYTES"])
    assert proc.returncode == 1
    assert "SIGSTORE_OUTAGE: verify-attestation" in proc.stderr
    assert len(proc.stdout + proc.stderr) < limit + 5_000
