"""The image declares only tuna-os apps the remote publishes, for both architectures.

Falsification: dropping one architecture's ref, or the branch an app is
declared on, from the index fails the check and names the ref; the real
declarations pass against an index that carries them.
"""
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

APPS = ['org.tunaos.letters', 'org.tunaos.tables', 'org.tunaos.decks', 'org.tunaos.lifafa', 'org.tunaos.compass']
BRANCH = {'org.tunaos.lifafa': 'stable'}


def index(refs):
    """An OCI index holding one image per ref, labelled as the remote's are."""
    return {'Registry': 'https://ghcr.io', 'Results': [
        {'Name': f'tuna-os/{ref.split("/")[1]}', 'Images': [{'Labels': {'org.flatpak.ref': ref, 'org.flatpak.download-size': '1'}}]}
        for ref in refs]}


def everything():
    return [f'app/{app}/{arch}/{BRANCH.get(app, "master")}' for app in APPS for arch in ('x86_64', 'aarch64')]


def run(tmp_path, refs, *args):
    path = tmp_path / 'index.json'
    path.write_text(json.dumps(index(refs)))
    return subprocess.run(['python3', '-I', str(SCRIPT), '--index', str(path), *args], capture_output=True, text=True)


def test_declared_refs_are_the_tuna_os_apps_on_both_architectures():
    refs = checker.declared_refs(config.load())
    assert set(refs) == set(everything())
    assert refs['app/org.tunaos.letters/x86_64/master'] == 'common'
    assert refs['app/org.tunaos.compass/aarch64/master'].startswith('desktop_additions.')
    assert not any('firefox' in ref or 'Bazaar' in ref for ref in refs)


def test_a_published_remote_passes(tmp_path):
    result = run(tmp_path, everything())
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('dropped', ['app/org.tunaos.decks/aarch64/master', 'app/org.tunaos.compass/x86_64/master'])
def test_a_missing_ref_is_named(tmp_path, dropped):
    result = run(tmp_path, [ref for ref in everything() if ref != dropped])
    assert result.returncode == 1
    assert dropped in result.stderr


def test_the_wrong_branch_does_not_count(tmp_path):
    refs = [ref.replace('/master', '/stable') if 'letters' in ref else ref for ref in everything()]
    result = run(tmp_path, refs)
    assert result.returncode == 1
    assert 'app/org.tunaos.letters/x86_64/master' in result.stderr


def test_one_architecture_can_be_required_alone(tmp_path):
    refs = [ref for ref in everything() if '/x86_64/' in ref]
    assert run(tmp_path, refs, '--arch', 'x86_64').returncode == 0
    assert run(tmp_path, refs).returncode == 1


def test_an_unreadable_index_is_exit_2(tmp_path):
    result = subprocess.run(['python3', '-I', str(SCRIPT), '--index', str(tmp_path / 'none.json')], capture_output=True, text=True)
    assert result.returncode == 2


def test_the_index_is_the_remote_urls_sibling():
    assert checker.index_url(config.load()) == 'https://tunaos.org/flatpak/index/static'
