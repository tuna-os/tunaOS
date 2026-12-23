"""tunaOS#6120: 99-cleanup.sh writes no tmpfiles rule below rpm-ostree's /var/lib/selinux link.

A rule for /var/lib/selinux/targeted follows the link at boot and relabels
/etc/selinux/targeted, so dbus, logind and resolved cannot read the policy and
the image does not reach the desktop (failure-catalog row 246).

Falsification: without the islink check in 99-cleanup.sh the generator writes
`d /var/lib/selinux/targeted`, and test_a_linked_selinux_store_gets_no_rule fails.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def rules(root: Path) -> str:
    """What the script's own generator writes for the tree below root."""
    script = (ROOT / "build_scripts/99-cleanup.sh").read_text()
    code = next(c for c in re.findall(r"<<'PYEOF'\n(.*?)\nPYEOF", script, re.S) if "selinux_lib" in c)
    out = root / "usr/lib/tmpfiles.d"
    out.mkdir(parents=True)
    for path in ("/var/lib", "/var/log", "/usr/lib/tmpfiles.d"):
        code = re.sub(rf"(open\(|= ){re.escape(repr(path)[:-1])}", rf"\g<1>'{root}{path}", code)
    subprocess.run([sys.executable, "-c", code], check=True)
    return (out / "tunaos-var-lib.conf").read_text()


def tree(root: Path, link: bool) -> Path:
    (root / "var/lib/other").mkdir(parents=True)
    (root / "etc/selinux/targeted").mkdir(parents=True)
    if link:
        (root / "var/lib/selinux").symlink_to("../../etc/selinux")
    else:
        (root / "var/lib/selinux/targeted").mkdir(parents=True)
    return root


def test_a_linked_selinux_store_gets_no_rule(tmp_path):
    text = rules(tree(tmp_path, link=True))
    assert "d /var/lib/other " in text
    assert "/var/lib/selinux" not in text


def test_a_real_selinux_store_keeps_its_rules(tmp_path):
    text = rules(tree(tmp_path, link=False))
    assert "d /var/lib/selinux " in text
    assert "d /var/lib/selinux/targeted 0755 root root - -" in text
