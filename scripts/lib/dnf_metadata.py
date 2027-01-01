"""Offline trust primitives for dnf repository metadata (ADR 0023, #6676).

Nothing here touches the network or the user's trust database. Every function
fails closed with CatalogError on missing, malformed or mismatched input.
"""
import hashlib
import hmac
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath

from .package_catalogs import CatalogError
from .signed_apt import MAX_KEYRING, valid_signers

MAX_REPOMD = 1024 * 1024
MAX_METALINK = 1024 * 1024
MAX_PRIMARY = 256 * 1024 * 1024
SHA256 = re.compile(r'[0-9a-f]{64}')
FINGERPRINT = re.compile(r'[0-9A-F]{40}')


def _sha256(value, label):
    if not isinstance(value, str) or not SHA256.fullmatch(value):
        raise CatalogError(f'{label} must be a lowercase SHA-256')
    return value


def _bytes(data, limit, label):
    if not isinstance(data, (bytes, bytearray)) or not data or len(data) > limit:
        raise CatalogError(f'{label} must be non-empty bounded bytes')
    return bytes(data)


def _parse(data, label):
    # Metadata has no use for DTDs or entities; refuse them before parsing.
    if b'<!DOCTYPE' in data or b'<!ENTITY' in data:
        raise CatalogError(f'{label} must not declare a DTD or entity')
    try:
        return ET.fromstring(data)
    except ET.ParseError as error:
        raise CatalogError(f'{label} is not well-formed XML') from error


def _name(element):
    return element.tag.rsplit('}', 1)[-1]


def _children(element, name):
    return [child for child in element if _name(child) == name]


def verify_repomd_sha256(repomd, expected):
    """Transport trust: repomd.xml bytes equal a hash taken from a metalink."""
    data = _bytes(repomd, MAX_REPOMD, 'repomd.xml')
    accepted = {expected} if isinstance(expected, str) else set(expected)
    if not accepted:
        raise CatalogError('no accepted repomd.xml SHA-256')
    for value in accepted:
        _sha256(value, 'expected repomd.xml hash')
    actual = hashlib.sha256(data).hexdigest()
    if not any(hmac.compare_digest(actual, value) for value in accepted):
        raise CatalogError('repomd.xml does not match an accepted SHA-256')
    return actual


def verify_repomd_signature(repomd, signature, keyring, fingerprints, verifier=None):
    """Signature trust: repomd.xml.asc checked against a vendored key."""
    data = _bytes(repomd, MAX_REPOMD, 'repomd.xml')
    signature = _bytes(signature, MAX_REPOMD, 'repomd.xml.asc')
    keyring = _bytes(keyring, MAX_KEYRING, 'keyring')
    allowed = set(fingerprints or ())
    if not allowed or any(not FINGERPRINT.fullmatch(str(f)) for f in allowed):
        raise CatalogError('declare full 40-hex uppercase primary fingerprints')
    executable = verifier or shutil.which('gpg')
    if not executable:
        raise CatalogError('GnuPG is required for signed acquisition; install it explicitly')
    with tempfile.TemporaryDirectory(prefix='tuna-dnf-verify-') as directory:
        root = Path(directory)
        (root/'repomd.xml').write_bytes(data)
        (root/'repomd.xml.asc').write_bytes(signature)
        (root/'keys.pgp').write_bytes(keyring)
        command = [executable, '--no-options', '--batch', '--no-tty', '--homedir', str(root),
                   '--no-default-keyring', '--keyring', str(root/'keys.pgp'),
                   '--no-auto-key-retrieve', '--no-auto-key-import', '--status-fd', '1',
                   '--verify', str(root/'repomd.xml.asc'), str(root/'repomd.xml')]
        try:
            result = subprocess.run(command, capture_output=True, timeout=30, check=False)
        except (OSError, subprocess.SubprocessError) as error:
            raise CatalogError('native signature verification failed to run') from error
        try:
            status = result.stdout.decode('ascii')
        except UnicodeDecodeError as error:
            raise CatalogError('unexpected signature-verifier status') from error
        signers = valid_signers(status, allowed)
        if result.returncode != 0:
            raise CatalogError('signature verification failed')
        return signers


def primary_entry(repomd):
    """Return the location, size and SHA-256 that repomd.xml declares for primary."""
    root = _parse(_bytes(repomd, MAX_REPOMD, 'repomd.xml'), 'repomd.xml')
    if _name(root) != 'repomd':
        raise CatalogError('repomd.xml has no repomd root')
    entries = [d for d in _children(root, 'data') if d.get('type') == 'primary']
    if len(entries) != 1:
        raise CatalogError('repomd.xml must declare exactly one primary index')
    entry = entries[0]
    checksums = _children(entry, 'checksum')
    locations = _children(entry, 'location')
    sizes = _children(entry, 'size')
    if len(checksums) != 1 or len(locations) != 1 or len(sizes) != 1:
        raise CatalogError('primary entry needs one checksum, location and size')
    if checksums[0].get('type') != 'sha256':
        raise CatalogError('primary checksum must be SHA-256')
    href = locations[0].get('href') or ''
    path = PurePosixPath(href)
    if (path.is_absolute() or '\\' in href or any(c.isspace() for c in href)
            or len(path.parts) < 2 or path.parts[0] != 'repodata'
            or any(part in {'', '.', '..'} for part in path.parts) or '//' in href):
        raise CatalogError('primary location must be a relative path under repodata/')
    size_text = (sizes[0].text or '').strip()
    if not size_text.isascii() or not size_text.isdecimal() or not 0 < int(size_text) <= MAX_PRIMARY:
        raise CatalogError('primary size is missing or out of bounds')
    return {'location': href, 'size': int(size_text),
            'sha256': _sha256((checksums[0].text or '').strip(), 'primary checksum')}


def verify_primary(data, entry):
    """Check the primary index bytes against the entry read from repomd.xml."""
    if not isinstance(data, (bytes, bytearray)) or len(data) != entry['size']:
        raise CatalogError('primary index size does not match repomd.xml')
    if not hmac.compare_digest(hashlib.sha256(data).hexdigest(), entry['sha256']):
        raise CatalogError('primary index does not match repomd.xml SHA-256')
    return bytes(data)


def metalink_repomd_hashes(metalink):
    """Read the accepted repomd.xml SHA-256 values from a metalink document."""
    root = _parse(_bytes(metalink, MAX_METALINK, 'metalink'), 'metalink')
    if _name(root) != 'metalink':
        raise CatalogError('metalink has no metalink root')
    hashes = set()
    for container in _children(root, 'files'):
        for file in _children(container, 'file'):
            if file.get('name') != 'repomd.xml':
                continue
            for verification in _children(file, 'verification'):
                for item in _children(verification, 'hash'):
                    if item.get('type') == 'sha256':
                        hashes.add(_sha256((item.text or '').strip().lower(), 'metalink hash'))
    if not hashes:
        raise CatalogError('metalink names no repomd.xml SHA-256')
    return sorted(hashes)
