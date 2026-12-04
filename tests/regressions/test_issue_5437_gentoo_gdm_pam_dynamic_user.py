"""tunaOS#5437: Gentoo's gdm-launch-environment PAM must admit GDM 50's dynamic
Initial Setup user.

iso-builder run 47232630499 (guppy:gnome): PAM refused `gnome-initial-setup-2`
("user ingroup gdm" not met), GDM never got a session and the screen stayed
blank. The gnome target must rewrite all three checks to
`gdm:gnome-initial-setup` and fail the build when the edit does not apply.

Falsification: revert the RUN to the sysusers `m gnome-initial-setup gdm` line
and the test fails.
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAM = (
    "auth required pam_succeed_if.so user ingroup gdm\n"
    "account required pam_succeed_if.so user ingroup gdm\n"
    "session required pam_succeed_if.so user ingroup gdm\n"
)


def _run_step(tmp_path, pam_text):
    text = (ROOT / "Containerfile.gentoo").read_text()
    gnome = text[text.index("FROM desktop AS gnome"):text.index("FROM desktop AS kde")]
    m = re.search(r"^RUN (f=/etc/pam\.d/gdm-launch-environment.*?)(?=^\S|\Z)", gnome,
                  re.S | re.M)
    assert m, "gnome target lost its gdm-launch-environment PAM edit"
    script = m.group(1).replace("\\\n", " ").replace(
        "/etc/pam.d/gdm-launch-environment", str(tmp_path / "pam"))
    (tmp_path / "pam").write_text(pam_text)
    r = subprocess.run(["sh", "-ec", script], capture_output=True, text=True)
    return r, (tmp_path / "pam").read_text()


def test_all_three_checks_accept_initial_setup_group(tmp_path):
    r, out = _run_step(tmp_path, PAM)
    assert r.returncode == 0, r.stderr
    assert out.count("user ingroup gdm:gnome-initial-setup") == 3


def test_build_fails_when_edit_does_not_apply(tmp_path):
    r, _ = _run_step(tmp_path, "auth required pam_unix.so\n")
    assert r.returncode != 0
