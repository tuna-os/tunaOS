"""tunaOS#5355: the wolffish image has /etc/skel, so the first user gets a home.

The installer does not create the home with useradd. It writes a tmpfiles.d
line, "C /home/<user> 0700 <user> <user> - /etc/skel", and the first boot
copies the skeleton. No Wolfi package ships /etc/skel, and systemd-tmpfiles
exits 0 and creates nothing when the source of a C line is missing. On the
wolffish:kde medium the account had no home: pam_kwallet5 logged "user home
folder does not exist", the Plasma session ended at once and SDDM showed the
greeter again (image-installer run 49195548496, first-boot-setup on both
lanes). The wolffish system stage now creates /etc/skel.

Falsification: drop the install -d line from Containerfile.wolfi, or move it
to a flavor stage, and a test fails.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _stage(text, name):
    start = text.index(f" AS {name}\n")
    nxt = re.search(r"^FROM ", text[start + 1 :], re.MULTILINE)
    return text[start : start + 1 + nxt.start()] if nxt else text[start:]


def test_the_wolffish_system_stage_creates_etc_skel():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    stage = _stage(text, "system")
    assert re.search(r"^RUN install -d -m 0755 /etc/skel$", stage, re.MULTILINE), stage


def test_etc_skel_is_made_after_the_bootc_layout():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    stage = _stage(text, "system")
    assert stage.index("ostree-layout.sh") < stage.index("/etc/skel")
