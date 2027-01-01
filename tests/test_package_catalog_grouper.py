"""grouper:gnome on linux/amd64: the Ubuntu resolute collector, offline (#6676).

Synthetic indexes and a stub verifier; no signature or installed-image proof.
"""
import copy
import hashlib
import json
import lzma
import shutil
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


def _bind_tampered(tmp_path, change):
    """Bind an edited observation whose file identities and hash pin agree with it."""
    shutil.copytree(ROOT / 'config', tmp_path / 'config')
    catalog = _catalog(_document())
    path = tmp_path / catalog['source_observation']
    observation = json.loads(path.read_text())
    change(observation)
    for member_path, field in (('etc/apt/sources.list', 'sources_list_text'),
                               ('etc/apt/sources.list.d/ubuntu.sources', 'source_text')):
        if not isinstance(observation[field], str):
            continue
        content = observation[field].encode()
        observation['files'][member_path] = {'sha256': hashlib.sha256(content).hexdigest(),
                                             'size': len(content)}
        for member in observation['apt_source_members'] or []:
            if isinstance(member, dict) and member['path'] == member_path:
                member['size'] = len(content)
    raw = json.dumps(observation).encode()
    path.write_bytes(raw)
    catalog['source_observation_sha256'] = hashlib.sha256(raw).hexdigest()
    package_catalogs.bind_observation(catalog, tmp_path)


def _edit_source_text(old, new):
    def change(observation):
        assert old in observation['source_text']
        observation['source_text'] = observation['source_text'].replace(old, new, 1)
    return change


@pytest.mark.parametrize('change,message', [
    (lambda o: o.update(sources_list_text=o['sources_list_text']
                        + 'deb http://example.invalid/ubuntu resolute main\n'), 'unhandled apt source'),
    (lambda o: o.update(sources_list_text=None), 'unhandled apt source'),
    (lambda o: o.update(apt_source_members=o['apt_source_members'][1:]), 'unhandled apt source'),
    (lambda o: o.update(apt_source_members=None), 'unhandled apt source'),
    (lambda o: o['apt_source_members'].append('extra'), 'unhandled apt source'),
    (_edit_source_text('main universe restricted multiverse', 'main'), 'source/keyring'),
    (_edit_source_text('ubuntu-archive-keyring.gpg', 'other.gpg'), 'source/keyring'),
    (_edit_source_text('http://archive.ubuntu.com', 'http://example.invalid'), 'observed URI'),
])
def test_unreviewed_observed_sources_are_refused(tmp_path, change, message):
    with pytest.raises(CatalogError, match=message):
        _bind_tampered(tmp_path, change)


def _source(catalog, name):
    return next(source for source in catalog['sources'] if source['id'] == name)


@pytest.mark.parametrize('change,message', [
    (lambda c: c.update(observed_base_image='docker.io/library/debian:trixie@sha256:' + 'a' * 64),
     'base image'),
    (lambda c: _source(c, 'resolute-updates').update(components=['main']), 'identity'),
    (lambda c: _source(c, 'resolute-security').update(uri='https://archive.ubuntu.com/ubuntu/'),
     'source URI'),
    (lambda c: _source(c, 'resolute-updates')['freshness'].update(mode='signed-valid-until'),
     'bounded signed freshness'),
    (lambda c: _source(c, 'tailscale').update(
        keyring_url='https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg'), 'Tailscale'),
])
def test_catalog_must_match_the_reviewed_ubuntu_target(change, message):
    catalog = copy.deepcopy(_catalog(_document()))
    package_catalogs.validate(catalog)
    change(catalog)
    with pytest.raises(CatalogError, match=message):
        package_catalogs.validate(catalog)


def test_a_component_the_signed_release_does_not_declare_is_refused():
    catalog = _catalog(_document())
    source = _source(catalog, 'resolute-updates')
    release = {'Origin': 'Ubuntu', 'Label': 'Ubuntu', 'Codename': 'resolute',
               'Suite': 'resolute-updates', 'Architectures': 'amd64', 'Components': 'main'}
    with pytest.raises(CatalogError, match='does not declare'):
        package_catalogs.index_specs(source, release, architecture='amd64', component='universe')


def _with_apt_entry(profile, field, condition):
    document = copy.deepcopy(_document())
    base = document['desktops']['gnome']['packages']['apt']
    target = document['desktops'].setdefault(profile, {'packages': {'apt': copy.deepcopy(base)}})
    target['packages']['apt'].setdefault(field, []).append({'condition': condition})
    return document


@pytest.mark.parametrize('field', ['repos', 'ppa'])
@pytest.mark.parametrize('condition', ['', 'ubuntu'])
def test_an_ubuntu_desktop_repository_is_not_covered(field, condition):
    document = _with_apt_entry('gnome', field, condition)
    with pytest.raises(CatalogError, match='desktop repositories'):
        package_catalogs.bind_target_configuration(_catalog(document), document, ROOT, 'gnome')


@pytest.mark.parametrize('profile,field,condition', [
    ('gnome', 'repos', 'ubuntu-noble'), ('gnome', 'ppa', 'debian-trixie'),
    ('gnome-debian', 'repos', '')])  # the Debian override does not apply to Ubuntu
def test_a_repository_for_another_target_does_not_block_ubuntu(profile, field, condition):
    document = _with_apt_entry(profile, field, condition)
    package_catalogs.bind_target_configuration(_catalog(document), document, ROOT, 'gnome')


def test_refresh_measures_the_ubuntu_build_files():
    raw, changed = package_catalogs.refresh_target_observation(_catalog(_document()), ROOT, NOW)
    assert changed == []
    files = json.loads(raw)['configuration_files']
    assert {'Containerfile.ubuntu', 'build_scripts/ubuntu-kernel.sh'} <= set(files)
    assert 'Containerfile.debian' not in files
