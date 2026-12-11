"""tunaOS#5355: wolffish:kde's SDDM gets the Wayland greeter config.

Wolfi ships no X server, only Xwayland, and SDDM's built-in default is
DisplayServer=x11. kde-sddm-wayland.sh writes the Wayland greeter config, but
only configure-desktop-runtime.sh called it, and only Containerfile.ubuntu
runs that. On the wolffish:kde installer medium SDDM ran Xorg, failed three
times ("Tried to start Xorg before previous instance exited") and no session
started (image-installer run 48794981702, live-boot).

install-desktop.sh's apk path now runs kde-sddm-wayland.sh when the display
manager is sddm, after the display manager is enabled.

kde-sddm-wayland.sh itself is tested by
test_issue_4459_installed_sddm_without_x_draws_a_greeter.py.

Falsification: drop the call, scope it to another package family, or move it
before the display manager block, and a test fails.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "build_scripts/desktop/install-desktop.sh"


def test_the_apk_path_writes_the_wayland_greeter_config_for_sddm():
    text = INSTALL.read_text(encoding="utf-8")
    guard = 'if [[ "${_TD_OS}" == apk && "${_TD_DM}" == sddm ]]; then'
    assert guard in text
    block = text[text.index(guard):]
    block = block[:block.index("\nfi\n")]
    assert "kde-sddm-wayland.sh" in block
    # After the display manager is enabled and graphical.target is the default.
    assert text.index("systemctl set-default graphical.target") < text.index(guard)

