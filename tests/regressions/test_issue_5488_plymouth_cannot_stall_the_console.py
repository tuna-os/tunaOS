"""tunaOS#5488: plymouthd's key read must not block, or the boot stops after switch-root.

What shipped: every Icefish image. About one boot in 40 stopped after
"Starting Switch Root..." with nothing more on the console. sysrq-t of a
stalled boot (run 47514549526, job 145657066357) showed plymouthd in
n_tty_read and PID 1 in n_tty_write via redirected_tty_write. plymouthd holds
/dev/console with TIOCCONS (--attach-to-session), sets its tty fds blocking,
and reads key input with a poll, then a blocking read()
(ply_buffer_append_from_fd). After switch-root PID 1 queries the console
size; the VT answers into the same tty, and PID 1 reads or flushes the answer
first. plymouthd's read then waits for a key, it stops draining the console,
and PID 1 blocks on its next console write. A key press on the VT resumed all
4 stalled boots of runs 47509716712 and 47514549526.

What the test holds: the image's plymouth is built with
icefish/patches/plymouth-nonblocking-input-read.patch, and that patch puts the
fd in O_NONBLOCK before the read() of ply_buffer_append_from_fd and restores
the flags after it. The build-icefish.yml boot loop (dispatch, boot_loop=true)
measures the effect: its `unpatched` arm is the same image without the patch.

Falsification: structural. Remove the boot.plymouth.package override from
icefish/modules/icefish-base.nix, or drop the F_SETFL lines from the patch,
and the matching test fails.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "icefish" / "modules" / "icefish-base.nix"
PATCH = ROOT / "icefish" / "patches" / "plymouth-nonblocking-input-read.patch"
FLAKE = ROOT / "flake.nix"


def _new_side_of_hunks(patch: str, path: str) -> list[str]:
    """The lines of the patched file that the hunks for `path` show."""
    lines: list[str] = []
    current = None
    for line in patch.splitlines():
        if line.startswith("+++ "):
            current = line[4:].split("\t")[0].removeprefix("b/")
            continue
        if current != path or line.startswith(("--- ", "@@")):
            continue
        if line.startswith((" ", "+")):
            lines.append(line[1:])
    return lines


def test_the_image_builds_plymouth_with_the_patch():
    src = BASE.read_text(encoding="utf-8")
    m = re.search(r"boot\.plymouth\.package\s*=(.*?);\n\s*boot\.", src, re.S)
    assert m, "icefish-base.nix does not set boot.plymouth.package"
    assert f"../patches/{PATCH.name}" in m.group(1), (
        "boot.plymouth.package does not apply the non-blocking read patch"
    )
    assert PATCH.is_file()


def test_the_key_read_is_non_blocking():
    new = _new_side_of_hunks(PATCH.read_text(encoding="utf-8"), "src/libply/ply-buffer.c")
    assert new, "the patch does not change src/libply/ply-buffer.c"
    reads = [i for i, l in enumerate(new) if re.search(r"\bread\s*\(\s*fd\b", l)]
    assert len(reads) == 1, "expected the one read(fd, ...) of ply_buffer_append_from_fd"
    read = reads[0]
    before = "\n".join(new[:read])
    after = "\n".join(new[read + 1 :])
    assert re.search(r"F_SETFL,\s*flags\s*\|\s*O_NONBLOCK", before), (
        "the fd is not put in O_NONBLOCK before the read"
    )
    assert re.search(r"F_SETFL,\s*flags\s*\)", after), (
        "the fd flags are not restored after the read"
    )
    # The read the hunk changes is the one after the has-data poll.
    assert "ply_fd_has_data (fd)" in before


def test_the_boot_loop_can_measure_the_unpatched_image():
    src = FLAKE.read_text(encoding="utf-8")
    m = re.search(r"unpatched\s*=(.*?)\n\s*debug\s*=", src, re.S)
    assert m, "flake.nix bootLoopArms has no unpatched arm"
    assert "boot.plymouth.package" in m.group(1) and "mkForce" in m.group(1)
