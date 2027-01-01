"""Shared package index receipt v1 conformance corpus (#3475).

Every case under tests/fixtures/package-index-receipt-v1/ is one receipt and,
where the case reaches it, the native index bytes that the receipt names.
load_index() in scripts/lib/package_authoring.py reads them. The clock comes
from the case, and nothing is downloaded.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'tests/fixtures/package-index-receipt-v1'
sys.path.insert(0, str(ROOT / 'scripts'))
from lib import package_authoring

CASES = sorted(path.name for path in CORPUS.iterdir() if path.is_dir())
INDEXES = {'Packages', 'primary.xml'}


def read(name, part):
    return json.loads((CORPUS / name / part).read_text(encoding='utf-8'))


@pytest.mark.parametrize('name', CASES)
def test_case(name):
    case, expected = read(name, 'case.json'), read(name, 'expected.json')
    path = CORPUS / name / 'receipt.json'
    now = datetime.fromisoformat(case['now'])
    if 'rejected' in expected:
        with pytest.raises(package_authoring.AuthoringError) as error:
            package_authoring.load_index(path, case['family'], now=now)
        assert str(error.value).replace(str(path), '<receipt>') == expected['rejected']
        return
    names, receipt = package_authoring.load_index(path, case['family'], now=now)
    assert {'names': sorted(names), 'receipt': receipt} == expected


def test_corpus_is_complete():
    assert {'valid-apt', 'valid-fedora'} <= set(CASES)
    for name in CASES:
        files = {path.name for path in (CORPUS / name).iterdir()}
        assert {'case.json', 'receipt.json', 'expected.json'} <= files, name
        assert files - {'case.json', 'receipt.json', 'expected.json'} <= INDEXES, name
        case = read(name, 'case.json')
        assert set(case) == {'description', 'family', 'now'}, name
        assert datetime.fromisoformat(case['now']).tzinfo, name
        expected = read(name, 'expected.json')
        rejected = set(expected) == {'rejected'} and bool(expected['rejected'])
        assert rejected != name.startswith('valid-'), name
    assert set(CASES) - {name for name in CASES if name.startswith('valid-')}
