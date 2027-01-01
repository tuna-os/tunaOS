"""grouper:gnome on linux/amd64: the Ubuntu resolute collector, offline (#6676).

Synthetic indexes and a stub verifier; no signature or installed-image proof.
"""
import hashlib
import lzma
import sys
import zlib
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from lib import package_catalogs, signed_apt, tunaos_config  # noqa: E402
from lib.package_catalogs import CatalogError  # noqa: E402

NOW = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
COMPONENTS = ['main', 'restricted', 'universe', 'multiverse']


def _document():
    return tunaos_config.load()


def _catalog(document):
    return document['package_catalogs']['ubuntu-resolute']


def test_grouper_gnome_binds_to_the_reviewed_observations():
    document = _document()
    catalog = package_catalogs.select(document, 'ubuntu-resolute', 'grouper', 'gnome',
                                      'resolute', 'linux/amd64')
    observation, keys = package_catalogs.bind_observation(catalog, ROOT)
    package_catalogs.bind_target_configuration(catalog, document, ROOT, 'gnome')
    assert set(keys) == {'resolute', 'resolute-updates', 'resolute-backports',
                         'resolute-security', 'tailscale'}
    assert observation['base_image'] == document['variants']['grouper']['base_image']


@pytest.mark.parametrize('variant,flavor,platform', [
    ('grouper', 'base', 'linux/amd64'), ('grouper', 'kde', 'linux/amd64'),
    ('grouper', 'gnome', 'linux/arm64'), ('yellowfin', 'gnome', 'linux/amd64')])
def test_other_cells_stay_uncovered(variant, flavor, platform):
    with pytest.raises(CatalogError, match='does not cover'):
        package_catalogs.select(_document(), 'ubuntu-resolute', variant, flavor,
                                'resolute', platform)


def _acquire(catalog, suite_of=lambda source: source['suite']):
    """Run the collector over synthetic repositories holding one name per index."""
    files, envelopes = {}, {}
    for source in catalog['sources']:
        if source['role'] == 'build':
            # The reviewed bytes are pinned by hash; serve stand-ins and pin those.
            source['declaration_sha256'] = hashlib.sha256(b'declaration').hexdigest()
            source['keyring_sha256'] = hashlib.sha256(b'key').hexdigest()
            files[source['declaration_url']] = b'declaration'
            files[source['keyring_url']] = b'key'
        root = source['uri'] + 'dists/' + source['suite'] + '/'
        table = []
        build = source['id'] == 'tailscale'
        paths = (['main/binary-amd64/Packages.gz', 'main/binary-all/Packages.gz'] if build
                 else [f'{c}/binary-amd64/Packages.xz' for c in source['components']])
        for path in paths:
            name = f"{source['id']}-{path.split('/')[0]}-{path.split('/')[1][7:]}"
            text = f'Package: {name}\nArchitecture: amd64\n'.encode()
            if build:
                encoder = zlib.compressobj(wbits=31)
                data = encoder.compress(text) + encoder.flush()
                url = root + path
            else:
                data = lzma.compress(text)
                url = root + path.rsplit('/', 1)[0] + '/by-hash/SHA256/' + hashlib.sha256(data).hexdigest()
            files[url] = data
            table.append(f' {hashlib.sha256(data).hexdigest()} {len(data)} {path}')
        release = '\n'.join([
            f"Origin: {source['origin']}", f"Label: {source['label']}",
            f'Suite: {suite_of(source)}', f"Codename: {source['codename']}",
            f'Date: {format_datetime(NOW)}', 'Architectures: all amd64',
            f"Components: {' '.join(source['components'])}", 'Acquire-By-Hash: yes',
            'SHA256:', *table, '']).encode()
        files[root + 'InRelease'] = release
        if source['freshness']['mode'] == 'pinned-release':
            source['freshness']['inrelease_sha256'] = hashlib.sha256(release).hexdigest()
        envelopes[source['id']] = release
    return signed_apt.acquire_catalog(
        catalog, lambda source: b'key', NOW, fetch=lambda url, limit: files[url],
        verify=lambda envelope, keyring, source: (envelope, ['A' * 40]))


def test_every_component_of_every_ubuntu_suite_is_collected():
    results = _acquire(_catalog(_document()))
    names = set().union(*(result['names'] for result in results))
    for suite in ('resolute', 'resolute-updates', 'resolute-backports', 'resolute-security'):
        assert {f'{suite}-{component}-amd64' for component in COMPONENTS} <= names
    assert {'tailscale-main-amd64', 'tailscale-main-all'} <= names


def test_one_suite_cannot_stand_in_for_another():
    # All four Ubuntu suites share the codename; only Suite tells them apart.
    with pytest.raises(CatalogError, match='identity'):
        _acquire(_catalog(_document()), suite_of=lambda source: 'resolute')


@pytest.mark.parametrize('url', [
    'https://archive.ubuntu.com/ubuntu/dists/resolute/InRelease',
    'https://security.ubuntu.com/ubuntu/dists/resolute-security/InRelease'])
def test_ubuntu_hosts_are_reviewed(url, monkeypatch):
    class Opened(Exception):
        pass

    def build_opener(*handlers):
        raise Opened
    monkeypatch.setattr(signed_apt.urllib.request, 'build_opener', build_opener)
    with pytest.raises(Opened):
        signed_apt.fetch_https(url, 10)


def test_a_later_layer_may_only_add_rock_metadata():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'observe_package_base', ROOT / 'scripts/observe-package-base.py')
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    tool._check_later_layer_member('.rock/metadata.yaml')
    for name in ('etc/apt/sources.list.d/extra.sources', 'usr/lib/os-release', '.wh.etc',
                 '.wh..wh..opq', 'etc'):
        with pytest.raises(CatalogError, match='later layer'):
            tool._check_later_layer_member(name)


def test_a_source_added_to_the_legacy_sources_list_is_refused(tmp_path):
    import json
    import shutil
    shutil.copytree(ROOT / 'config', tmp_path / 'config')
    catalog = _catalog(_document())
    path = tmp_path / catalog['source_observation']
    observation = json.loads(path.read_text())
    line = 'deb http://example.invalid/ubuntu resolute main\n'
    observation['sources_list_text'] += line
    content = observation['sources_list_text'].encode()
    identity = {'sha256': hashlib.sha256(content).hexdigest(), 'size': len(content)}
    observation['files']['etc/apt/sources.list'] = identity
    next(m for m in observation['apt_source_members']
         if m['path'] == 'etc/apt/sources.list')['size'] = len(content)
    raw = json.dumps(observation).encode()
    path.write_bytes(raw)
    catalog['source_observation_sha256'] = hashlib.sha256(raw).hexdigest()
    with pytest.raises(CatalogError, match='unhandled apt source'):
        package_catalogs.bind_observation(catalog, tmp_path)
