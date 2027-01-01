"""Trusted configured-target package catalog schema and observation binding."""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import PurePosixPath
import os
import re
from urllib.parse import urlsplit


class CatalogError(ValueError):
    pass


def exact(value, fields, where):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise CatalogError(f'{where}: unknown or missing fields')


def unique_strings(value, where):
    if (not isinstance(value, list) or not value
            or any(not isinstance(x, str) or not x or x.strip() != x for x in value)
            or len(set(value)) != len(value)):
        raise CatalogError(f'{where}: expected distinct nonempty strings')


def relative_path(value):
    if (not isinstance(value, str) or not value or '\\' in value
            or any(ord(c) < 32 for c in value)
            or PurePosixPath(value).is_absolute()
            or any(x in ('', '.', '..') for x in value.split('/'))):
        raise CatalogError('expected safe repository-relative path')


def digest(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value):
        raise CatalogError('expected SHA-256')


def _source(role, suite, origin, label, codename, components, host, path, freshness):
    return dict(role=role, suite=suite, origin=origin, label=label, codename=codename,
                components=components, host=host, path=path, freshness=freshness)


def _debian(suite, mode):
    security = suite == 'trixie-security'
    return _source('base', suite, 'Debian', 'Debian-Security' if security else 'Debian', suite,
                   ['main'], 'deb.debian.org', '/debian-security/' if security else '/debian/', mode)


def _ubuntu(suite, host, mode):
    return _source('base', suite, 'Ubuntu', 'Ubuntu', 'resolute',
                   ['main', 'restricted', 'universe', 'multiverse'], host, '/ubuntu/', mode)


def _tailscale(os_id, suite):
    url = f'https://pkgs.tailscale.com/stable/{os_id}/{suite}'
    return dict(_source('build', suite, 'Tailscale', 'Tailscale', suite, ['main'],
                        'pkgs.tailscale.com', f'/stable/{os_id}/', 'signed-date'),
                declaration_url=url + '.tailscale-keyring.list',
                keyring_url=url + '.noarmor.gpg')


# The reviewed targets. `flavors` is the exact covered set; everything else fails
# closed. A catalog must name exactly these sources with these identities.
TARGETS = {
    ('debian', 'trixie'): dict(
        flavors={'base', 'kde', 'xfce'},
        containerfile='Containerfile.debian',
        extra_configuration_files=(),
        source_path='etc/apt/sources.list.d/debian.sources',
        comment_only_path=None,
        key_path='usr/share/keyrings/debian-archive-keyring.pgp',
        observed_uris=('http://deb.debian.org/debian', 'http://deb.debian.org/debian-security'),
        desktop_suffix='-debian',
        conditions=('', 'debian-trixie'),
        sources={
            'trixie': _debian('trixie', 'pinned-release'),
            'trixie-updates': _debian('trixie-updates', 'signed-valid-until'),
            'trixie-security': _debian('trixie-security', 'signed-valid-until'),
            'tailscale': _tailscale('debian', 'trixie'),
        }),
    # Ubuntu publishes no Valid-Until, so the moving suites use the signed Date.
    ('ubuntu', 'resolute'): dict(
        flavors={'gnome'},
        containerfile='Containerfile.ubuntu',
        # Adds the Asahi PPA on arm64; amd64 takes no source from it.
        extra_configuration_files=('build_scripts/ubuntu-kernel.sh',),
        source_path='etc/apt/sources.list.d/ubuntu.sources',
        comment_only_path='etc/apt/sources.list',
        key_path='usr/share/keyrings/ubuntu-archive-keyring.gpg',
        observed_uris=('http://archive.ubuntu.com/ubuntu/', 'http://security.ubuntu.com/ubuntu/'),
        desktop_suffix='',
        conditions=('', 'ubuntu'),
        sources={
            'resolute': _ubuntu('resolute', 'archive.ubuntu.com', 'pinned-release'),
            'resolute-updates': _ubuntu('resolute-updates', 'archive.ubuntu.com', 'signed-date'),
            'resolute-backports': _ubuntu('resolute-backports', 'archive.ubuntu.com', 'signed-date'),
            'resolute-security': _ubuntu('resolute-security', 'security.ubuntu.com', 'signed-date'),
            # build_scripts/20-packages.sh adds the noble repository on every Ubuntu.
            'tailscale': _tailscale('ubuntu', 'noble'),
        }),
}


def validate(catalog):
    exact(catalog, ('schema_version', 'coverage', 'variant', 'family', 'os_id', 'release',
                   'platforms', 'flavors', 'observed_base_image', 'source_observation',
                   'source_observation_sha256', 'target_observation',
                   'target_observation_sha256', 'sources'), 'catalog')
    if catalog['coverage'] != 'configured-target':
        raise CatalogError('only complete configured-target repository coverage is supported')
    if not isinstance(catalog['variant'], str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]*', catalog['variant']):
        raise CatalogError('invalid catalog variant')
    if type(catalog['schema_version']) is not int or catalog['schema_version'] != 2:
        raise CatalogError('unsupported catalog schema version')
    target = TARGETS.get((catalog['os_id'], catalog['release']))
    if catalog['family'] != 'apt' or target is None:
        raise CatalogError('unsupported family/release; never omit this target')
    if catalog['platforms'] != ['linux/amd64']:
        raise CatalogError('apt collector supports linux/amd64 only')
    unique_strings(catalog['flavors'], 'catalog.flavors')
    if set(catalog['flavors']) != target['flavors']:
        raise CatalogError('catalog must name the complete reviewed flavor set')
    image = rf"docker\.io/library/{catalog['os_id']}:{catalog['release']}@sha256:[0-9a-f]{{64}}"
    if not isinstance(catalog['observed_base_image'], str) or not re.fullmatch(
            image, catalog['observed_base_image']):
        raise CatalogError('expected immutable supported base image observation')
    for field in ('source_observation', 'target_observation'):
        relative_path(catalog[field])
    for field in ('source_observation_sha256', 'target_observation_sha256'):
        digest(catalog[field])
    sources = catalog['sources']
    if not isinstance(sources, list) or not sources:
        raise CatalogError('missing sources')
    ids = set()
    expected = set(target['sources'])
    for source in sources:
        if not isinstance(source, dict):
            raise CatalogError('source: expected table')
        common = ('id', 'role', 'uri', 'suite', 'origin', 'label', 'codename',
                  'components', 'keyring', 'keyring_sha256', 'primary_fingerprints',
                  'freshness', 'clock_skew_seconds')
        fields = common + (('declaration_url', 'declaration_sha256', 'keyring_url')
                           if source.get('id') == 'tailscale' else ())
        exact(source, fields, 'source')
        name = source['id']
        if not isinstance(name, str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]*', name) or name in ids:
            raise CatalogError('invalid or duplicate source id')
        ids.add(name)
        reviewed = target['sources'].get(name)
        if reviewed is None:
            raise CatalogError('unsupported package source; adapter review required')
        identity = ('role', 'suite', 'origin', 'label', 'codename', 'components')
        if any(source[key] != reviewed[key] for key in identity):
            raise CatalogError(f"unsupported {reviewed['origin']} archive identity/components")
        if name == 'tailscale':
            if any(source[key] != reviewed[key] for key in ('declaration_url', 'keyring_url')):
                raise CatalogError('Tailscale build source differs from reviewed configuration')
            digest(source['declaration_sha256'])
        uri = source['uri']
        if not isinstance(uri, str):
            raise CatalogError('expected HTTPS source')
        parsed = urlsplit(uri)
        if (parsed.scheme != 'https' or parsed.netloc != reviewed['host']
                or parsed.path != reviewed['path'] or parsed.query or parsed.fragment):
            raise CatalogError('unsupported source URI; requires adapter review')
        relative_path(source['keyring'])
        digest(source['keyring_sha256'])
        unique_strings(source['primary_fingerprints'], 'fingerprints')
        if any(not re.fullmatch(r'[0-9A-F]{40}', x) for x in source['primary_fingerprints']):
            raise CatalogError('expected full primary fingerprint')
        freshness = source['freshness']
        if reviewed['freshness'] == 'pinned-release':
            exact(freshness, ('mode', 'inrelease_sha256'), 'base freshness')
            if freshness['mode'] != 'pinned-release':
                raise CatalogError('base metadata requires explicit signed-envelope pin')
            digest(freshness['inrelease_sha256'])
        else:
            exact(freshness, ('mode', 'max_age_seconds'), 'dynamic freshness')
            age = freshness['max_age_seconds']
            if (freshness['mode'] != reviewed['freshness'] or type(age) is not int
                    or not 0 < age <= 604800):
                raise CatalogError('dynamic metadata requires bounded signed freshness')
        skew = source['clock_skew_seconds']
        if type(skew) is not int or not 0 <= skew <= 10:
            raise CatalogError('invalid clock-skew bound')
    if ids != expected:
        missing = ', '.join(sorted(expected - ids)) or 'none'
        unexpected = ', '.join(sorted(ids - expected)) or 'none'
        raise CatalogError(
            'configured target source set differs from the exact reviewed set; '
            f'missing source ids: {missing}; unexpected source ids: {unexpected}')
    return catalog


def signed_timestamp(fields, name='Date'):
    try:
        value = parsedate_to_datetime(fields[name])
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise CatalogError(f'invalid signed {name}') from exc
    if value.tzinfo is None:
        raise CatalogError(f'signed {name} needs timezone')
    return value.astimezone(timezone.utc)


def check_authenticated_dates(source, fields, now, envelope_sha256):
    """Only call after signature verification; this function does not authenticate."""
    if now.tzinfo is None:
        raise CatalogError('clock must include timezone')
    issued = signed_timestamp(fields)
    if issued > now + timedelta(seconds=source['clock_skew_seconds']):
        raise CatalogError('signed Date exceeds future clock-skew bound')
    freshness = source['freshness']
    if freshness['mode'] == 'pinned-release':
        if envelope_sha256 != freshness['inrelease_sha256']:
            raise CatalogError('base metadata changed; explicit observation refresh required')
        expiry = None
    else:
        try:
            expiry = issued + timedelta(seconds=freshness['max_age_seconds'])
        except OverflowError as exc:
            raise CatalogError('signed Date exceeds supported range') from exc
    if 'Valid-Until' in fields:
        validity = signed_timestamp(fields, 'Valid-Until')
        if validity < issued:
            raise CatalogError('Valid-Until precedes Date')
        expiry = validity if expiry is None else min(expiry, validity)
    elif freshness['mode'] == 'signed-valid-until':
        raise CatalogError('missing signed Valid-Until')
    if expiry is not None and now >= expiry:
        raise CatalogError('signed metadata expired')
    return expiry


def index_path(source, release, *, architecture, component):
    """First native index path, after signature verification and identity checks."""
    return index_specs(source, release, architecture=architecture, component=component)[0]['path']


def index_specs(source, release, *, architecture, component):
    if architecture != 'amd64' or component not in source['components']:
        raise CatalogError('unsupported architecture/component')
    # deb.debian.org/debian-security declares `Components: updates/main ...` while its
    # index paths stay under `main/`; the configured component names the path namespace.
    native_component = 'updates/main' if source['id'] == 'trixie-security' else component
    if (release.get('Origin') != source['origin']
            or release.get('Codename') != source['codename']
            or release.get('Label') != source['label']
            # Ubuntu's suites share one codename; Suite tells them apart.
            or (source['origin'] == 'Ubuntu' and release.get('Suite') != source['suite'])):
        raise CatalogError('signed archive identity mismatch')
    if (architecture not in release.get('Architectures', '').split()
            or native_component not in release.get('Components', '').split()):
        raise CatalogError('signed archive does not declare selected architecture/component')
    if source['id'] == 'tailscale':
        return [
            {'path': 'main/binary-amd64/Packages.gz', 'compression': 'gzip', 'by_hash': False},
            {'path': 'main/binary-all/Packages.gz', 'compression': 'gzip', 'by_hash': False},
        ]
    return [{'path': f'{component}/binary-amd64/Packages.xz', 'compression': 'xz', 'by_hash': True}]


def validate_document(document):
    catalogs = document.get('package_catalogs', {})
    if not isinstance(catalogs, dict):
        raise CatalogError('package_catalogs: expected table')
    for name, catalog in catalogs.items():
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]*', name):
            raise CatalogError('invalid catalog id')
        validate(catalog)
        if catalog['variant'] not in document['variants']:
            raise CatalogError(f"{name}: catalog refers to unknown variant {catalog['variant']!r}; remove this table when you remove that variant")
    # No file, network, current-time or stale-observation check on the build path.


def select(document, catalog_id, variant, flavor, release, platform):
    catalogs = document.get('package_catalogs', {})
    if catalog_id not in catalogs:
        raise CatalogError('catalog unavailable; no target is silently omitted')
    catalog = validate(catalogs[catalog_id])
    if (variant != catalog['variant'] or flavor not in catalog['flavors']
            or release != catalog['release'] or platform not in catalog['platforms']):
        raise CatalogError('catalog does not cover the explicit variant/flavor/release/platform')
    entry = document['variants'].get(variant)
    if entry is None or entry['base_image'] != catalog['observed_base_image']:
        raise CatalogError('base image changed; refresh the reviewed source observation before lookup')
    selected = next((item for item in entry['flavors'] if item['id'] == flavor), None)
    if selected is None or not selected.get('build_image', False):
        raise CatalogError('flavor is not an enabled image target')
    if platform not in selected.get('platforms', entry['platforms']):
        raise CatalogError('platform is not declared for this flavor')
    return catalog


def _json(data):
    import json
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise CatalogError('duplicate observation JSON key')
            result[key] = value
        return result
    try:
        return json.loads(data, object_pairs_hook=pairs)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise CatalogError('invalid observation JSON') from exc


def _public_file(root, relative, limit=1024 * 1024):
    import os
    import stat
    from pathlib import Path
    relative_path(relative)
    root = Path(root).resolve()
    candidate = root
    for part in relative.split('/'):
        candidate = candidate / part
        if candidate.is_symlink():
            raise CatalogError('trust/observation paths must not contain symlinks')
    descriptor = os.open(candidate, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(descriptor, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise CatalogError('trust/observation input must be a regular file')
        result = stream.read(limit + 1)
    if len(result) > limit:
        raise CatalogError('trust/observation input exceeds size bound')
    return result


def _native_sources(text, target):
    """Only the observed deb822 subset; unknown syntax fails closed."""
    base = next(s for s in target['sources'].values() if s['role'] == 'base')
    components = sorted(base['components'])
    signed_by = '/' + target['key_path']
    records = []
    for paragraph in text.strip().split('\n\n'):
        record = {}
        for line in paragraph.splitlines():
            if line.startswith('#'):
                continue
            key, separator, value = line.partition(':')
            if not separator or key in record:
                raise CatalogError('unsupported observed source syntax')
            record[key] = value.strip()
        if not record and paragraph.startswith('#'):
            continue  # A comment-only paragraph declares nothing.
        exact(record, ('Types', 'URIs', 'Suites', 'Components', 'Signed-By'), 'observed source')
        if (record['Types'] != 'deb' or sorted(record['Components'].split()) != components
                or record['Signed-By'] != signed_by):
            raise CatalogError('unsupported observed source/keyring declaration')
        uri = record['URIs']
        if uri not in target['observed_uris']:
            raise CatalogError('unsupported observed URI')
        for suite in record['Suites'].split():
            item = ('https://' + uri[len('http://'):].rstrip('/') + '/', suite, tuple(components))
            if item in records:
                raise CatalogError('duplicate observed source')
            records.append(item)
    return records


def bind_observation(catalog, config_directory):
    """Verify reviewed source observation and trust pins, not a fresh OCI pull.

    The configuration/parent directory is trusted, as for the offline editor.
    Hash pins bind reviewed extracted-file claims; they are not signatures on the
    observation. Native metadata signatures are independently checked afterward.
    """
    import hashlib
    raw = _public_file(config_directory, catalog['source_observation'])
    if hashlib.sha256(raw).hexdigest() != catalog['source_observation_sha256']:
        raise CatalogError('source observation differs from reviewed pin')
    observation = _json(raw)
    os_id, release = _target(catalog)
    target = TARGETS[(os_id, release)]
    comment_only = target['comment_only_path']
    required = ('schema_version', 'base_image', 'platform', 'manifest_sha256', 'layers',
                'files', 'apt_source_members', 'observed_at', 'base_inrelease_sha256',
                'upstream_artifact_commit', 'source_text', 'os_release_text',
                'image_index', 'image_manifest')
    if comment_only:
        required += ('sources_list_text',)
    exact(observation, required, 'observation')
    if type(observation['schema_version']) is not int or observation['schema_version'] != 1:
        raise CatalogError('unsupported observation schema')
    if observation['base_image'] != catalog['observed_base_image'] or observation['platform'] != 'linux/amd64':
        raise CatalogError('observation does not match selected image/platform')
    for key in ('source_text', 'os_release_text', 'image_index', 'image_manifest'):
        if not isinstance(observation[key], str):
            raise CatalogError('observation text field is invalid')
    index_bytes = observation['image_index'].encode()
    manifest_bytes = observation['image_manifest'].encode()
    if ('sha256:' + hashlib.sha256(index_bytes).hexdigest() != catalog['observed_base_image'].split('@')[1]
            or hashlib.sha256(manifest_bytes).hexdigest() != observation['manifest_sha256']):
        raise CatalogError('observation OCI identity mismatch')
    index, manifest = _json(index_bytes), _json(manifest_bytes)
    if not isinstance(index, dict) or not isinstance(manifest, dict) or not isinstance(index.get('manifests'), list) or any(not isinstance(x, dict) for x in index['manifests']):
        raise CatalogError('invalid observed OCI structure')
    entries = [x for x in index.get('manifests', []) if x.get('platform') == {'architecture': 'amd64', 'os': 'linux'}]
    if len(entries) != 1 or entries[0].get('digest') != 'sha256:' + observation['manifest_sha256'] or entries[0].get('size') != len(manifest_bytes) or manifest.get('layers') != observation['layers']:
        raise CatalogError('observation OCI platform/layer mismatch')
    source_path = target['source_path']
    os_path = 'usr/lib/os-release'
    key_path = target['key_path']
    texts = [(source_path, observation['source_text'])]
    if comment_only:
        text = observation['sources_list_text']
        if not isinstance(text, str) or any(
                line.strip() and not line.startswith('#') for line in text.splitlines()):
            raise CatalogError('observed base has unhandled apt source files')
        texts.insert(0, (comment_only, text))
    members = [{'path': path, 'type': '0', 'size': len(text.encode()), 'linkname': ''}
               for path, text in texts]
    observed = observation['apt_source_members']
    if (not isinstance(observed, list) or any(not isinstance(x, dict) for x in observed)
            or sorted(observed, key=lambda x: str(x.get('path'))) != members):
        raise CatalogError('observed base has unhandled apt source files')
    files = observation['files']
    exact(files, tuple(path for path, _ in texts) + (os_path, key_path), 'observed files')
    for path, text in texts + [(os_path, observation['os_release_text'])]:
        content = text.encode()
        if files[path] != {'sha256': hashlib.sha256(content).hexdigest(), 'size': len(content)}:
            raise CatalogError('observed file identity mismatch')
    os_lines = observation['os_release_text'].splitlines()
    os_keys = [line.partition('=')[0] for line in os_lines if line and not line.startswith('#')]
    if (len(os_keys) != len(set(os_keys)) or os_lines.count(f'ID={os_id}') != 1
            or os_lines.count(f'VERSION_CODENAME={release}') != 1):
        raise CatalogError('observed operating system does not match catalog')
    declared = [(s['uri'], s['suite'], tuple(sorted(s['components'])))
                for s in catalog['sources'] if s['role'] == 'base']
    if sorted(_native_sources(observation['source_text'], target)) != sorted(declared):
        raise CatalogError('catalog does not cover the exact observed base source set')
    base = next(s for s in catalog['sources'] if s['id'] == release)
    if observation['base_inrelease_sha256'] != base['freshness']['inrelease_sha256']:
        raise CatalogError('base metadata pin does not match reviewed observation')
    keys = {}
    for source in catalog['sources']:
        content = _public_file(config_directory, source['keyring'])
        if hashlib.sha256(content).hexdigest() != source['keyring_sha256']:
            raise CatalogError('keyring differs from reviewed trust bytes')
        if (source['role'] == 'base'
                and files[key_path] != {'sha256': source['keyring_sha256'], 'size': len(content)}):
            raise CatalogError('base keyring differs from observed image trust bytes')
        keys[source['id']] = content
    return observation, keys


def _copied_package_source_files(config_directory):
    """Identify every local source/trust file copied into the target."""
    import hashlib
    from pathlib import Path
    root = Path(config_directory)
    inventory = {}
    for relative_root in ('system_files/etc/apt', 'system_files/usr/share/keyrings'):
        directory = root
        for part in relative_root.split('/'):
            directory = directory / part
            if directory.is_symlink():
                raise CatalogError('copied package-source paths must not contain symlinks')
        if not directory.exists():
            continue
        if not directory.is_dir():
            raise CatalogError('copied package-source inventory root is not a directory')
        for current, dirnames, filenames in os.walk(directory, followlinks=False):
            current_path = Path(current)
            dirnames.sort()
            for name in dirnames:
                if (current_path / name).is_symlink():
                    raise CatalogError('copied package-source paths must not contain symlinks')
            for name in sorted(filenames):
                candidate = current_path / name
                relative = candidate.relative_to(root).as_posix()
                if candidate.is_symlink():
                    raise CatalogError('copied package-source paths must not contain symlinks')
                content = _public_file(root, relative, limit=8 * 1024 * 1024)
                inventory[relative] = {
                    'sha256': hashlib.sha256(content).hexdigest(),
                    'size': len(content),
                }
    return inventory


# Every file that runs, or is sourced, on the flounder path of Containerfile.debian
# (target_configuration_files() swaps in the files of another target) and can write an apt source, key or pin. Whole-file hashes: Renovate edits
# none of them. 30-image-packages.sh and lib/image-packages.sh run in the same
# RUN step as 20-packages.sh (F4, #3668). scripts/resolve-image.sh resolves the
# COMMON_IMAGE_REF that the build engine passes to Containerfile.debian (#4750).
TARGET_CONFIGURATION_FILES = (
    'Containerfile.debian',
    'scripts/resolve-image.sh',
    'build_scripts/10-base-packages.sh',
    'build_scripts/lib.sh',
    'build_scripts/lib/packages.sh',
    'build_scripts/20-packages.sh',
    'build_scripts/30-image-packages.sh',
    'build_scripts/lib/image-packages.sh',
    'build_scripts/desktop/install-desktop.sh',
)


def _target(catalog):
    """The reviewed profile; a catalog without an identity is Debian trixie."""
    return (catalog.get('os_id', 'debian'), catalog.get('release', 'trixie'))


def target_configuration_files(os_id, release):
    """TARGET_CONFIGURATION_FILES with the Containerfile of this target."""
    target = TARGETS[(os_id, release)]
    return tuple(target['containerfile'] if path == 'Containerfile.debian' else path
                 for path in TARGET_CONFIGURATION_FILES) + target['extra_configuration_files']

# tunaos_config.PACKAGE_NAMES['apt'] (a test asserts they are equal). A name that
# matches cannot start with `-`, so `apt-get install` cannot read it as an
# option, and it holds no `/`, `=` or `:`, so it selects no suite or archive.
_APT_IMAGE_PACKAGE_NAME = re.compile(r'[a-z0-9][a-z0-9+.-]*\Z')


def _check_image_package_additions(config_directory, variant):
    """Fail unless the image-wide additions for `variant` are plain names only.

    build_scripts/30-image-packages.sh installs the rows of
    build_scripts/lib/image-packages.tsv (generated from tunaos.toml). On apt it
    refuses `repository` rows at run time and the generator rejects them. A
    plain name installs from the repositories the catalog already
    authenticates, so adding a name needs no refresh. A repository row, or a
    name that apt could read as an option, suite or file, would change the
    effective source configuration: binding and refresh both refuse it.
    """
    lib = 'build_scripts/lib/'
    aliases = {}
    for line in _utf8(_public_file(config_directory, lib + 'variant-aliases.tsv'),
                      'variant aliases').splitlines():
        fields = line.split('\t')
        if not line.startswith('#') and len(fields) >= 2:
            aliases.setdefault(fields[0], fields[1])
    canonical = aliases.get(variant, variant)
    for line in _utf8(_public_file(config_directory, lib + 'image-packages.tsv'),
                      'image packages').splitlines():
        fields = line.split('\t')
        if line.startswith('#') or fields[0] != canonical:
            continue
        if len(fields) != 4 or fields[2] not in ('add', 'optional') \
                or not _APT_IMAGE_PACKAGE_NAME.fullmatch(fields[3]):
            raise CatalogError('image-wide package additions can change package sources')


def _utf8(content, label):
    try:
        return content.decode('utf-8')
    except UnicodeError as exc:
        raise CatalogError(f'{label} is not UTF-8') from exc


def _common_image_entry(image_versions):
    """Return (image@digest, exact bytes of the one `common` entry)."""
    matches = list(re.finditer(
        r'(?m)^  - name: common\n    image: ([^\s]+)\n'
        r'    tag: [^\s]+\n    digest: (sha256:[0-9a-f]{64})$',
        _utf8(image_versions, 'image version input'),
    ))
    if len(matches) != 1:
        raise CatalogError('common image pin is missing or ambiguous')
    match = matches[0]
    return f'{match.group(1)}@{match.group(2)}', match.group(0).encode()


def _common_image_reference(image_versions):
    return _common_image_entry(image_versions)[0]


# Everything in scripts/build-image-inner.sh from the top of the file through
# the primary `build` retry loop resolves the build inputs and runs the one
# `podman|buildah build` of the target Containerfile. Everything after this
# marker (chunkah rechunk, label-only Containerfile.final) re-packages the
# finished image: it runs no package manager and writes no apt source.
_BUILD_ENGINE_PRIMARY_END = '# \u2500\u2500 Skip rechunk for PR builds'


def _build_engine_primary_section(content):
    text = _utf8(content, 'build engine')
    marker = '\n' + _BUILD_ENGINE_PRIMARY_END
    if text.count(marker) != 1:
        raise CatalogError('build engine primary-build section marker is missing or ambiguous')
    return text[:text.index(marker) + 1].encode()


# Whole-file hashes over-bind these two files. Renovate edits image-versions.yaml
# several times a day (utah-packages, brew, uupd, ... none read by
# the covered stages), and the build engine's rechunk tail
# changes independently of what the build installs. The recorded identity is the
# part of each file that feeds the target's package sources; see
# tests/test_package_catalogs.py::test_image_versions_readers_are_classified.
_CONFIGURATION_EXTRACTS = {
    'scripts/build-image-inner.sh': ('primary-build-section', _build_engine_primary_section),
    'image-versions.yaml': ('common-image-pin', lambda content: _common_image_entry(content)[1]),
}


def _bind_configuration_extracts(extracts, config_directory):
    import hashlib
    if not isinstance(extracts, dict) or set(extracts) != set(_CONFIGURATION_EXTRACTS):
        raise CatalogError('target observation lacks complete configuration extracts')
    for path, identity in extracts.items():
        exact(identity, ('extract', 'sha256', 'size'), 'configuration extract identity')
        name, extract = _CONFIGURATION_EXTRACTS[path]
        if identity['extract'] != name:
            raise CatalogError('configuration extract selector is not the reviewed one')
        digest(identity['sha256'])
        if type(identity['size']) is not int or identity['size'] <= 0:
            raise CatalogError('configuration extract size is invalid')
        content = extract(_public_file(config_directory, path, limit=8 * 1024 * 1024))
        if len(content) != identity['size'] or hashlib.sha256(content).hexdigest() != identity['sha256']:
            raise CatalogError('effective package-source configuration changed; refresh observation')


def bind_target_configuration(catalog, document, config_directory, flavor):
    """Bind reviewed build-source claims and parsed desktop sources to one target."""
    import hashlib
    raw = _public_file(config_directory, catalog['target_observation'])
    if hashlib.sha256(raw).hexdigest() != catalog['target_observation_sha256']:
        raise CatalogError('target source observation differs from reviewed pin')
    observation = _json(raw)
    exact(observation, ('schema_version', 'variant', 'flavors', 'platform', 'base_image',
                       'observed_at', 'configuration_files', 'configuration_extracts',
                       'copied_package_source_files', 'common_image', 'build_sources'),
          'target observation')
    if (type(observation['schema_version']) is not int or observation['schema_version'] != 2
            or observation['variant'] != catalog['variant']
            or not isinstance(observation['flavors'], list)
            or not all(isinstance(item, str) for item in observation['flavors'])
            or sorted(observation['flavors']) != sorted(catalog['flavors'])
            or observation['platform'] != 'linux/amd64'
            or observation['base_image'] != catalog['observed_base_image']):
        raise CatalogError('target observation does not match selected target')
    try:
        observed_at = datetime.fromisoformat(observation['observed_at'].replace('Z', '+00:00'))
    except (AttributeError, TypeError, ValueError, OverflowError) as exc:
        raise CatalogError('target observation timestamp is invalid') from exc
    if observed_at.tzinfo is None:
        raise CatalogError('target observation timestamp needs timezone')
    files = observation['configuration_files']
    if not isinstance(files, dict) or set(files) != set(
            target_configuration_files(*_target(catalog))):
        raise CatalogError('target observation lacks complete configuration files')
    for path, identity in files.items():
        exact(identity, ('sha256', 'size'), 'configuration file identity')
        digest(identity['sha256'])
        if type(identity['size']) is not int or identity['size'] <= 0:
            raise CatalogError('configuration file size is invalid')
        content = _public_file(config_directory, path, limit=8 * 1024 * 1024)
        if len(content) != identity['size'] or hashlib.sha256(content).hexdigest() != identity['sha256']:
            raise CatalogError('effective package-source configuration changed; refresh observation')
    _bind_configuration_extracts(observation['configuration_extracts'], config_directory)
    copied_sources = _copied_package_source_files(config_directory)
    if observation['copied_package_source_files'] != copied_sources:
        raise CatalogError('copied package-source inventory changed; refresh observation')
    common_image = _common_image_reference(
        _public_file(config_directory, 'image-versions.yaml', limit=8 * 1024 * 1024))
    if observation['common_image'] != common_image:
        raise CatalogError('resolved common image differs from reviewed observation')
    _check_image_package_additions(config_directory, catalog['variant'])
    build_sources = [{
        'id': source['id'],
        'uri': source['uri'],
        'suite': source['suite'],
        'components': source['components'],
        'declaration_url': source['declaration_url'],
        'keyring_url': source['keyring_url'],
        'declaration_sha256': source['declaration_sha256'],
        'keyring_sha256': source['keyring_sha256'],
    } for source in catalog['sources'] if source['role'] == 'build']
    if observation['build_sources'] != build_sources:
        raise CatalogError('catalog does not cover the observed build source set')
    if flavor != 'base':
        target = TARGETS[_target(catalog)]
        profiles = document.get('desktops', {})
        override = flavor + target['desktop_suffix']
        profile_name = override if override in profiles else flavor
        policy = profiles.get(profile_name, {}).get('packages', {}).get('apt')
        if not isinstance(policy, dict):
            raise CatalogError('selected flavor has no supported apt package policy')
        repositories = [item for item in policy.get('repos', []) + policy.get('ppa', [])
                        if item.get('condition', '') in target['conditions']]
        if repositories:
            raise CatalogError('selected flavor has desktop repositories without a reviewed adapter')
        if policy.get('before_install'):
            raise CatalogError('selected flavor mutates package sources through an unreviewed operation')
    return observation


def _file_identity(content):
    import hashlib
    return {'sha256': hashlib.sha256(content).hexdigest(), 'size': len(content)}


def measure_target_configuration(config_directory, paths=TARGET_CONFIGURATION_FILES):
    """Measure every checkout-derived field of a target observation.

    Raises the same errors as binding when an input is outside what the
    reviewed extraction can describe, so a refresh cannot record an unsafe tree.
    """
    files = {path: _file_identity(_public_file(config_directory, path, limit=8 * 1024 * 1024))
             for path in paths}
    extracts = {}
    for path, (name, extract) in _CONFIGURATION_EXTRACTS.items():
        extracts[path] = {'extract': name, **_file_identity(
            extract(_public_file(config_directory, path, limit=8 * 1024 * 1024)))}
    return {
        'configuration_files': files,
        'configuration_extracts': extracts,
        'copied_package_source_files': _copied_package_source_files(config_directory),
        'common_image': _common_image_reference(
            _public_file(config_directory, 'image-versions.yaml', limit=8 * 1024 * 1024)),
    }


def refresh_target_observation(catalog, config_directory, now):
    """Return (new observation bytes, changed field names) for a reviewed refresh.

    Everything that comes from the checkout is re-measured; identity fields
    (variant, platform, base image, build sources) are rebuilt from the
    catalog, so a catalog that no longer matches fails binding afterwards
    instead of being copied forward. `observed_at` changes only when another
    field does.
    """
    import json
    old = _json(_public_file(config_directory, catalog['target_observation']))
    if not isinstance(old, dict):
        raise CatalogError('target observation is not an object')
    _check_image_package_additions(config_directory, catalog['variant'])
    new = dict(old)
    new.update(measure_target_configuration(
        config_directory, target_configuration_files(*_target(catalog))))
    new['schema_version'] = 2
    new['variant'] = catalog['variant']
    new['flavors'] = list(catalog['flavors'])
    new['platform'] = 'linux/amd64'
    new['base_image'] = catalog['observed_base_image']
    new['build_sources'] = [{
        key: source[key] for key in ('id', 'uri', 'suite', 'components', 'declaration_url',
                                     'keyring_url', 'declaration_sha256', 'keyring_sha256')
    } for source in catalog['sources'] if source['role'] == 'build']
    changed = sorted(key for key in new if new[key] != old.get(key))
    if changed:
        new['observed_at'] = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    ordered = {key: new[key] for key in old if key in new}
    ordered.update({key: value for key, value in new.items() if key not in ordered})
    return (json.dumps(ordered, indent=2) + '\n').encode(), changed
