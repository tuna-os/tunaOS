"""Shared publish destination v1 conformance corpus (#3475).

Every case under tests/fixtures/publish-destination-v1/ is a complete
tunaos.toml plus the publish variables that are set. The public CLI
(scripts/config.py) validates it, and scripts/lib/publish-destination.sh
resolves the build config that the CLI prints.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'tests/fixtures/publish-destination-v1'
CLI = ROOT / 'scripts/config.py'
CASES = sorted(path.name for path in CORPUS.iterdir() if path.is_dir())
VARIABLES = ('IMAGE_REGISTRY', 'REPO_ORGANIZATION', 'GITHUB_REPOSITORY_OWNER')


def read(name, part):
    return json.loads((CORPUS / name / part).read_text(encoding='utf-8'))


def config(command, name):
    return subprocess.run([sys.executable, str(CLI), command, '--root', str(CORPUS / name)],
                          capture_output=True, text=True, check=False)


def resolve(build_config, env):
    clean = {key: value for key, value in os.environ.items() if key not in VARIABLES}
    script = 'set -euo pipefail; source scripts/lib/publish-destination.sh; tunaos_publish_destination "$1"'
    result = subprocess.run(
        ['bash', '-c', script, '_', str(build_config)],
        cwd=ROOT, env={**clean, **env}, capture_output=True, text=True, check=True)
    registry, namespace = result.stdout.split()
    return {'registry': registry, 'namespace': namespace}


@pytest.mark.parametrize('name', CASES)
def test_case(name, tmp_path):
    case, expected = read(name, 'case.json'), read(name, 'expected.json')
    result = config('validate', name)
    if 'rejected' in expected:
        assert result.returncode == 1, f'accepted: {result.stdout}'
        assert result.stderr.startswith('ERROR: ') and expected['rejected'] in result.stderr
        return
    assert result.returncode == 0, result.stderr
    shown = config('show', name)
    assert shown.returncode == 0, shown.stderr
    build_config = tmp_path / 'build-config.yml'
    build_config.write_text(shown.stdout, encoding='utf-8')
    assert resolve(build_config, case['env']) == expected


def test_corpus_is_complete():
    for name in CASES:
        assert {path.name for path in (CORPUS / name).iterdir()} == {'tunaos.toml', 'case.json', 'expected.json'}, name
        case, expected = read(name, 'case.json'), read(name, 'expected.json')
        assert set(case) == {'description', 'env'} and set(case['env']) <= set(VARIABLES), name
        rejected = set(expected) == {'rejected'} and bool(expected['rejected'])
        assert rejected != name.startswith('valid-'), name
        assert rejected or set(expected) == {'registry', 'namespace'}, name
    assert any(name.startswith('valid-') for name in CASES)
    assert any(not name.startswith('valid-') for name in CASES)
