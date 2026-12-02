"""#4699: the RHSM secret must never reach stdout/stderr, even under set -x."""

import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RHSM = ROOT / 'build_scripts/lib/rhsm.sh'
CANARIES = ('canary-user-4699', 'canary-pass-4699', 'canary-org-4699', 'canary-key-4699')


def run(tmp_path, secret, stub_rc):
    (tmp_path / 'subscription-manager').write_text(f'#!/bin/sh\nexit {stub_rc}\n')
    (tmp_path / 'subscription-manager').chmod(0o755)
    (tmp_path / 'rhsm').write_text(secret)
    script = textwrap.dedent(f'''
        set -xeuo pipefail
        export PATH={tmp_path}:$PATH
        source {RHSM}
        rhsm_load_secret {tmp_path}/rhsm
        rhsm_register
        case $- in *x*) echo XTRACE_RESTORED >&2;; esac
    ''')
    return subprocess.run(['/bin/bash', '-c', script], text=True, capture_output=True)


@pytest.mark.parametrize('secret', [
    'export RHSM_USER=canary-user-4699\nexport RHSM_PASSWORD=canary-pass-4699\n',
    'export RHSM_ORG=canary-org-4699\nexport RHSM_ACTIVATION_KEY=canary-key-4699\n',
])
@pytest.mark.parametrize('rc', [0, 1])
def test_canaries_absent_from_output(tmp_path, secret, rc):
    r = run(tmp_path, secret, rc)
    assert r.returncode == 0, r.stderr
    out = r.stdout + r.stderr
    for c in CANARIES:
        assert c not in out
    assert 'XTRACE_RESTORED' in r.stderr
    assert ('::warning' in out) == (rc != 0)
