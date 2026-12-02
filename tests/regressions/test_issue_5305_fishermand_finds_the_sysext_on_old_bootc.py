"""tunaOS#5305: on sailfin (openSUSE Tumbleweed) fishermand found no medium-sysinstall sysext.

Run 46800165385 (sailfin:gnome, built with #5297 and #5298): the live session
reached gnome-setup, which showed "No Usable Disks Detected". The guest journal
of both legs had `medium-fishermand: /usr/libexec/medium-sysinstall/systemd-repart
is missing and no medium-sysinstall.raw was found`. The build log placed the
image at `state/deploy/<id>/var/lib/extensions/medium-sysinstall.raw`, a
symlink into `state/os/default/var`, the same place as flounder-sid:gnome,
where fishermand found it at `/sysroot/state/os/default/var/...`.

The difference is bootc. sailfin installs the openSUSE package, bootc 1.15.2.
The live entry's setup-root-conf.toml sets `[root] transient = true`, and 1.15.2
mounts /sysroot (and /etc, /var) on the composefs root *under* the transient
overlay, so the running system sees an empty /sysroot. bootc 1.16 (commit
1692bb85a1, "Refactor overlay_transient to return detached fd") mounts them on
the overlay; flounder, grouper and marlin build bootc 1.16.10 or later.

The wrapper now falls back to the root file system named by root= on the
kernel command line: it mounts it read-only and takes the image from its state
var.

Falsification: behavioural. The test runs the real wrapper with an empty
/sysroot and /var (the 1.15.2 live boot), a root=UUID= argument, and a fake
`mount`. Remove the fallback and the wrapper exits 1 with "no
medium-sysinstall.raw was found" (test fails).
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WRAPPER = ROOT / "installer-medium/live/usr/libexec/medium-fishermand"


def _fake_mount(tmp_path: Path) -> Path:
    """A `mount` that records its arguments and lays the sysext tree at the target."""
    fake = tmp_path / "mount"
    fake.write_text(
        "#!/bin/sh\n"
        f'echo "$@" >>{tmp_path}/mount-calls\n'
        "for last; do :; done\n"
        'case "$*" in *squashfs*)\n'
        '  mkdir -p "$last/usr/libexec/medium-sysinstall" "$last/usr/lib64/medium-sysinstall"\n'
        '  printf "#!/bin/sh\\n" >"$last/usr/libexec/medium-sysinstall/systemd-repart"\n'
        '  chmod +x "$last/usr/libexec/medium-sysinstall/systemd-repart" ;;\n'
        "esac\n"
    )
    fake.chmod(0o755)
    return fake


def _run(tmp_path: Path, cmdline: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "cmdline").write_text(cmdline + "\n")
    dev = tmp_path / "dev"
    (dev / "disk/by-uuid").mkdir(parents=True, exist_ok=True)
    (dev / "disk/by-uuid/3f70-root").write_text("")
    # What the medium root holds: bootc's state var with the placed image.
    root_mnt = tmp_path / "medium-root"
    raw = root_mnt / "state/os/default/var/lib/extensions/medium-sysinstall.raw"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(b"x")
    daemon = tmp_path / "fishermand"
    daemon.write_text(f'#!/bin/sh\necho "$PATH" >{tmp_path}/path\n')
    daemon.chmod(0o755)
    # /sysroot and /var as the 1.15.2 live boot leaves them: empty.
    (tmp_path / "sysroot").mkdir()
    (tmp_path / "var").mkdir()
    return subprocess.run(
        [str(WRAPPER)],
        env={
            **os.environ,
            "MEDIUM_FISHERMAND_BIN": str(daemon),
            "MEDIUM_MOUNT": str(_fake_mount(tmp_path)),
            "MEDIUM_SYSINSTALL_DIR": str(tmp_path / "absent"),
            "MEDIUM_SYSEXT_MOUNT": str(tmp_path / "ext"),
            "MEDIUM_VAR_EXTENSIONS": str(tmp_path / "var"),
            "MEDIUM_SYSROOT": str(tmp_path / "sysroot"),
            "MEDIUM_ROOT_MOUNT": str(root_mnt),
            "MEDIUM_CMDLINE": str(tmp_path / "cmdline"),
            "MEDIUM_DEV": str(dev),
        },
        capture_output=True,
        text=True,
    )


def test_wrapper_takes_the_sysext_from_the_root_named_by_root_karg(tmp_path):
    r = _run(tmp_path, "composefs=abc rw root=UUID=3f70-root ro tunaos.live")
    assert r.returncode == 0, r.stderr
    calls = (tmp_path / "mount-calls").read_text().splitlines()
    assert calls[0] == f"-o ro {tmp_path}/dev/disk/by-uuid/3f70-root {tmp_path}/medium-root"
    raw = tmp_path / "medium-root/state/os/default/var/lib/extensions/medium-sysinstall.raw"
    assert calls[1] == f"-t squashfs -o ro,loop {raw} {tmp_path}/ext"
    assert (tmp_path / "path").read_text().startswith(f"{tmp_path}/ext/usr/libexec/medium-sysinstall:")


def test_wrapper_still_refuses_without_a_root_karg(tmp_path):
    r = _run(tmp_path, "composefs=abc ro tunaos.live")
    assert r.returncode != 0
    assert "no medium-sysinstall.raw was found" in r.stderr
    assert not (tmp_path / "mount-calls").exists()
