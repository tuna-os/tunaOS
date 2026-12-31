"""tunaOS#5979: the published-boot test did not know the greeters on a wallpaper.

With the wallpaper behind it, OCR missed the clock of niri's and Pantheon's
greeters and all of cosmic-greeter, so correct greeters failed the test (run
51101727570). The patterns must accept what OCR does read, and must still refuse
the console and an empty screen.

Falsification: static -- with the old patterns and the single OCR read, the
niri and pantheon greeter cases and the second-read test go red.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# OCR text of that run, without most of the noise.
NIRI = "s ¥4\n\ng\n\nWelcome back!\n\ne\n\nUser:\n\ntester\n\nSession:\n\nNiri\n"
PANTHEON = "CORREE=\n\no~y\n\nST E A A\n\nB\n\no\n\ntester\n\n—\n\nS\n"
# The second read of the same run's screenshot.
COSMIC = "Tuesday, December 22\n\n5:43 PM\n\nPassword:\n"


def pattern(flavor: str) -> str:
    flake = (ROOT / "flake.nix").read_text()
    entry = flake[flake.index(f"        {flavor} = {{\n          modules"):]
    return re.search(r'expect = "(.*)";', entry).group(1)


@pytest.mark.parametrize("flavor, text", [
    ("niri", NIRI),
    ("niri", NIRI.replace("Welcome back!", "")),
    ("niri", NIRI.replace("Session:", "")),
    ("niri", "Tue 17:14\n"),
    ("pantheon", PANTHEON),
    ("pantheon", "17:23\n"),
    ("cosmic", COSMIC),
])
def test_the_greeter_is_recognised(flavor, text):
    assert re.search(pattern(flavor), text)


@pytest.mark.parametrize("flavor", ["niri", "pantheon", "cosmic"])
@pytest.mark.parametrize("text", [
    "",
    "\x0c",
    "s ¥4\n\ng\n\n%\n",
    # The first-boot prompt, before and after the account is made.
    "Welcome to Icefish.\n\nCreate your account. It can use sudo.\n",
    "Account tester created. Starting the desktop.\n",
    "Welcome to Icefish 26.05 (Yarara) - tty1\n",
    "tester@icefish:~]$\n",
    "[  OK  ] Started Session 1 of User tester.\n",
    "gnome-session: failed to start\npam_unix(greetd:session): session opened\n",
])
def test_the_console_and_an_empty_screen_are_not_the_greeter(flavor, text):
    assert not re.search(pattern(flavor), text)


def test_the_greeter_is_read_twice():
    """cosmic-greeter's text is only in the read of the enlarged screen."""
    vm = (ROOT / "icefish/tests/published-boot.nix").read_text()
    loop = vm[vm.index("shows its greeter"):]
    assert "text = read_greeter()" in loop
    assert '"-resize", "200%"' in vm[vm.index("def read_greeter"):vm.index("shows its greeter")]
