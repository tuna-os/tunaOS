"""Shared qualification evidence v1 conformance corpus (#3475)."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'tests/fixtures/qualification-evidence-v1'
CLI = ROOT / 'scripts/qualification-evidence.py'
CASES = sorted(path.name for path in CORPUS.iterdir() if path.is_dir())


def run(name, tmp_path):
    directory = CORPUS / name
    output = tmp_path / 'out.json'
    result = subprocess.run(
        [sys.executable, '-I', str(CLI), 'verify-reuse', '--producer', str(directory / 'producer.json'),
         '--current', str(directory / 'current.json'), '--output', str(output)],
        capture_output=True, text=True, check=False)
    return directory, result, output


@pytest.mark.parametrize('name', CASES)
def test_case(name, tmp_path):
    directory, result, output = run(name, tmp_path)
    expected = json.loads((directory / 'expected.json').read_text(encoding='utf-8'))
    if 'rejected' in expected:
        assert result.returncode == 2, result.stdout
        assert result.stderr.startswith('ERROR: qualification evidence: ')
        assert expected['rejected'] in result.stderr
        assert not output.exists()
    else:
        assert result.returncode == 0, result.stderr
        assert json.loads(output.read_text(encoding='utf-8')) == expected


def test_corpus_is_complete():
    assert CASES
    for name in CASES:
        directory = CORPUS / name
        for part in ('producer.json', 'current.json', 'case.json', 'expected.json'):
            assert (directory / part).is_file(), f'{name}/{part}'
    assert any(n.startswith('valid-') for n in CASES) and any(not n.startswith('valid-') for n in CASES)
