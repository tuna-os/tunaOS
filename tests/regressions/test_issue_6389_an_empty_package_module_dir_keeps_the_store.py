"""tunaOS#6389: Skipjack desktop builds emptied the SELinux module store.

The published skipjack:base-testing image of 2026-12-29 has an empty
/var/lib/selinux/targeted/active/modules/100. selinux-policy-targeted was not
upgraded after the base compose, so the 1091 module files in
/etc/selinux/targeted match it. The store step tested only that the directory
exists, so in a desktop stage it moved the empty directory over the store:
`0 match, 0 differ, 1091 missing`. GNOME passed because its transaction
upgrades the policy and fills the directory.

Falsification: behavioural -- the real fix and gate scripts run against the
fixture of the #6079 test with the empty directory added; both cases fail when
the fix script again tests only for the directory.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "selstore_fixture",
    Path(__file__).with_name("test_issue_6079_el10_policy_modules_match_the_installed_package.py"),
)
assert _SPEC and _SPEC.loader
fx = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fx)


@pytest.mark.parametrize("subdirs", [(), ("base", "sshd")], ids=["empty", "only-dirs"])
def test_a_package_dir_without_files_leaves_the_store(
    tmp_path: Path, subdirs: tuple[str, ...]
) -> None:
    root, env = fx._tree(tmp_path, in_use=fx.PKG_MODULES, package_files=False)
    pkg = root / "var/lib/selinux/targeted/active/modules/100"
    pkg.mkdir(parents=True)
    for name in subdirs:
        (pkg / name).mkdir()

    r = fx._run(fx.FIX, env)

    assert r.returncode == 0, r.stderr
    assert fx._in_use(root) == fx.PKG_MODULES
    assert fx._semodule_calls(env) == []
    gate = fx._run(fx.GATE, env)
    assert gate.returncode == 0, gate.stderr
