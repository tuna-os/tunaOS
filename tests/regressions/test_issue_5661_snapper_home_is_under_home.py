"""tunaOS#5661: installer-made accounts on Snapper get /home homes.

fishermand creates the user with a /var/home/... home (the ostree path).
snapd runs snaps only for homes under /home, and /home on Snapper is a bind
of /var/home (snapper/bootcify.sh), so the same directory is /home/<user>.
post_finish.apply rewrites the passwd entry on a Snapper root; other roots
are untouched, as are system users.

Falsification: behavioral. Drop the rewrite from post_finish.apply and
test_snapper_root_rewrites_var_home_to_home fails; apply it to every root
and test_other_roots_are_untouched fails.
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOOKS = ROOT / "installer-medium" / "hooks"
spec = importlib.util.spec_from_file_location("post_finish_5661", HOOKS / "post_finish.py")
pf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pf)

PASSWD = (
    "root:x:0:0:root:/root:/bin/bash\n"
    "tester:x:1000:1000:Tester:/var/home/tester:/bin/bash\n"
    "nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin\n"
)


def tree(tmp_path, snapper):
    root, esp = tmp_path / "root", tmp_path / "esp"
    (root / "etc").mkdir(parents=True)
    (root / "etc" / "passwd").write_text(PASSWD)
    (esp / "loader" / "entries").mkdir(parents=True)
    if snapper:
        (root / "usr" / "share" / "snapper").mkdir(parents=True)
    return root, esp


def test_snapper_root_rewrites_var_home_to_home(tmp_path):
    root, esp = tree(tmp_path, snapper=True)
    report = pf.apply(root, esp, {})
    passwd = (root / "etc" / "passwd").read_text()
    assert "tester:x:1000:1000:Tester:/home/tester:/bin/bash" in passwd
    assert "/var/home/tester" not in passwd
    assert "root:x:0:0:root:/root:/bin/bash" in passwd
    assert report.get("snapper_homes") == ["tester"]


def test_other_roots_are_untouched(tmp_path):
    root, esp = tree(tmp_path, snapper=False)
    report = pf.apply(root, esp, {})
    assert (root / "etc" / "passwd").read_text() == PASSWD
    assert "snapper_homes" not in report
