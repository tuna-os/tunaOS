"""tunaOS#5354: wolffish:cosmic's panel exited 101 on every start, so the desktop had no panel.

image-installer run 48323513107 (wolffish:cosmic) passed 5/7 stages, then
desktop-status found "no cosmic-panel": cosmic-session restarted it 15 times,
each time "failed with code 101", with no panic text in the journal. Under gdb
in ghcr.io/tuna-os/wolffish:cosmic (sha256:207d8abc197b) the panic is
`Result::unwrap()` on wayland_backend's server InitError in cosmic_panel::main:
the panel dlopen()s libwayland-server.so.0 for the Wayland server it embeds for
its applets. Wolfi ships that library as wayland-libs-server, and the image had
only wayland-libs-client. With the package added the panel starts and stops
only at "Could not find wayland compositor".

The cosmic-wolfi profile now installs wayland-libs-server, and the cosmic stage
of Containerfile.wolfi fails the build if the library is absent.

Falsification: drop the package or the check and a test fails.
"""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_cosmic_wolfi_profile_installs_libwayland_server():
    config = tomllib.loads((ROOT / "tunaos.toml").read_text(encoding="utf-8"))
    required = config["desktops"]["cosmic-wolfi"]["packages"]["apk"]["required"]
    assert "cosmic-panel" in required
    assert "wayland-libs-server" in required


def test_the_cosmic_stage_checks_the_library():
    text = (ROOT / "Containerfile.wolfi").read_text(encoding="utf-8")
    start = text.index("FROM desktop AS cosmic\n")
    stage = re.sub(r"\\\n", " ", text[start:text.index("\nFROM ", start + 1)])
    assert re.search(r"test -e /usr/lib/libwayland-server\.so\.0", stage)
