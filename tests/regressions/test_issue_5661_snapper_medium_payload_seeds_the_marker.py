"""tunaOS#5661: the Snapper medium payload seeds /usr/share/snapper before the frontend.

install-gnome-setup.sh installs pages-snapper.conf (with the user page) when
FE_ROOT/usr/share/snapper exists. medium-payload.sh installs the GNOME frontend
into an empty staging OUT; the final image seeds /usr/share/snapper later
(snapper/rootfs, bootcify.sh). Without the seed here, the medium carries
pages.conf (no user page) and the installed system boots into
ubuntu-desktop-init with no account.

Falsification: structural. Remove the mkdir from medium-payload.sh and the
test fails. The behavioral half (a seeded root gets the user page) is
test_issue_5661_snapper_installer_makes_the_account.py.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = (ROOT / "snapper" / "medium-payload.sh").read_text()


def test_the_marker_is_seeded_before_the_frontend_installs():
    mkdir = SCRIPT.index('mkdir -p "${OUT}/usr/share/snapper"')
    install = SCRIPT.index('install-frontend.sh" "${DESKTOP}" "${OUT}"')
    assert mkdir < install
