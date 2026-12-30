"""Shared installed package receipt v1 conformance corpus (#3475).

Every case under tests/fixtures/installed-package-receipt-v1/ is the bytes of
one receipt and the variant, manager and package that the qualifier expects.
verify_modified_receipt in scripts/qualify-image-packages.py reads them. The
producer, build_scripts/lib/image-packages.sh, runs with stubbed package
wrappers and must write the bytes of the matching valid case.
"""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / 'tests/fixtures/installed-package-receipt-v1'
CASES = sorted(path.name for path in CORPUS.iterdir() if path.is_dir())
VALID = [name for name in CASES if name.startswith('valid-')]
INPUTS = ('variant', 'manager', 'package')
MANAGERS = {'dnf', 'apt', 'pacman', 'zypper', 'emerge'}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


QUALIFIER = load('receipt_corpus_qualifier', 'scripts/qualify-image-packages.py')
# The harness that tests/test_image_packages.py runs the producer with.
PRODUCER = load('receipt_corpus_producer', 'tests/test_image_packages.py')


def read(name, part):
    return json.loads((CORPUS / name / part).read_text(encoding='utf-8'))


@pytest.mark.parametrize('name', CASES)
def test_case(name):
    case, expected = read(name, 'case.json'), read(name, 'expected.json')
    data = (CORPUS / name / 'receipt.tsv').read_bytes()
    arguments = (data, *(case[key] for key in INPUTS), name)
    if 'rejected' in expected:
        with pytest.raises(QUALIFIER.QualificationError) as error:
            QUALIFIER.verify_modified_receipt(*arguments)
        assert str(error.value) == f"{name}: {expected['rejected']}"
        return
    assert {'receiptSha256': QUALIFIER.verify_modified_receipt(*arguments)} == expected


@pytest.mark.parametrize('name', VALID)
def test_producer_writes_the_valid_case(name, tmp_path):
    variant, manager, package = (read(name, 'case.json')[key] for key in INPUTS)
    result, _, _ = PRODUCER.consumer(tmp_path, [f'{variant}\t{manager}\tadd\t{package}'], variant, manager)
    assert result.returncode == 0, result.stderr
    written = (tmp_path / 'root/usr/share/tunaos/image-packages.tsv').read_bytes()
    assert written == (CORPUS / name / 'receipt.tsv').read_bytes()


def test_corpus_is_complete():
    for name in CASES:
        assert {path.name for path in (CORPUS / name).iterdir()} == {'receipt.tsv', 'case.json', 'expected.json'}, name
        case, expected = read(name, 'case.json'), read(name, 'expected.json')
        assert set(case) == {'description', *INPUTS}, name
        rejected = set(expected) == {'rejected'} and bool(expected['rejected'])
        assert rejected != name.startswith('valid-'), name
        assert rejected or set(expected) == {'receiptSha256'}, name
    assert {read(name, 'case.json')['manager'] for name in VALID} == MANAGERS
    assert set(CASES) - set(VALID)
