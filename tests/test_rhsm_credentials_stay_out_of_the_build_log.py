"""#4699: the RHSM secret must never reach stdout/stderr, even under set -x."""

import shutil
import subprocess
import shlex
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
        export PATH={shlex.quote(str(tmp_path))}:$PATH
        source {shlex.quote(str(RHSM))}
        rhsm_load_secret {shlex.quote(str(tmp_path / 'rhsm'))}
        rhsm_register
        case $- in *x*) echo XTRACE_RESTORED >&2;; esac
    ''')
    return subprocess.run([shutil.which('bash'), '-c', script], text=True, capture_output=True)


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


def test_unparsable_secret_file_fails_loudly(tmp_path):
    r = run(tmp_path, 'export RHSM_USER=(\n', 0)
    assert r.returncode != 0


def test_host_script_keeps_credentials_out_of_xtrace(tmp_path):
    """build-image-inner.sh runs under set -x; its RHSM block must not trace values."""
    src = (ROOT / 'scripts/build-image-inner.sh').read_text()
    start = src.index('# RHSM secret (RHEL only)')
    end = src.index('\nset -x\n', start) + len('\nset -x\n')
    script = 'set -euxo pipefail\nBUILD_ARGS=()\n' + src[start:end]
    env = {'PATH': '/usr/bin:/bin', 'RHSM_USER': CANARIES[0], 'RHSM_PASSWORD': CANARIES[1],
           'RHSM_ORG': CANARIES[2], 'RHSM_ACTIVATION_KEY': CANARIES[3]}
    r = subprocess.run([shutil.which('bash'), '-c', script], text=True, capture_output=True, env=env)
    assert r.returncode == 0, r.stderr
    for c in CANARIES:
        assert c not in r.stdout + r.stderr
