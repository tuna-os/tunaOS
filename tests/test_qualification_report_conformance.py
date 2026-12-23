"""Shared qualification report v1 conformance corpus (#3475)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'tests/fixtures/qualification-report-v1'
CLI = ROOT / 'scripts/qualification-evidence.py'
SCHEMA = ROOT / 'schemas/qualification-report-v1.schema.json'
CASES = sorted(path.name for path in CORPUS.iterdir() if path.is_dir())
PARTS = {'context.json', 'events.jsonl', 'case.json', 'expected.json'}

# Fake private strings in a case's input that the tool must not repeat anywhere.
PRIVATE = {
    'bad-events-unknown-field': ('events.jsonl', ('operatorNote', 'fake-secret-do-not-copy')),
    'evidence-url-credentials': ('context.json', ('fake-user', 'fake-password')),
}


def expected_result(name):
    return json.loads((CORPUS / name / 'expected.json').read_text(encoding='utf-8'))


def run(name, tmp_path):
    directory = CORPUS / name
    output = tmp_path / 'out.json'
    result = subprocess.run(
        [sys.executable, '-I', str(CLI), 'report', '--context', str(directory / 'context.json'),
         '--events', str(directory / 'events.jsonl'), '--output', str(output)],
        capture_output=True, text=True, check=False)
    return result, output


@pytest.mark.parametrize('name', CASES)
def test_case(name, tmp_path):
    result, output = run(name, tmp_path)
    expected = expected_result(name)
    if 'rejected' in expected:
        assert result.returncode == 2, result.stdout
        assert result.stderr.startswith('ERROR: qualification evidence: ')
        assert expected['rejected'] in result.stderr
        assert list(tmp_path.iterdir()) == []
    else:
        assert result.returncode == 0, result.stderr
        report = json.loads(output.read_text(encoding='utf-8'))
        assert report == expected
        schema = json.loads(SCHEMA.read_text(encoding='utf-8'))
        Draft202012Validator(schema).validate(report)


@pytest.mark.parametrize('name', sorted(PRIVATE))
def test_private_input_is_never_repeated(name, tmp_path):
    part, strings = PRIVATE[name]
    source = (CORPUS / name / part).read_text(encoding='utf-8')
    result, output = run(name, tmp_path)
    written = output.read_text(encoding='utf-8') if output.exists() else ''
    for private in strings:
        assert private in source
        assert private not in written + result.stdout + result.stderr


def test_corpus_is_complete():
    assert CASES
    for name in CASES:
        assert {path.name for path in (CORPUS / name).iterdir()} == PARTS, name
    rejected = {name for name in CASES if 'rejected' in expected_result(name)}
    assert rejected and rejected != set(CASES)
