"""The niri default config must leave the keyboard layout to systemd-localed.

niri reads org.freedesktop.locale1 only when its whole `xkb` block is unset
(niri 26.04 src/niri.rs: `if xkb == Xkb::default()`). With `rules` or `model`
in the block, the layout that the installer set was ignored and the session
typed US.
"""

import re
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[1] / "system_files/usr/share/niri/config.kdl"


def test_the_xkb_block_sets_nothing():
    code = re.sub(r"//[^\n]*", "", CONFIG.read_text(encoding="utf-8"))
    blocks = re.findall(r"\bxkb\s*\{([^{}]*)\}", code)

    assert len(blocks) == 1
    assert blocks[0].strip() == ""
