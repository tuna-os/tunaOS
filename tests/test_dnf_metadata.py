"""Offline dnf metadata trust primitives (ADR 0023, #6676). No network."""
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from lib import dnf_metadata  # noqa: E402
from lib.package_catalogs import CatalogError  # noqa: E402

PRIMARY = b'<metadata packages="0"/>'
PRIMARY_SHA = hashlib.sha256(PRIMARY).hexdigest()


def repomd(href='repodata/abc-primary.xml', checksum=PRIMARY_SHA, size=len(PRIMARY),
           kind='sha256'):
    return (f'<repomd xmlns="http://linux.duke.edu/metadata/repo"><data type="primary">'
            f'<checksum type="{kind}">{checksum}</checksum><location href="{href}"/>'
            f'<size>{size}</size></data><data type="filelists"><location href="repodata/f.xml"/>'
            f'</data></repomd>').encode()


def test_repomd_sha256_accepts_only_a_listed_hash():
    data = repomd()
    digest = hashlib.sha256(data).hexdigest()
    assert dnf_metadata.verify_repomd_sha256(data, [digest, 'f' * 64]) == digest
    with pytest.raises(CatalogError):
        dnf_metadata.verify_repomd_sha256(data + b' ', [digest])
    for bad in ([], [digest.upper()], ['abc'], b''):
        with pytest.raises(CatalogError):
            dnf_metadata.verify_repomd_sha256(data, bad)
    with pytest.raises(CatalogError):
        dnf_metadata.verify_repomd_sha256(b'', [digest])


def test_primary_entry_and_bytes():
    entry = dnf_metadata.primary_entry(repomd())
    assert entry == {'location': 'repodata/abc-primary.xml', 'size': len(PRIMARY),
                     'sha256': PRIMARY_SHA}
    assert dnf_metadata.verify_primary(PRIMARY, entry) == PRIMARY
    with pytest.raises(CatalogError):
        dnf_metadata.verify_primary(PRIMARY + b'x', entry)
    with pytest.raises(CatalogError):
        dnf_metadata.verify_primary(b'x' * len(PRIMARY), entry)


@pytest.mark.parametrize('document', [
    b'<repomd><data type="filelists"/></repomd>',
    b'<repomd',
    b'<other/>',
    b'<!DOCTYPE repomd [<!ENTITY a "b">]><repomd/>',
    repomd(href='../primary.xml'),
    repomd(href='/etc/passwd'),
    repomd(href='repodata/../x.xml'),
    repomd(href='other/primary.xml'),
    repomd(checksum='zz'),
    repomd(kind='sha1'),
    repomd(size='0'),
    repomd(size='12x'),
    repomd(size=10**12),
    repomd() .replace(b'</repomd>', b'<data type="primary"/></repomd>'),
])
def test_primary_entry_fails_closed(document):
    with pytest.raises(CatalogError):
        dnf_metadata.primary_entry(document)


METALINK = b'''<metalink xmlns="http://www.metalinker.org/"><files>
<file name="repomd.xml"><verification><hash type="md5">x</hash>
<hash type="sha256">%s</hash><hash type="sha256">%s</hash></verification></file>
<file name="other.xml"><verification><hash type="sha256">%s</hash></verification></file>
</files></metalink>''' % (b'a' * 64, b'b' * 64, b'c' * 64)


def test_metalink_hashes_are_those_of_repomd_only():
    assert dnf_metadata.metalink_repomd_hashes(METALINK) == ['a' * 64, 'b' * 64]


@pytest.mark.parametrize('document', [
    b'', b'<metalink', b'<x/>', b'<metalink><files/></metalink>',
    b'<metalink><files><file name="repomd.xml"><verification><hash type="sha256">nope'
    b'</hash></verification></file></files></metalink>',
    b'<!DOCTYPE m [<!ENTITY a "b">]><metalink/>',
])
def test_metalink_fails_closed(document):
    with pytest.raises(CatalogError):
        dnf_metadata.metalink_repomd_hashes(document)


@pytest.fixture(scope='module')
def signing(tmp_path_factory):
    if not shutil.which('gpg'):
        pytest.skip('GnuPG is not installed')
    home = tmp_path_factory.mktemp('gnupg')
    home.chmod(0o700)

    def gpg(*args, stdin=None):
        return subprocess.run(['gpg', '--homedir', str(home), '--batch', '--no-tty', *args],
                              input=stdin, capture_output=True, check=True).stdout

    def key(uid):
        gpg('--passphrase', '', '--pinentry-mode', 'loopback', '--quick-generate-key', uid,
            'rsa2048', 'sign', 'never')
        listing = gpg('--with-colons', '--fingerprint', uid).decode().splitlines()
        return next(line.split(':')[9] for line in listing if line.startswith('fpr:'))

    good, other = key('good@example.invalid'), key('other@example.invalid')
    data = repomd()
    (home/'repomd.xml').write_bytes(data)
    signature = gpg('--armor', '--detach-sign', '-u', good, '--output', '-', str(home/'repomd.xml'))
    return {'data': data, 'signature': signature, 'good': good, 'other': other,
            'ring': gpg('--export', good), 'other_ring': gpg('--export', other)}


def test_signature_accepts_the_declared_key(signing):
    assert dnf_metadata.verify_repomd_signature(
        signing['data'], signing['signature'], signing['ring'], [signing['good']]) == [signing['good']]


def test_signature_fails_closed(signing):
    data, sig, ring, good = signing['data'], signing['signature'], signing['ring'], signing['good']
    cases = [
        (data + b' ', sig, ring, [good]),
        (data, sig, ring, [signing['other']]),
        (data, sig, ring, [good[:16]]),
        (data, sig, ring, []),
        (data, sig, signing['other_ring'], [good]),
        (data, b'not a signature', ring, [good]),
        (data, b'', ring, [good]),
        (data, sig, b'', [good]),
    ]
    for case in cases:
        with pytest.raises(CatalogError):
            dnf_metadata.verify_repomd_signature(*case)
