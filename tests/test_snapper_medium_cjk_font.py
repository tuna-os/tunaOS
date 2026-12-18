"""The Snapper medium payload must carry a CJK font (#5515)."""
import re
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parent.parent / "snapper" / "medium-payload.sh").read_text()


def test_cjk_font_is_installed_in_builder():
    assert re.search(r"apt-get install[^\n]*\\\n(?:[^\n]*\\\n)*[^\n]*fonts-noto-cjk", SCRIPT)


def test_cjk_font_is_a_payload_root():
    roots = re.search(r'^roots="([^"]*)"', SCRIPT, re.M).group(1).split()
    assert "fonts-noto-cjk" in roots
