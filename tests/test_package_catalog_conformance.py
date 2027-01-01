"""Shared package catalog v2 conformance corpus (#3475).

Every case under tests/fixtures/package-catalog-v2/ is one catalog table as
JSON. validate() in scripts/lib/package_catalogs.py reads it. No signed
metadata or observation file is read, and nothing is downloaded.
"""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'tests/fixtures/package-catalog-v2'
sys.path.insert(0, str(ROOT / 'scripts'))
from lib import package_catalogs  # noqa: E402
from lib.tunaos_config import tomllib  # noqa: E402  (the reviewed parser)

CASES = sorted(path.name for path in CORPUS.iterdir() if path.is_dir())
LIVE = tomllib.loads((ROOT / 'tunaos.toml').read_text(encoding='utf-8'))['package_catalogs']


def read(name, part):
    return json.loads((CORPUS / name / part).read_text(encoding='utf-8'))


def keys(catalog):
    return set(catalog), {source['id']: set(source) for source in catalog['sources']}


@pytest.mark.parametrize('name', CASES)
def test_case(name):
    catalog, expected = read(name, 'catalog.json'), read(name, 'expected.json')
    if 'rejected' in expected:
        with pytest.raises(package_catalogs.CatalogError) as error:
            package_catalogs.validate(catalog)
        assert str(error.value) == expected['rejected']
        return
    assert package_catalogs.validate(catalog) == expected


@pytest.mark.parametrize('name', sorted(LIVE))
def test_live_catalog_has_the_shape_of_the_valid_case(name):
    package_catalogs.validate(LIVE[name])
    # Source ids differ per distribution; the fields of each source role do not.
    fields, sources = keys(LIVE[name])
    case = read('valid-debian-trixie', 'catalog.json')
    by_role = {source['role']: set(source) for source in case['sources']}
    assert fields == set(case)
    assert sources == {source['id']: by_role[source['role']] for source in LIVE[name]['sources']}


def test_corpus_is_complete():
    assert 'valid-debian-trixie' in CASES
    assert LIVE
    for name in CASES:
        assert {path.name for path in (CORPUS / name).iterdir()} == {'catalog.json', 'case.json', 'expected.json'}, name
        assert set(read(name, 'case.json')) == {'description'}, name
        expected = read(name, 'expected.json')
        rejected = set(expected) == {'rejected'} and bool(expected['rejected'])
        assert rejected != name.startswith('valid-'), name
    assert set(CASES) - {name for name in CASES if name.startswith('valid-')}
