"""Shared qualification report v1 conformance corpus (#3475)."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'tests/fixtures/qualification-report-v1'
CLI = ROOT / 'scripts/qualification-evidence.py'
CASES = sorted(path.name for path in CORPUS.iterdir() if path.is_dir())


def run(name, tmp_path):
    directory = CORPUS / name
    output = tmp_path / 'out.json'
    result = subprocess.run(
        [sys.executable, '-I', str(CLI), 'report', '--context', str(directory / 'context.json'),
         '--events', str(directory / 'events.ndjson'), '--output', str(output)],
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
        for part in ('context.json', 'events.ndjson', 'case.json', 'expected.json'):
            assert (directory / part).is_file(), f'{name}/{part}'
    assert any(n.startswith('context-') for n in CASES) and any(not n.startswith('context-') for n in CASES)


def test_diagnostic_cases_never_pass_and_never_echo_the_bad_line():
    diagnostics = [name for name in CASES if name.endswith('-diagnostic')]
    assert diagnostics
    for name in diagnostics:
        expected = json.loads((CORPUS / name / 'expected.json').read_text(encoding='utf-8'))
        assert expected['releasePass'] is False, name
        assert expected['assertions'][-1]['name'] == 'diagnostics', name
        assert expected['assertions'][-1]['status'] == 'failed', name
    bad = (CORPUS / 'malformed-line-diagnostic/events.ndjson').read_text(encoding='utf-8')
    assert 'hunter2' in bad
    for name in diagnostics:
        assert 'hunter2' not in (CORPUS / name / 'expected.json').read_text(encoding='utf-8')
