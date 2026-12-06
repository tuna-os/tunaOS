"""Image declaration intent; never installed inventory or executable fetch identity."""
import re

# Remotes an image declaration may name. flathub is the default and serves the
# stable branch. flatpark is FlatPark ([flatpak_remotes.flatpark]), where the
# TunaOS apps are published, on stable. tuna-os is a project's own OCI remote
# (remote_url below), master or stable; TunaOS itself runs none, a fork may.
# `flatpak preinstall` has no Remote= key: it installs a ref from whichever
# configured remote holds it, so a declaration's remote is the remote the ref
# is published to. The installer medium's bake and the builder projection read
# it from here.
REMOTES = ('flathub', 'flatpark', 'tuna-os')
DEFAULT_REMOTE = 'flathub'
BRANCHES = {'flathub': ('stable',), 'flatpark': ('stable',), 'tuna-os': ('master', 'stable')}


class PolicyError(ValueError):
    """Invalid primary Flatpak declaration policy."""


def _keys(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= set(value) or set(value) - set(required) - set(optional):
        raise PolicyError(f'expected fields {required}' + (f' and optionally {optional}' if optional else ''))


def _apps(value, scope='common', remote_url='', flatpark=False):
    where = f'flatpak_preinstall.{scope}'
    if not isinstance(value, list) or len(value) > 128:
        raise PolicyError(f'{where}: apps must be a bounded list')
    seen = set()
    for index, app in enumerate(value):
        _keys(app, ('id', 'branch'), ('remote',))
        label = f'{where}[{index}] ({app["id"]!r})' if isinstance(app['id'], str) else f'{where}[{index}]'
        if not isinstance(app['id'], str) or not re.fullmatch(r'(?:[A-Za-z_][A-Za-z0-9_]*\.){2,}[A-Za-z_-][A-Za-z0-9_-]*', app['id']) or len(app['id']) > 255:
            raise PolicyError(f'{label}: invalid Flatpak app ID; use the reverse-DNS ID from the app page, such as org.gnome.Calculator')
        remote = app.get('remote', DEFAULT_REMOTE)
        if remote not in REMOTES:
            raise PolicyError(f'{label}: remote {remote!r} is not supported; use one of {list(REMOTES)}')
        if app['branch'] not in BRANCHES[remote]:
            raise PolicyError(f'{label}: branch {app["branch"]!r} is not published on remote {remote!r}; use one of {list(BRANCHES[remote])}')
        if remote == 'tuna-os' and not remote_url:
            raise PolicyError(f'{label}: remote "tuna-os" needs flatpak_preinstall.remote_url, which is empty')
        if remote == 'flatpark' and not flatpark:
            raise PolicyError(f'{label}: remote "flatpark" needs a [flatpak_remotes.flatpark] table, which is missing')
        if app['id'] in seen:
            raise PolicyError(f'{label}: duplicate app declaration')
        seen.add(app['id'])
    return seen


def validate(primary):
    policy = primary['flatpak_preinstall']
    # remote_url is the project's Flatpak remote, not an app declaration; the
    # URL itself is validated by tunaos_config (it owns the https grammar).
    _keys(policy, ('schema_version', 'common', 'desktop_additions'), ('remote_url',))
    if type(policy['schema_version']) is not int or policy['schema_version'] != 1:
        raise PolicyError('flatpak_preinstall schema_version must be 1')
    remote_url = policy.get('remote_url', '')
    flatpark = bool((primary.get('flatpak_remotes') or {}).get('flatpark'))
    common = _apps(policy['common'], remote_url=remote_url, flatpark=flatpark)
    additions = policy['desktop_additions']
    if not isinstance(additions, dict) or len(additions) > 64:
        raise PolicyError('desktop_additions must be a bounded table')
    metadata = primary.get('flavor_metadata')
    if not isinstance(metadata, dict) or any(not isinstance(item, dict) or not isinstance(item.get('desktop'), str) for item in metadata.values()):
        raise PolicyError('primary flavor metadata is required for desktop applicability')
    logical_desktops = {item['desktop'] for item in metadata.values()}
    for desktop, apps in additions.items():
        if desktop not in logical_desktops or desktop not in primary.get('desktops', {}) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', desktop):
            raise PolicyError(f'flatpak_preinstall.desktop_additions.{desktop}: unknown desktop; use a desktop id from [flavor_metadata.*] that also has a [desktops.*] policy')
        duplicated = common & _apps(apps, f'desktop_additions.{desktop}', remote_url, flatpark)
        if duplicated:
            raise PolicyError(f'flatpak_preinstall.desktop_additions.{desktop}: duplicates an app already in flatpak_preinstall.common: {sorted(duplicated)}')
    return policy


def apps(primary, desktop):
    """The desktop's declarations, each with its remote (flathub when unset)."""
    policy = validate(primary)
    return [{'remote': DEFAULT_REMOTE, **app} for app in policy['common'] + policy['desktop_additions'].get(desktop, [])]


def render(primary):
    policy = validate(primary)
    lines = ['# Generated from tunaos.toml; scope, app ID, branch, remote. Source is unresolved.']
    for scope, declarations in [('*', policy['common']), *sorted(policy['desktop_additions'].items())]:
        lines.extend('\t'.join((scope, app['id'], app['branch'], app.get('remote', DEFAULT_REMOTE))) for app in declarations)
    return '\n'.join(lines) + '\n'
