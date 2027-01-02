"""tunaOS#5675: The KVM install must have an Ubuntu source on Resolute.

Job 149532649380 fetched only Microsoft's index and could not find QEMU.
Falsification: behavioural — an empty ubuntu.sources on a 26.04 runner must
supply the Ubuntu archive to the real KVM installer before its first update.
"""

import importlib.util
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('kvm_tools', ROOT / 'scripts/setup-kvm-tools.py')
kvm = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(kvm)

ARCHIVE = 'https://archive.ubuntu.com/ubuntu'
MIRROR = 'mirror+file:/etc/apt/apt-mirrors.txt'
UBUNTU_SOURCE = (
    'Types: deb\n'
    f'URIs: {MIRROR}\n'
    'Suites: resolute resolute-updates resolute-backports resolute-security\n'
    'Components: main restricted universe multiverse\n'
    'Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n'
)
MICROSOFT_SOURCE = 'deb https://packages.microsoft.com/ubuntu/26.04/prod resolute main\n'


@pytest.fixture
def resolute_runner(tmp_path):
    release = tmp_path / 'usr/lib/os-release'
    release.parent.mkdir(parents=True)
    release.write_text('ID=ubuntu\nVERSION_ID="26.04"\nVERSION_CODENAME=resolute\n')
    source_dir = tmp_path / 'etc/apt/sources.list.d'
    source_dir.mkdir(parents=True)
    (source_dir / 'microsoft-prod.list').write_text(MICROSOFT_SOURCE)
    (source_dir.parent / 'apt-mirrors.txt').write_text(
        'http://us-west-2.ec2.archive.ubuntu.com/ubuntu/\tpriority:1\n'
        f'{ARCHIVE}/\tpriority:2\n'
        'https://security.ubuntu.com/ubuntu/\tpriority:3\n'
    )
    return tmp_path, source_dir


@pytest.mark.parametrize('ubuntu_source', ['', UBUNTU_SOURCE], ids=['empty', 'healthy-mirror'])
def test_kvm_update_reads_ubuntu_archive_without_changing_host(resolute_runner, monkeypatch, ubuntu_source):
    root, source_dir = resolute_runner
    (source_dir / 'ubuntu.sources').write_text(ubuntu_source)
    originals = {path: path.read_bytes() for path in source_dir.iterdir()}
    private_dirs = []

    def inspect_update(args, timeout=None):
        if args == ['dpkg', '--print-architecture']:
            return 'amd64'
        assert args[0] == 'apt-get' and args[-1] == 'update'
        parts = Path(next(arg.split('=', 1)[1] for arg in args if arg.startswith('Dir::Etc::sourceparts=')))
        private_dirs.append(parts)
        assert (parts / 'ubuntu.sources').read_text() == UBUNTU_SOURCE.replace(MIRROR, ARCHIVE)
        assert (parts / 'microsoft-prod.list').read_text() == MICROSOFT_SOURCE
        assert all(path.read_bytes() == before for path, before in originals.items())
        raise subprocess.CalledProcessError(100, args, 'stop before network access')

    monkeypatch.setattr(kvm.apt, 'run', inspect_update)
    with pytest.raises(subprocess.CalledProcessError, match='returned non-zero exit status 100'):
        kvm.install(root)
    assert not private_dirs[0].exists()
    assert all(path.read_bytes() == before for path, before in originals.items())
