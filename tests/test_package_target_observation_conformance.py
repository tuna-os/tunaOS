"""Shared package target observation v2 conformance corpus (#3475).

Every case under tests/fixtures/package-target-observation-v2/ is one catalog
table, the desktop profiles, a flavor and an optional overlay on the shared
synthetic checkout in base/. bind_target_configuration() in
scripts/lib/package_catalogs.py reads the composed checkout. The test reads
nothing from config/ or the real build scripts.
"""
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'tests/fixtures/package-target-observation-v2'
sys.path.insert(0, str(ROOT / 'scripts'))
from lib import package_catalogs

CASES = sorted(path.name for path in CORPUS.iterdir() if path.is_dir() and path.name != 'base')
FILES = {'case.json', 'catalog.json', 'document.json', 'expected.json'}
# The base files that are not in TARGET_CONFIGURATION_FILES.
BASE_FILES = {
    'scripts/build-image-inner.sh', 'image-versions.yaml', 'observation.json',
    'build_scripts/lib/variant-aliases.tsv', 'build_scripts/lib/image-packages.tsv',
    'system_files/etc/apt/preferences.d/synthetic',
}


def read(name, part):
    return json.loads((CORPUS / name / part).read_text(encoding='utf-8'))


def files_below(directory):
    return {path.relative_to(directory).as_posix()
            for path in directory.rglob('*') if path.is_file()}


@pytest.mark.parametrize('name', CASES)
def test_case(name, tmp_path):
    checkout = tmp_path / 'checkout'
    shutil.copytree(CORPUS / 'base', checkout)
    overlay = CORPUS / name / 'tree'
    if overlay.is_dir():
        shutil.copytree(overlay, checkout, dirs_exist_ok=True)
    arguments = (read(name, 'catalog.json'), read(name, 'document.json'), checkout,
                 read(name, 'case.json')['flavor'])
    expected = read(name, 'expected.json')
    if 'rejected' in expected:
        with pytest.raises(package_catalogs.CatalogError) as error:
            package_catalogs.bind_target_configuration(*arguments)
        assert str(error.value) == expected['rejected']
        return
    assert package_catalogs.bind_target_configuration(*arguments) == expected


def test_corpus_is_complete():
    assert {'valid-minimal', 'valid-reordered-flavors', 'valid-desktop-flavor'} <= set(CASES)
    assert files_below(CORPUS / 'base') == set(package_catalogs.TARGET_CONFIGURATION_FILES) | BASE_FILES
    for name in CASES:
        entries = {path.name for path in (CORPUS / name).iterdir()}
        assert FILES <= entries <= FILES | {'tree'}, name
        for path in files_below(CORPUS / name / 'tree'):
            # An overlay holds only files that differ from base/.
            original = CORPUS / 'base' / path
            assert not original.is_file() or original.read_bytes() != (
                CORPUS / name / 'tree' / path).read_bytes(), (name, path)
        case = read(name, 'case.json')
        assert set(case) == {'description', 'flavor'} and all(case.values()), name
        expected = read(name, 'expected.json')
        rejected = set(expected) == {'rejected'} and bool(expected['rejected'])
        assert rejected != name.startswith('valid-'), name
    assert set(CASES) - {name for name in CASES if name.startswith('valid-')}
