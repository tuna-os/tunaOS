"""The image declares only FlatPark apps the remote publishes, for both architectures.

Falsification: dropping one architecture's ref, or the branch an app is
declared on, from the summary fails the check and names the ref; the real
declarations pass against a summary that carries them. The OCI index path for a
project's own tuna-os remote keeps working for forks that run one.
"""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/check-flatpak-remote-apps.py'
spec = importlib.util.spec_from_file_location('check_flatpak_remote_apps', SCRIPT)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)
config = importlib.util.module_from_spec(importlib.util.spec_from_file_location('tunaos_config', ROOT / 'scripts/lib/tunaos_config.py'))
config.__spec__.loader.exec_module(config)

APPS = ['org.tunaos.letters', 'org.tunaos.tables', 'org.tunaos.decks', 'org.tunaos.compass', 'org.tunaos.Agents']


def summary(refs):
    """Bytes shaped like an ostree summary: ref names between binary framing."""
    return b'\x00\x01'.join(b'\x07' + ref.encode() + b'\x00\xff' for ref in refs)


def index(refs):
    """An OCI index holding one image per ref, labelled as a tuna-os remote's are."""
    return {'Registry': 'https://ghcr.io', 'Results': [
        {'Name': f'tuna-os/{ref.split("/")[1]}', 'Images': [{'Labels': {'org.flatpak.ref': ref, 'org.flatpak.download-size': '1'}}]}
        for ref in refs]}


def everything(branch='stable'):
    return [f'app/{app}/{arch}/{branch}' for app in APPS for arch in ('x86_64', 'aarch64')]


def run(tmp_path, refs, *args):
    path = tmp_path / 'summary'
    path.write_bytes(summary(refs))
    return subprocess.run(['python3', '-I', str(SCRIPT), '--index', str(path), *args], capture_output=True, text=True)


def test_declared_refs_are_the_flatpark_apps_on_both_architectures():
    refs = checker.declared_refs(config.load())
    assert set(refs) == set(everything())
    assert refs['app/org.tunaos.letters/x86_64/stable'] == 'common'
    assert refs['app/org.tunaos.compass/aarch64/stable'].startswith('desktop_additions.')
    assert not any('firefox' in ref or 'Bazaar' in ref for ref in refs)


def test_tunaos_declares_nothing_on_a_tuna_os_remote():
    source = config.load()
    assert checker.declared_refs(source, remote='tuna-os') == {}
    assert source['flatpak_preinstall']['remote_url'] == ''


def test_a_published_remote_passes(tmp_path):
    result = run(tmp_path, everything())
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('dropped', ['app/org.tunaos.decks/aarch64/stable', 'app/org.tunaos.compass/x86_64/stable'])
def test_a_missing_ref_is_named(tmp_path, dropped):
    result = run(tmp_path, [ref for ref in everything() if ref != dropped])
    assert result.returncode == 1
    assert dropped in result.stderr


def test_the_wrong_branch_does_not_count(tmp_path):
    refs = [ref.replace('/stable', '/master') if 'letters' in ref else ref for ref in everything()]
    result = run(tmp_path, refs)
    assert result.returncode == 1
    assert 'app/org.tunaos.letters/x86_64/stable' in result.stderr


def test_one_architecture_can_be_required_alone(tmp_path):
    refs = [ref for ref in everything() if '/x86_64/' in ref]
    assert run(tmp_path, refs, '--arch', 'x86_64').returncode == 0
    assert run(tmp_path, refs).returncode == 1


def test_an_unreadable_or_empty_summary_is_exit_2(tmp_path):
    result = subprocess.run(['python3', '-I', str(SCRIPT), '--index', str(tmp_path / 'none')], capture_output=True, text=True)
    assert result.returncode == 2
    (tmp_path / 'empty').write_bytes(b'\x00' * 64)
    result = subprocess.run(['python3', '-I', str(SCRIPT), '--index', str(tmp_path / 'empty')], capture_output=True, text=True)
    assert result.returncode == 2


def test_the_summary_is_the_flatpark_descriptors_sibling():
    assert checker.source_url(config.load(), 'flatpark') == 'https://dl.flatpark.org/summary'


def test_a_forks_tuna_os_remote_is_read_from_its_oci_index():
    source = copy.deepcopy(config.load())
    source['flatpak_preinstall']['remote_url'] = 'https://example.org/flatpak/fork.flatpakrepo'
    source['flatpak_preinstall']['common'][2].update(remote='tuna-os', branch='master')
    assert checker.source_url(source, 'tuna-os') == 'https://example.org/flatpak/index/static'
    published = checker.published('tuna-os', json.dumps(index(['app/org.tunaos.letters/x86_64/master'])).encode())
    assert checker.missing(source, published, ('x86_64',), 'tuna-os') == []
    assert checker.missing(source, set(), ('x86_64',), 'tuna-os')


def test_no_remote_configured_is_exit_2():
    source = config.load()
    with pytest.raises(checker.InputError):
        checker.source_url(source, 'tuna-os')
