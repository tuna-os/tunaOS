"""tunaOS#5380: stage 5 finds "Select user..." on the DMS greeter over a busy wallpaper.

What shipped: on albacore:niri and bonito-rawhide:niri (image-installer run
47052226564) the DMS greeter stayed on "Select user..." (usb-5-greeter.png,
usb-5-login.png) and stage 6 failed with "no session of the user on a seat".
`pick_greeter_user` read the whole screen once. Over the blurred wallpaper
tesseract read noise (albacore:niri usb-5-greeter.png: "4 © Cy Ls Mh ..."),
and the contrast read (FORM_FILTER) read no more. A read of the middle of the
screen (GREETER_CARD) reads "Select user..." at (538, 491) on all four greeter
pictures of both cells.

What the test holds: when the read of the whole screen holds no label, the
greeter is read again in GREETER_CARD, the drop-down is clicked, and the account
is clicked in the list that opens, also when only GREETER_CARD finds it. The
boxes of a read of a region are in screen pixels.

Falsification: behavioural. Restore `pick_greeter_user` to its one read of the
whole screen and the model greeter gets no click, as in run 47052226564.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "scripts/installer-e2e"


def load(name):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, E2E / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


for _name in ("atspi_match", "qmp_input", "tree_dump", "stages", "ocr_fallback", "driver", "qmp_client", "proposed_hostname", "evidence_checks", "qemu_cmd", "guest_checks", "stage_walkers"):
    load(_name)
run_e2e = load("run_e2e")
ocr = sys.modules["ocr_fallback"]

# The full read of albacore:niri usb-5-greeter.png (run 47052226564).
NOISE = [("4", 1210, 30, 8, 12), ("©", 40, 750, 9, 9), ("Cy", 300, 200, 14, 10), ("Niri", 1068, 740, 24, 11)]


def test_the_dms_greeter_is_read_again_in_its_card(monkeypatch):
    reads = []

    def words(png, region=None, **_k):
        reads.append((png, region))
        if region != run_e2e.GREETER_CARD:
            return NOISE
        if png == "g.png":
            return [("Select", 538, 486, 40, 11), ("user...", 583, 488, 38, 8)]
        return [("tester", 594, 437, 38, 12)]

    clicks = []

    class Qmp:
        def run(self, *cmds):
            clicks.append(cmds)

    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(ocr, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr, "words", words)
    run_e2e.pick_greeter_user(lambda name: name, Qmp(), "g.png")
    assert len(clicks) == 2, f"the greeter got {len(clicks)} clicks; reads: {reads}"
    assert ("g.png", run_e2e.GREETER_CARD) in reads


def test_a_region_read_gives_boxes_in_screen_pixels(monkeypatch):
    # tesseract TSV at scale 2: "Select" at (38, 236) in a crop that starts at (500, 255).
    tsv = "\t".join(["level", "page", "block", "par", "line", "word", "left", "top", "width", "height", "conf", "text"])
    tsv += "\n" + "\t".join(["5", "1", "1", "1", "1", "1", "76", "472", "80", "22", "90", "Select"]) + "\n"
    calls = []

    def run(cmd, **_k):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=tsv if cmd[0] == "tesseract" else "")

    monkeypatch.setattr(ocr.subprocess, "run", run)
    found = ocr.words("x.png", region=(500, 255, 640, 400))
    assert found == [("Select", 538, 491, 40, 11)]
    assert "crop=640:400:500:255," in calls[0][calls[0].index("-vf") + 1]
