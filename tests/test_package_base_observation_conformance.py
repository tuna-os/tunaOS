"""Shared package base observation v1 conformance corpus (#3475).

Every case under tests/fixtures/package-base-observation-v1/ is one catalog
table, the observation that it pins and the keyring files.
bind_observation() in scripts/lib/package_catalogs.py reads them, with the case
directory as the configuration directory. Nothing is downloaded.
"""
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'tests/fixtures/package-base-observation-v1'
sys.path.insert(0, str(ROOT / 'scripts'))
from lib import package_catalogs

CASES = sorted(path.name for path in CORPUS.iterdir() if path.is_dir())
FILES = {'case.json', 'catalog.json', 'observation.json', 'expected.json'}
KEYRINGS = {'debian.pgp', 'tailscale.pgp'}


def read(name, part):
    return json.loads((CORPUS / name / part).read_text(encoding='utf-8'))


@pytest.mark.parametrize('name', CASES)
def test_case(name):
    catalog, expected = read(name, 'catalog.json'), read(name, 'expected.json')
    if 'rejected' in expected:
        with pytest.raises(package_catalogs.CatalogError) as error:
            package_catalogs.bind_observation(catalog, CORPUS / name)
        assert str(error.value) == expected['rejected']
        return
    observation, keys = package_catalogs.bind_observation(catalog, CORPUS / name)
    digests = {source: hashlib.sha256(content).hexdigest() for source, content in keys.items()}
    assert {'observation': observation, 'keyring_sha256': digests} == expected


def test_corpus_is_complete():
    assert {'valid-minimal', 'valid-configured-target'} <= set(CASES)
    for name in CASES:
        files = {path.name for path in (CORPUS / name).iterdir()}
        assert FILES | {'debian.pgp'} <= files, name
        assert files - FILES <= KEYRINGS, name
        case = read(name, 'case.json')
        assert set(case) == {'description'} and case['description'], name
        expected = read(name, 'expected.json')
        rejected = set(expected) == {'rejected'} and bool(expected['rejected'])
        assert rejected != name.startswith('valid-'), name
    assert set(CASES) - {name for name in CASES if name.startswith('valid-')}


def test_configured_target_case_is_a_complete_catalog():
    package_catalogs.validate(read('valid-configured-target', 'catalog.json'))
