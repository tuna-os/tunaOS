#!/usr/bin/env python3
"""Install only the PR verification tools; stacked on #3998's APT primitives."""

import importlib.util
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time

SPEC = importlib.util.spec_from_file_location('runner_apt', Path(__file__).with_name('setup-runner-podman.py'))
apt = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(apt)
PACKAGES = ('qemu-system-x86', 'qemu-utils', 'ovmf', 'ffmpeg')


RUNNER_MIRROR = 'mirror+file:/etc/apt/apt-mirrors.txt'


def runner_archive(root):
    # runner-images/configure-apt-sources.sh creates this local list. Refuse
    # unknown content instead of treating an arbitrary mirror as Ubuntu.
    # AWS-hosted runners list the regional EC2 archive mirror instead of Azure:
    # ubuntu-24.04 image 20261111.127.1, job 131220723046, used
    # http://us-east-2.ec2.archive.ubuntu.com/ubuntu from a 152-byte mirror list.
    path = root / 'etc/apt/apt-mirrors.txt'
    if (path.is_symlink() or not path.is_file()
            or not path.resolve().is_relative_to(root.resolve())
            or path.stat().st_size > 16384):
        raise ValueError('Expected a regular runner Ubuntu mirror list')
    allowed = {'http://azure.archive.ubuntu.com/ubuntu',
               'https://archive.ubuntu.com/ubuntu',
               'https://security.ubuntu.com/ubuntu'}
    entries = 0
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        fields = line.split()
        uri = fields[0].removesuffix('/')
        if ((uri not in allowed and not re.fullmatch(
                r'http://[a-z]{2}(?:-[a-z]+)+-[0-9]+\.ec2\.archive\.ubuntu\.com/ubuntu', uri))
                or len(fields) > 2
                or (len(fields) == 2 and not re.fullmatch(r'priority:[0-9]+', fields[1]))):
            raise ValueError('Unsupported runner Ubuntu mirror entry')
        entries += 1
    if not entries:
        raise ValueError('Empty runner Ubuntu mirror list')
    return apt.official_uri('https://archive.ubuntu.com/ubuntu')


def source_text(text, root=Path('/')):
    def mirror(match):
        if match[0] != RUNNER_MIRROR:
            raise ValueError(f'Unsupported APT mirror source: {match[0]}')
        return runner_archive(root)

    result = []
    for line in text.splitlines(keepends=True):
        # Leave comments intact in both one-line and deb822 source files.
        parts = re.split(r'(?<!\S)(?=#)', line, maxsplit=1)
        active = re.sub(r'(?<!\S)mirror(?:\+[^:\s]+)?:\S*', mirror, parts[0])
        active = re.sub(r'(?<!\S)https?://(?:azure\.)?archive\.ubuntu\.com/ubuntu/?(?=\s|$)',
                        apt.official_uri('https://archive.ubuntu.com/ubuntu'), active)
        result.append(active + ''.join(parts[1:]))
    return ''.join(result)


def install(root=Path('/'), budget=apt.BUDGET):
    release = dict(line.split('=', 1) for line in (root / 'usr/lib/os-release').read_text().splitlines() if '=' in line)
    version = (release.get('ID', '').strip('"'), release.get('VERSION_ID', '').strip('"'))
    if version not in (('ubuntu', '24.04'), ('ubuntu', '26.04')):
        raise ValueError(f'Unsupported runner: {version}')
    if apt.run(['dpkg', '--print-architecture']).strip() != 'amd64':
        raise ValueError('The PR KVM tool caller requires amd64')
    started = time.monotonic()
    deadline = started + budget
    with tempfile.TemporaryDirectory(prefix='tunaos-kvm-apt-') as directory:
        work = Path(directory)
        work.chmod(0o755)
        sources = work / 'sources.list.d'
        shutil.copytree(root / 'etc/apt/sources.list.d', sources)
        for path in sources.iterdir():
            if path.suffix in ('.list', '.sources'):
                # Replace symlinks in the private copy, never follow a link when writing.
                text = source_text(path.read_text(), root)
                # Some 26.04 AWS runners boot with a zero-byte ubuntu.sources
                # (actions/runner-images#15501). Repair only the private copy.
                if version == ('ubuntu', '26.04') and path.name == 'ubuntu.sources' and not text.strip():
                    text = (f'Types: deb\nURIs: {apt.archive("amd64")}\n'
                            'Suites: resolute resolute-updates resolute-backports resolute-security\n'
                            'Components: main restricted universe multiverse\n'
                            'Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n')
                path.unlink()
                path.write_text(text)
        main = work / 'sources.list'
        original = root / 'etc/apt/sources.list'
        main.write_text(source_text(original.read_text(), root) if original.exists() else '')
        lists = work / 'lists'
        lists.mkdir()
        empty = work / 'empty'
        empty.mkdir()
        cache = root / 'var/cache/apt/archives'
        cache.mkdir(parents=True, exist_ok=True)
        command = ['apt-get', '-o', f'Dir::Etc::sourcelist={main}',
                   '-o', f'Dir::Etc::sourceparts={sources}', '-o', f'Dir::State::lists={lists}',
                   '-o', f'Dir::Cache::archives={cache}', '-o', 'APT::Update::Error-Mode=any',
                   '-o', 'Acquire::Retries=2', '-o', 'Acquire::http::Timeout=30',
                   '-o', 'Acquire::https::Timeout=30', '-o', 'Acquire::ForceHash=SHA256']
        try:
            apt.run([*command, 'update'], timeout=apt.remaining(deadline))
            transaction = [*command, 'install', '-y', *PACKAGES]
            plan = apt.run([*transaction, '--simulate'], timeout=apt.remaining(deadline))
            expected = dict(re.findall(r'^Inst (\S+)(?: \[[^\]]+\])? \((\S+)', plan, re.MULTILINE))
            entries = apt.manifest(apt.run([*transaction, '--download-only', '--print-uris',
                                           '-o', f'Dir::Cache::archives={empty}'], timeout=apt.remaining(deadline)))
            if expected and not entries:
                raise RuntimeError('APT planned changes without a package hash manifest')
            for attempt in range(apt.ATTEMPTS):
                apt.verify_cache(cache, entries)
                try:
                    apt.run([*transaction, '--download-only'], timeout=min(200, apt.remaining(deadline)))
                    if apt.verify_cache(cache, entries):
                        apt.remaining(deadline)
                        break
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                    if attempt == apt.ATTEMPTS - 1:
                        raise
            else:
                raise RuntimeError('APT cache verification failed')
        finally:
            print(f'KVM tools acquisition duration: {time.monotonic() - started:.1f}s', flush=True)
        started = time.monotonic()
        try:
            with apt.defer_termination(), apt.suppress_restarts(root / 'etc/needrestart/conf.d'):
                apt.run([*transaction, '--no-download'])
            for package, expected_version in expected.items():
                actual = apt.run(['dpkg-query', '-W', '-f=${Version}', package]).strip()
                if actual != expected_version:
                    raise RuntimeError(f'{package}: expected {expected_version}, installed {actual}')
            for package in PACKAGES:
                if apt.run(['dpkg-query', '-W', '-f=${db:Status-Status}', package]).strip() != 'installed':
                    raise RuntimeError(f'{package} is not installed')
        finally:
            print(f'KVM tools installation duration: {time.monotonic() - started:.1f}s', flush=True)


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, apt.terminate)
    install()
