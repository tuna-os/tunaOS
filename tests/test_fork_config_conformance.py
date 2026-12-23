"""Shared fork config (branding) v1 conformance corpus (#3475).

Every case under tests/fixtures/fork-config-v1/ is a complete tunaos.toml. It
runs through the public CLI (scripts/config.py), which reads it with
tunaos_config.load(). The normalized output is read back from the adapters
that image builds consume, so inherited values are the ones an image gets.
"""
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'tests/fixtures/fork-config-v1'
CLI = ROOT / 'scripts/config.py'
CASES = sorted(path.name for path in CORPUS.iterdir() if path.is_dir())
COMMANDS = {'validate', 'generate-variant-identity'}

# Normalized field -> the variable that build_scripts/90-image-info.sh sources.
PROJECT = {
    'name': 'TUNAOS_PROJECT_NAME', 'id': 'TUNAOS_PROJECT_ID', 'cpe_vendor': 'TUNAOS_CPE_VENDOR',
    'website': 'TUNAOS_WEBSITE', 'docs_url': 'TUNAOS_DOCS_URL',
    'countme_endpoint': 'TUNAOS_COUNTME_ENDPOINT', 'countme_metrics_url': 'TUNAOS_COUNTME_METRICS_URL',
}
BRANDING = {
    'homepage': 'TUNAOS_HOME_URL', 'documentation': 'TUNAOS_DOCUMENTATION_URL', 'support': 'TUNAOS_SUPPORT_URL',
    'bug_report': 'TUNAOS_BUG_REPORT_URL', 'plymouth': 'TUNAOS_PLYMOUTH_THEME',
}
VARIANT_COLUMNS = ('accent', 'gnome_accent', 'base', 'homage', 'plymouth')


def read(name, part):
    return json.loads((CORPUS / name / part).read_text(encoding='utf-8'))


def config(command, name, *args):
    return subprocess.run([sys.executable, str(CLI), command, '--root', str(CORPUS / name), *args],
                          capture_output=True, text=True, check=False)


def source_identity(path):
    """The variables and codenames a build script sees after sourcing the adapter."""
    script = ('set -eu; source "$1"; shift; for k in "$@"; do printf "%s=%s\\n" "$k" "${!k}"; done; '
              'for k in "${!TUNAOS_CODENAMES[@]}"; do printf "codename:%s=%s\\n" "$k" "${TUNAOS_CODENAMES[$k]}"; done')
    out = subprocess.run(['bash', '-c', script, '_', str(path), *PROJECT.values(), *BRANDING.values()],
                         capture_output=True, text=True, check=True).stdout
    return dict(line.split('=', 1) for line in out.splitlines())


def normalized(name, tmp_path):
    identity, variants = tmp_path / 'identity.env', tmp_path / 'variant-identity.tsv'
    for command, output in (('generate-identity', identity), ('generate-variant-identity', variants)):
        result = config(command, name, '--output', str(output))
        assert result.returncode == 0, result.stderr
    values = source_identity(identity)
    rows = [line.split('\t') for line in variants.read_text(encoding='utf-8').splitlines() if not line.startswith('#')]
    return {
        'project': {field: values[variable] for field, variable in PROJECT.items()},
        'branding': {field: values[variable] for field, variable in BRANDING.items()},
        'variants': {row[0]: {'codename': values[f'codename:{row[0]}'],
                              **dict(zip(VARIANT_COLUMNS, row[1:], strict=True))} for row in rows},
    }


@pytest.mark.parametrize('name', CASES)
def test_case(name, tmp_path):
    expected = read(name, 'expected.json')
    command = read(name, 'case.json')['command']
    output = tmp_path / 'rejected.tsv'
    result = config(command, name, *(() if command == 'validate' else ('--output', str(output))))
    if 'rejected' in expected:
        assert result.returncode == 1, f'accepted: {result.stdout}'
        assert result.stderr.startswith('ERROR: ') and expected['rejected'] in result.stderr
        assert not output.exists()
    else:
        assert result.returncode == 0, result.stderr
        assert normalized(name, tmp_path) == expected


def test_corpus_is_complete():
    for name in CASES:
        assert {path.name for path in (CORPUS / name).iterdir()} == {'tunaos.toml', 'case.json', 'expected.json'}, name
        case, expected = read(name, 'case.json'), read(name, 'expected.json')
        assert set(case) == {'description', 'command'} and case['command'] in COMMANDS, name
        rejected = set(expected) == {'rejected'} and bool(expected['rejected'])
        assert rejected != name.startswith('valid-'), name
        assert rejected or set(expected) == {'project', 'branding', 'variants'}, name
    assert any(name.startswith('valid-') for name in CASES)
    assert any(not name.startswith('valid-') for name in CASES)
