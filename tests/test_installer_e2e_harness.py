"""Installer e2e harness units run without KVM or root (tunaOS#4910).

Falsification: a QMP click outside the tablet range, a guest dump that is
not a node list passing validation, a lane without `restrict=on` calling
itself offline, a bootc digest read from the wrong deployment, or a
`--dry-run` that creates files all fail this module.
"""

import hashlib
import importlib.util
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import tempfile
import time
import types
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
E2E = ROOT / "scripts/installer-e2e"


def load(name):
    """Load a scripts/installer-e2e module once; reuse it after that."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, E2E / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


atspi_match = load("atspi_match")
qmp_input = load("qmp_input")
tree_dump = load("tree_dump")
stages = load("stages")
fisherman_mock = load("fisherman_mock")
ocr_fallback = load("ocr_fallback")
proposed_hostname = load("proposed_hostname")
evidence_checks = load("evidence_checks")
driver_mod = load("driver")
qmp_client = load("qmp_client")
keyboard_lane = load("keyboard_lane")
qemu_cmd = load("qemu_cmd")
guest_checks = load("guest_checks")
stage_walkers = load("stage_walkers")
run_e2e = load("run_e2e")
Page = atspi_match.Page
Driver = driver_mod.Driver
DriverError = driver_mod.DriverError


def test_abs_move_maps_corners_to_tablet_range():
    low = qmp_input.abs_move(-5, -5)["arguments"]["events"]
    high = qmp_input.abs_move(99999, 99999)["arguments"]["events"]
    assert [e["data"]["value"] for e in low] == [0, 0]
    assert [e["data"]["value"] for e in high] == [32767, 32767]


def test_click_is_move_press_release_in_order():
    cmds = qmp_input.click_at(640, 400)
    assert len(cmds) == 3
    assert cmds[0]["execute"] == "input-send-event"
    assert cmds[1]["arguments"]["events"][0]["data"]["down"] is True
    assert cmds[2]["arguments"]["events"][0]["data"]["down"] is False


def test_click_node_centers_on_the_node_and_rejects_missing_extents():
    node = {"name": "Next", "ext": [100, 100, 200, 40]}
    x, y = qmp_input.node_center(node)
    assert (x, y) == (200, 120)
    with pytest.raises(ValueError):
        qmp_input.click_node({"name": "Next", "ext": None})


def test_parse_tree_accepts_fixtures_and_rejects_the_rest(tmp_path):
    raw = (ROOT / "tests/fixtures/installer-e2e/disk-page.json").read_text()
    assert len(tree_dump.parse_tree(raw)) == 6
    with pytest.raises(ValueError, match="not JSON"):
        tree_dump.parse_tree("{nope")
    with pytest.raises(TypeError):
        tree_dump.parse_tree(json.dumps({"name": "x"}))
    with pytest.raises(TypeError):
        tree_dump.parse_tree(json.dumps(["ok", 7]))
    with pytest.raises(ValueError, match="misses keys"):
        tree_dump.parse_tree(json.dumps([{"name": "x"}]))


def test_ssh_dump_command_names_port_key_and_app():
    cmd = tree_dump.ssh_dump_command(2222, "/tmp/key", "installer")
    assert "-p" in cmd and "2222" in cmd and "/tmp/key" in cmd
    assert cmd[-1].endswith("dump installer")


def test_offline_lane_keeps_the_ssh_forward_but_drops_egress():
    assert "restrict=on" in run_e2e.build_netdev(2222, offline=True)
    assert "hostfwd" in run_e2e.build_netdev(2222, offline=True)
    assert "restrict=on" not in run_e2e.build_netdev(2222, offline=False)


def test_cdrom_lane_uses_media_cdrom_usb_lane_uses_usb_storage(tmp_path):
    cd = run_e2e.build_qemu_cmd("m.iso", "t.qcow2", tmp_path, 2222, "cdrom", "/code.fd")
    assert "-cdrom" in cd and "usb-storage" not in " ".join(cd)
    usb = run_e2e.build_qemu_cmd(
        "m.iso", "t.qcow2", tmp_path, 2222, "usb", "/code.fd", tpm_sock="/tmp/tpm.sock"
    )
    flat = " ".join(usb)
    assert "usb-storage" in flat and "tpm-crb" in flat
    with pytest.raises(ValueError):
        run_e2e.build_qemu_cmd("m.iso", "t.qcow2", tmp_path, 2222, "nvme", "/code.fd")


def test_bootc_digest_reads_the_booted_deployment():
    status = json.dumps(
        {
            "status": {
                "deployments": [
                    {"digest": "sha256:old", "booted": False},
                    {"digest": "sha256:new", "booted": True},
                ]
            }
        }
    )
    assert run_e2e.bootc_digest(status) == "sha256:new"
    with pytest.raises(DriverError):
        run_e2e.bootc_digest(json.dumps({"status": {"deployments": []}}))
    with pytest.raises(DriverError):
        run_e2e.bootc_digest("not json")


def test_plan_adds_live_file_assert_on_btrfs_and_todo_on_xfs():
    assert len(stages.stage_ids()) == 7
    btrfs = stages.plan_for_cell({"filesystem": "btrfs"})
    install = next(s for s in btrfs if s["id"] == "install")
    assert any("survives" in c for c in install["checks"])
    xfs = stages.plan_for_cell({"filesystem": "xfs"})
    setup = next(s for s in xfs if s["id"] == "first-boot-setup")
    assert any("TODO" in c for c in setup["checks"])
    # #4909: a soft reboot keeps the live command line. The installed boot
    # must not carry a live argument.
    assert stages.EL10_CMDLINE_CHECK in setup["checks"]
    plain = stages.plan_for_cell({"filesystem": "ext4"})
    assert plain == [dict(s, checks=list(s["checks"])) for s in stages.STAGES]


@pytest.mark.parametrize(
    "cmdline,want",
    [
        ("BOOT_IMAGE=/x root=UUID=1 ro tunaos.live quiet", ["tunaos.live"]),
        ("ro utah.live=1 rd.live.image", ["utah.live=1", "rd.live.image"]),
        ("root=live:CDLABEL=x", ["root=live:CDLABEL=x"]),
        # An installed encrypted root legitimately names rd.luks.uuid.
        ("BOOT_IMAGE=/x root=UUID=1 rd.luks.uuid=luks-1 ro quiet", []),
        ("BOOT_IMAGE=/x root=UUID=1 ro quiet rhgb", []),
    ],
)
def test_live_kernel_args_reads_the_live_entry_arguments(cmdline, want):
    assert run_e2e.live_kernel_args(cmdline) == want


def test_installed_boot_with_a_live_argument_fails_first_boot(monkeypatch):
    """The soft-reboot path must not boot the installed system as live."""
    seen = []

    def fake_ssh(port, key, command, user="root", timeout=120):
        seen.append(command)
        return 0, "BOOT_IMAGE=/x root=UUID=1 ro tunaos.live quiet\n"

    monkeypatch.setattr(run_e2e, "ssh_run", fake_ssh)
    args = types.SimpleNamespace(filesystem="xfs", ssh_port=2222, ssh_key="id")
    result = run_e2e.apply_el10_cmdline_check(args, {"id": "first-boot-setup", "status": "pass"})
    assert result["status"] == "fail"
    assert result["live_kernel_args"] == ["tunaos.live"]
    assert "live kernel arguments" in result["error"]
    assert any("cat /proc/cmdline" in c for c in seen)


def test_a_clean_installed_cmdline_keeps_the_result(monkeypatch):
    monkeypatch.setattr(
        run_e2e, "ssh_run",
        lambda *a, **k: (0, "BOOT_IMAGE=/x root=UUID=1 ro quiet rhgb\n"),
    )
    args = types.SimpleNamespace(filesystem="xfs", ssh_port=2222, ssh_key="id")
    result = run_e2e.apply_el10_cmdline_check(args, {"id": "first-boot-setup", "status": "pass"})
    assert result["status"] == "pass"
    assert result["live_kernel_args"] == []


def test_non_xfs_cells_do_not_run_the_cmdline_check(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("an ext4 cell must not read the installed cmdline")

    monkeypatch.setattr(run_e2e, "ssh_run", forbidden)
    args = types.SimpleNamespace(filesystem="ext4", ssh_port=2222, ssh_key="id")
    result = {"id": "first-boot-setup", "status": "pass"}
    assert run_e2e.apply_el10_cmdline_check(args, result) is result


def test_mock_scenarios_cover_the_spec_list():
    assert set(fisherman_mock.SCENARIOS) >= {"happy-tpm", "rst-present", "requirements-uefi"}
    cmd = fisherman_mock.mock_command("happy-tpm")
    assert "--mock" in cmd and "happy-tpm" in " ".join(cmd)
    with pytest.raises(ValueError):
        fisherman_mock.mock_command("no-such-scenario")


def test_ocr_fallback_keys_and_readability_gate():
    assert ocr_fallback.keys_for("no-such-page") == ()
    assert ocr_fallback.keys_for("welcome")
    assert ocr_fallback.readable("Install TunaOS to the target disk now")
    assert not ocr_fallback.readable("xq zj 1t")
    assert ocr_fallback.ocr_text("/nonexistent-frame.png") == ""


def wait_nodes(pages):
    """A dump callable serving one node list per poll from `pages`."""
    state = {"i": 0}

    def dump(app):
        i = min(state["i"], len(pages) - 1)
        state["i"] += 1
        return pages[i]

    return dump


def test_driver_waits_for_the_wanted_page():
    waiting = [{"name": "Welcome", "role": "label", "states": ["showing"]}]
    disk = [{"name": "Install Location", "role": "heading", "states": ["showing"]}]
    clicks = []
    driver = Driver(wait_nodes([waiting, disk]), clicks.append, poll_interval=0)
    assert driver.wait_for("app", Page.DISK, timeout=5) is Page.DISK


def test_driver_raises_on_failure_before_done():
    failed = [{"name": "Installation failed", "role": "label", "states": ["showing"]}]
    driver = Driver(wait_nodes([failed]), lambda cmds: None, poll_interval=0)
    with pytest.raises(DriverError, match="failed"):
        driver.wait_for("app", Page.COMPLETE, timeout=5)


def test_driver_timeout_reports_the_stuck_page():
    waiting = [{"name": "Welcome", "role": "label", "states": ["showing"]}]
    shots = []
    driver = Driver(wait_nodes([waiting]), lambda cmds: None, shots.append, poll_interval=0)
    with pytest.raises(DriverError, match="timed out"):
        driver.wait_for("app", Page.DISK, timeout=0.01)
    assert shots == ["stuck"]


def test_matrix_lists_promoted_cells_with_input_paths():
    proc = subprocess.run(
        [sys.executable, str(E2E / "matrix.py")],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0
    include = json.loads(proc.stdout)["include"]
    by_cell = {row["cell"]: row for row in include}
    assert by_cell["albacore:gnome"]["filesystem"] == "xfs"
    # Every installer has an accessibility tree, also on COSMIC and Niri.
    assert {row["input"] for row in include} == {"atspi"}
    assert by_cell["albacore:gnome"]["input"] == "atspi"
    assert by_cell["tromso:kde"]["filesystem"] == "ext4"
    assert by_cell["tromso:kde"]["secure_boot"] == "tunaos-key"
    assert by_cell["tromso:kde"]["image"] == "ghcr.io/tuna-os/tromso:latest"
    assert all(":" not in row["tag"] for row in include)


def test_qemu_cmd_swaps_display_for_virgl_cells():
    with tempfile.TemporaryDirectory() as work:
        vga = run_e2e.build_qemu_cmd("m.iso", "t.qcow2", work, 2222, "cdrom", "/code.fd")
        assert "-vga" in vga and "virtio-vga-gl" not in " ".join(vga)
        gl = run_e2e.build_qemu_cmd("m.iso", "t.qcow2", work, 2222, "cdrom", "/code.fd", virgl=True)
        assert "virtio-vga-gl" in " ".join(gl) and "-vga" not in gl
        assert gl[gl.index("-vnc") + 1] == f"unix:{work}/vnc.sock"
        assert "-vnc" not in vga
        # GPU cells: OVMF with its variables in RAM, no pflash store (a
        # pflash write ran virgl off QEMU's main thread, run 46172959439).
        assert gl[gl.index("-bios") + 1] == run_e2e.OVMF_RAM_VARS
        assert not any("if=pflash" in a for a in gl)
        assert any("if=pflash" in a for a in vga) and "-bios" not in vga


def test_the_recovery_key_comes_from_the_clipboard_only_when_it_has_the_key_shape(monkeypatch):
    args = type("Args", (), {"ssh_port": 2222, "ssh_key": "id"})()
    key = "nurtvlng-iggbnehr-cfiuufgu-cdbtuvcn-fjvkhctn-ekjtbcdf-bervldkf-cniudidf"
    monkeypatch.setattr(run_e2e, "guest_wl_paste", lambda _a: "/usr/bin/wl-paste")
    replies = iter([(0, key), (0, "some other text"), (1, "")])
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: next(replies))
    assert run_e2e.clipboard_key(args) == key
    assert run_e2e.clipboard_key(args) is None
    assert run_e2e.clipboard_key(args) is None
    assert "/usr/bin/wl-paste --no-newline" in run_e2e.clipboard_read("/usr/bin/wl-paste")
    # No wl-paste in the guest and none to copy in: no key, no SSH read.
    monkeypatch.setattr(run_e2e, "guest_wl_paste", lambda _a: None)
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError))
    assert run_e2e.clipboard_key(args) is None


def test_a_guest_without_wl_paste_gets_the_runners_copy_only_when_it_runs(monkeypatch, tmp_path):
    """bonito:cosmic has no wl-clipboard (run 46200071843): the runner's
    wl-paste is copied in, and kept only when its libraries resolve."""
    args = type("Args", (), {"ssh_port": 2222, "ssh_key": "id"})()
    binary = tmp_path / "wl-paste"
    binary.write_bytes(b"\x7fELF fake")
    monkeypatch.setattr(run_e2e.shutil, "which", lambda _n: str(binary))
    # The image has its own: no copy.
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (0, "/usr/bin/wl-paste\n"))
    monkeypatch.setattr(run_e2e.subprocess, "run", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError))
    assert run_e2e.guest_wl_paste(args) == "/usr/bin/wl-paste"
    # None in the image: the copy goes over SSH stdin and is used when it runs.
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (1, ""))
    sent, result = [], {"rc": 0}

    def fake_run(argv, **kw):
        sent.append((argv[-1], kw["input"]))
        return type("P", (), {"returncode": result["rc"]})()

    monkeypatch.setattr(run_e2e.subprocess, "run", fake_run)
    assert run_e2e.guest_wl_paste(args) == run_e2e.GUEST_WL_PASTE
    assert sent[-1] == (run_e2e.GUEST_WL_PASTE_INSTALL, b"\x7fELF fake")
    assert "ldd" in run_e2e.GUEST_WL_PASTE_INSTALL and "rm -f" in run_e2e.GUEST_WL_PASTE_INSTALL
    # A copy whose libraries do not resolve is removed in the guest: no reader.
    result["rc"] = 1
    assert run_e2e.guest_wl_paste(args) is None
    # No wl-paste on the runner either.
    monkeypatch.setattr(run_e2e.shutil, "which", lambda _n: None)
    assert run_e2e.guest_wl_paste(args) is None


def test_the_guest_install_line_keeps_only_a_copy_that_runs(tmp_path):
    """GUEST_WL_PASTE_INSTALL run in a shell with an ldd that reports a
    missing library: the copy is removed and the line fails."""
    stubs = tmp_path / "bin"
    stubs.mkdir()
    target = tmp_path / "wl-paste-copy"
    line = run_e2e.GUEST_WL_PASTE_INSTALL.replace(run_e2e.GUEST_WL_PASTE, str(target))
    for missing, want in ((True, 1), (False, 0)):
        (stubs / "ldd").write_text("#!/bin/sh\n" + ("echo 'libwayland-client.so.0 => not found'\n" if missing else "echo ok\n"))
        (stubs / "ldd").chmod(0o755)
        proc = subprocess.run(
            ["/bin/sh", "-c", line], input=b"#!/bin/sh\nexit 0\n", env={"PATH": f"{stubs}:/usr/bin:/bin"},
            capture_output=True, check=False,
        )
        assert proc.returncode == want
        assert target.exists() is (not missing)


def test_a_changed_boot_id_is_how_a_handoff_reboot_shows(monkeypatch):
    args = type("Args", (), {"ssh_port": 2222, "ssh_key": "id"})()
    replies = iter([(0, "aaaa\n"), (255, "")])
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: next(replies))
    assert run_e2e.guest_boot_id(args) == "aaaa"
    assert run_e2e.guest_boot_id(args) is None


def _fake_vnc_server(path, width, height, pixels, extra=b""):
    """A one-client RFB 3.8 server: no auth, one raw rectangle per update."""
    import threading

    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(1)

    def serve():
        conn, _ = server.accept()
        with conn:
            conn.sendall(b"RFB 003.008\n")
            conn.recv(12)
            conn.sendall(b"\x01\x01")
            conn.recv(1)
            conn.sendall(b"\0\0\0\0")
            conn.recv(1)
            name = b"QEMU"
            conn.sendall(
                width.to_bytes(2, "big") + height.to_bytes(2, "big") + bytes(16)
                + len(name).to_bytes(4, "big") + name
            )
            got = b""
            while len(got) < 20 + 8 + 10:  # SetPixelFormat, SetEncodings, request
                got += conn.recv(64)
            rect = (0).to_bytes(4, "big") + width.to_bytes(2, "big") + height.to_bytes(2, "big")
            conn.sendall(extra + b"\x00\x00\x00\x01" + rect + bytes(4) + pixels)
        server.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return thread


def test_vnc_screendump_writes_the_frame_as_ppm(tmp_path):
    # 2x1 pixels, B G R X: red, then blue. A bell and a cut text come first.
    pixels = bytes([0, 0, 255, 0, 255, 0, 0, 0])
    extra = b"\x02" + b"\x03" + bytes(3) + (2).to_bytes(4, "big") + b"hi"
    sock = tmp_path / "vnc.sock"
    thread = _fake_vnc_server(sock, 2, 1, pixels, extra)
    run_e2e.vnc_screendump(sock, tmp_path / "s.ppm", timeout=10)
    thread.join(10)
    assert (tmp_path / "s.ppm").read_bytes() == b"P6\n2 1\n255\n" + bytes([255, 0, 0, 0, 0, 255])


def test_a_gl_scanout_screenshot_comes_from_the_vnc_socket(tmp_path, monkeypatch):
    qmp = run_e2e.Qmp(tmp_path / "qmp.sock")

    def no_surface(*_cmds):
        raise run_e2e.DriverError("QMP screendump: {'class': 'GenericError', 'desc': 'no surface'}")

    monkeypatch.setattr(qmp, "run", no_surface)
    grabbed = []
    monkeypatch.setattr(qmp_client, "vnc_screendump", lambda sock, ppm: grabbed.append((sock, ppm)))
    with pytest.raises(run_e2e.DriverError):
        qmp.screendump(tmp_path / "a.ppm")  # no VNC socket: the QMP error stands
    (tmp_path / "vnc.sock").touch()
    qmp.screendump(tmp_path / "b.ppm")
    assert grabbed == [(tmp_path / "vnc.sock", tmp_path / "b.ppm")]


def test_no_kvm_forces_tcg_even_when_kvm_is_usable(monkeypatch):
    monkeypatch.setattr(run_e2e.os, "access", lambda *_a: True)
    monkeypatch.setattr(run_e2e.Path, "exists", lambda _self: True)
    assert run_e2e.kvm_args() == ["-accel", "kvm", "-cpu", "host"]
    assert run_e2e.kvm_args(kvm=False) == ["-accel", "tcg", "-cpu", "max"]
    with tempfile.TemporaryDirectory() as work:
        cmd = run_e2e.build_qemu_cmd("m.iso", "t.qcow2", work, 2222, "cdrom", "/code.fd", kvm=False)
    assert cmd[cmd.index("-accel") + 1] == "tcg"


def test_matrix_grid_lists_plain_desktop_amd64_cells():
    proc = subprocess.run(
        [sys.executable, str(E2E / "matrix.py"), "--grid"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    cells = {row["cell"] for row in json.loads(proc.stdout)["include"]}
    supported = subprocess.run(
        [sys.executable, str(E2E / "matrix.py"), "--supported"],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    every = {row["cell"] for row in json.loads(supported.stdout)["include"]}
    # Every promoted plain cell is in the grid, unpromoted plain cells too.
    assert {"albacore:gnome", "bonito:kde", "tromso:kde"} <= cells
    assert cells < every
    # A hardware suffix is not a grid column: a VM cannot test it.
    assert not any("-" in cell.partition(":")[2] for cell in cells)
    assert {"bonito:gnome-nvidia", "albacore:kde-hwe"} <= every - cells


def test_matrix_marks_gpu_cells_for_the_virgl_path():
    matrix_mod = load("matrix")
    assert matrix_mod.gpu_for("cosmic") and matrix_mod.gpu_for("niri")
    assert not matrix_mod.gpu_for("gnome") and not matrix_mod.gpu_for("kde")
    # xfwl4 on Brussels needs it, LightDM/X11 bonito:xfce does not.
    assert matrix_mod.gpu_for("xfce", "brussels:xfce")
    assert not matrix_mod.gpu_for("xfce", "bonito:xfce") and not matrix_mod.gpu_for("xfce")
    # EL10 XFCE is xfwl4 under greetd, so it needs virgl too; Fedora XFCE is X11.
    el10 = matrix_mod.el10_variants(tomllib.load((ROOT / "tunaos.toml").open("rb")))
    assert {"yellowfin", "albacore", "skipjack"} <= el10 and "bonito" not in el10
    assert matrix_mod.gpu_for("xfce", "yellowfin:xfce", el10)
    assert not matrix_mod.gpu_for("xfce", "bonito:xfce", el10)
    assert not matrix_mod.gpu_for("gnome", "yellowfin:gnome", el10)


def test_a_gdm_user_list_is_told_by_not_listed(monkeypatch):
    # brussels:xfce no-TPM CD lane (run 46229607390): nobody logged in, two rows.
    monkeypatch.setattr(run_e2e.ocr_fallback, "ocr_available", lambda: True)
    rows = [("XFCE", 480, 290, 60, 20), ("User", 545, 290, 40, 20), ("tester", 480, 385, 60, 20),
            ("Not", 474, 450, 30, 20), ("listed?", 510, 450, 50, 20)]
    monkeypatch.setattr(run_e2e.ocr_fallback, "words", lambda _png: rows)
    assert run_e2e.greeter_lists_users("g.png")
    monkeypatch.setattr(run_e2e.ocr_fallback, "words", lambda _png: rows[:3])
    assert not run_e2e.greeter_lists_users("g.png")
    assert not run_e2e.greeter_lists_users(None)


def test_gdm_user_rank_follows_the_uid_of_the_listed_accounts():
    # brussels:xfce run 46274988841: GDM listed only tester; the keys "down"
    # moved to "Not listed?" and the password became the user name.
    only = "active\nroot:x:0:0::/root:/bin/bash\ngdm:x:60578:60578::/x:/usr/bin/nologin\ntester:x:1000:1000::/home/tester:/bin/bash\n"
    assert run_e2e.gdm_user_rank(only) == 0
    two = only + "xfce:x:999:999::/home/xfce:/bin/bash\nother:x:1000:1000::/h:/bin/bash\n"
    assert run_e2e.gdm_user_rank(two) == 1  # other (1000) and tester (1000): tester sorts after other
    image = "active\nxfce:x:1000:1000::/home/xfce:/bin/bash\ntester:x:1001:1001::/home/tester:/bin/bash\n"
    assert run_e2e.gdm_user_rank(image) == 1
    assert run_e2e.gdm_user_rank("inactive\n") == 0


def test_other_seat_sessions_names_only_the_image_accounts_user_session():
    # brussels:xfce installed (run 46065150653): the image's "xfce" account is
    # logged in on seat0 next to the greeter and the tester account.
    listing = (
        " 1 1000 xfce seat0 692 user tty2 no -\n"
        " 2 1000 xfce -     742 manager - no -\n"
        " c3 60578 gdm-greeter seat0 898 greeter tty1 yes -\n"
        " 4 1001 tester seat0 900 user tty3 no -\n"
    )
    assert run_e2e.other_seat_sessions(listing) == ["1"]
    assert run_e2e.other_seat_sessions(" c3 60578 sddm seat0 898 greeter tty1 yes -\n") == []


def test_compare_paths_writes_stages_and_notes_missing_baseline(tmp_path):
    compare = load("compare_paths")
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    (evidence / "cdrom-stages.json").write_text(
        json.dumps({"boot": "cdrom", "code": 0, "stages": [{"id": "live-boot", "status": "pass"}]})
    )
    medium = tmp_path / "medium.iso"
    medium.write_bytes(b"0" * 64)
    summary = tmp_path / "summary.md"
    out = tmp_path / "comparison.json"
    assert (
        compare.main(
            [
                "--evidence",
                str(evidence),
                "--medium",
                str(medium),
                "--out",
                str(out),
                "--summary",
                str(summary),
            ]
        )
        == 0
    )
    data = json.loads(out.read_text())
    assert data["medium_bytes"] == 64
    assert data["stages"]["cdrom"][0]["status"] == "pass"
    assert data["baseline"] is None
    assert "baseline: none found" in summary.read_text()


def test_driver_names_the_missing_control():
    driver = Driver(wait_nodes([[]]), lambda cmds: None, poll_interval=0)
    with pytest.raises(DriverError, match="no sensitive"):
        driver.click_named("app", "Install", role="push button")


def test_recovery_key_value_returns_the_key_or_none():
    nodes = json.loads((ROOT / "tests/fixtures/installer-e2e/recovery-key-page.json").read_text())
    driver = Driver(wait_nodes([nodes]), lambda cmds: None, poll_interval=0)
    assert driver.recovery_key_value("app").count("-") == 7
    empty = Driver(wait_nodes([[]]), lambda cmds: None, poll_interval=0)
    assert empty.recovery_key_value("app") is None


def test_dry_run_lists_both_boots_and_touches_nothing(tmp_path):
    work = tmp_path / "e2e-out"
    proc = subprocess.run(
        [
            sys.executable,
            str(E2E / "run_e2e.py"),
            "--dry-run",
            "--cell",
            "tromso:kde",
            "--medium",
            "medium.iso",
            "--work",
            str(work),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0
    assert "boot cdrom" in proc.stdout and "boot usb" in proc.stdout
    assert "stage switch-rollback" in proc.stdout
    assert not work.exists()


def test_dry_run_reports_lifecycle_digests(tmp_path, capsys):
    rc = run_e2e.main(
        [
            "--dry-run",
            "--cell",
            "tromso:kde",
            "--medium",
            "medium.iso",
            "--work",
            str(tmp_path / "out"),
            "--baseline",
            "sha256:base",
            "--candidate",
            "sha256:cand",
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "baseline=sha256:base candidate=sha256:cand" in out


def test_ocr_text_classifier_fails_before_done():
    assert ocr_fallback.classify_text("Installation failed on vda") is Page.FAILURE
    assert ocr_fallback.classify_text("Restart System now") is Page.COMPLETE
    assert ocr_fallback.classify_text("show your Recovery Key below") is Page.RECOVERY_KEY
    assert ocr_fallback.classify_text("Installing files to vda") is Page.PROGRESS
    assert ocr_fallback.classify_text("") is Page.WAIT


def test_snapshot_names_the_insensitive_control():
    nodes = [
        {"name": "Install", "role": "push button", "states": ["showing"]},
        {"name": "tip", "role": "label", "states": ["showing", "sensitive"]},
    ]
    lines = tree_dump.summarize(nodes)
    assert any("Install" in line and "sensitive=False" in line for line in lines)
    assert atspi_match.is_showing(nodes[0])
    assert not atspi_match.is_sensitive(nodes[0])
    assert atspi_match.is_sensitive(nodes[1])


def test_no_atspi_dry_run_selects_the_ocr_path(tmp_path, capsys):
    rc = run_e2e.main(
        [
            "--dry-run",
            "--no-atspi",
            "--cell",
            "tromso:kde",
            "--medium",
            "medium.iso",
            "--work",
            str(tmp_path / "out"),
        ]
    )
    assert rc == 0
    assert "input=ocr-fallback" in capsys.readouterr().out


def test_atspi_dry_run_selects_the_matcher_path(tmp_path, capsys):
    rc = run_e2e.main(
        [
            "--dry-run",
            "--cell",
            "tromso:kde",
            "--medium",
            "medium.iso",
            "--work",
            str(tmp_path / "out"),
        ]
    )
    assert rc == 0
    assert "input=atspi" in capsys.readouterr().out


def test_dry_run_marks_the_el10_soft_reboot_todo(tmp_path):
    proc = subprocess.run(
        [
            sys.executable,
            str(E2E / "run_e2e.py"),
            "--dry-run",
            "--cell",
            "albacore:gnome",
            "--filesystem",
            "xfs",
            "--medium",
            "medium.iso",
            "--work",
            str(tmp_path / "out"),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0
    assert "TODO(#4908/#4909)" in proc.stdout


def test_list_stages_prints_all_seven():
    proc = subprocess.run(
        [sys.executable, str(E2E / "run_e2e.py"), "--list-stages"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0
    assert proc.stdout.split() == stages.stage_ids()


def test_ssh_access_comes_from_smbios_credentials_not_from_the_medium():
    """The medium ships no key: the harness passes it as system credentials."""
    import base64

    args = run_e2e.ssh_access_args("ssh-ed25519 AAAAC3Nza e2e\n")
    assert args[0::2] == ["-smbios"] * 3
    decoded = {}
    for value in args[1::2]:
        head, _, body = value.partition("=io.systemd.credential.binary:")
        assert head == "type=11,value"
        name, _, payload = body.partition("=")
        decoded[name] = base64.b64decode(payload).decode()
    assert "ssh-ed25519 AAAAC3Nza e2e" in decoded["tmpfiles.extra"]
    assert "AuthorizedKeysFile /etc/ssh/installer-e2e_authorized_keys" in decoded["tmpfiles.extra"]
    # sshd keeps the first value: a base that sets AuthorizedKeysFile before its
    # Include (Brussels) ignores the line above, so a command reads the key too.
    assert "AuthorizedKeysCommand /usr/bin/cat /etc/ssh/installer-e2e_authorized_keys" in decoded["tmpfiles.extra"]
    assert "AuthorizedKeysCommandUser root" in decoded["tmpfiles.extra"]
    # sshd keeps its StrictModes check: bonito:niri ships /etc 0755 since
    # tunaOS#5019 (it was 0775 and sshd refused every key).
    assert "StrictModes" not in decoded["tmpfiles.extra"]
    assert "Wants=sshd.service" in decoded["systemd.unit-dropin.multi-user.target"]
    assert decoded["ssh.ephemeral-authorized_keys-all"] == "ssh-ed25519 AAAAC3Nza e2e\n"
    with pytest.raises(run_e2e.DriverError):
        run_e2e.ssh_access_args("a\nb")


def test_firmware_is_two_pflash_drives_not_a_bios_file(tmp_path):
    """`-bios OVMF_CODE_4M.fd` cannot load (run 45557106112)."""
    cmd = run_e2e.build_qemu_cmd(
        "m.iso", "t.qcow2", tmp_path, 2222, "cdrom", "/code.fd", ovmf_vars="/work/vars.fd"
    )
    flat = " ".join(cmd)
    assert "-bios" not in cmd
    assert "if=pflash,format=raw,unit=0,readonly=on,file=/code.fd" in flat
    assert "if=pflash,format=raw,unit=1,file=/work/vars.fd" in flat


def test_a_dead_qemu_fails_the_ssh_wait_at_once():
    class Dead:
        returncode = 1

        def poll(self):
            return 1

    with pytest.raises(DriverError, match="QEMU exited with status 1"):
        run_e2e.wait_ssh(2222, "/nokey", timeout=600, vm=Dead())


def test_only_the_target_disk_without_the_live_karg_is_the_installed_system():
    """`bootc status` also answers in the live session: stage 6 needs proof."""
    live = "BOOT_IMAGE=/x root=UUID=1 ro tunaos.live\n/dev/sr0p2\n"
    assert not run_e2e.is_installed_system(live)
    # No live karg, but the root is the USB medium: still not the target.
    assert not run_e2e.is_installed_system("BOOT_IMAGE=/x root=UUID=1 rw\n/dev/sda2\n")
    assert run_e2e.is_installed_system("BOOT_IMAGE=/x root=UUID=1 rw\n/dev/vda3\n")
    assert run_e2e.is_installed_system("BOOT_IMAGE=/x rd.luks.uuid=2 rw\n/dev/mapper/luks-2\n")
    assert not run_e2e.is_installed_system("")


def test_walk_to_disk_clicks_through_the_pages_before_the_disk_page():
    button = {"name": "Next", "role": "button", "states": ["showing", "sensitive"], "path": "0",
              "ext": [10, 10, 80, 30], "text": ""}
    pages = [
        [dict(button), {"name": "Welcome", "role": "label", "states": ["showing"], "path": "1"}],
        [dict(button), {"name": "Keyboard", "role": "label", "states": ["showing"], "path": "1"}],
        [{"name": "Install Location", "role": "label", "states": ["showing"], "path": "1"}],
    ]
    state = {"at": 0}
    clicks = []

    def dump(_app):
        return pages[min(state["at"], len(pages) - 1)]

    def click(*commands):
        clicks.append(commands)
        state["at"] += 1

    drv = driver_mod.Driver(dump, click, poll_interval=0)
    assert run_e2e.walk_to_disk(drv, "setup", lambda _name: None, timeout=30) == 2


def test_resolve_app_falls_back_from_the_application_id_to_the_program_name():
    def dump(name):
        return [{"name": "x"}] if name == "setup" else []

    assert run_e2e.resolve_app(dump, "org.gnome.Nope", attempts=1, pause=0) == "setup"


def test_a_press_function_replaces_the_pointer_click():
    """Wayland gives no screen coordinates: extents [0, 0, 42, 42] for the
    Next button on the first real run (45594835162)."""
    node = {"name": "Next", "role": "button", "states": ["showing", "sensitive"], "path": "0.3.1",
            "ext": [0, 0, 42, 42], "text": ""}
    pressed, clicked = [], []
    drv = driver_mod.Driver(lambda _a: [node], clicked.append, press=lambda app, n: pressed.append((app, n["path"])))
    drv.click_primary("setup")
    assert pressed == [("setup", "0.3.1")] and clicked == []


def test_press_command_takes_only_a_node_path():
    cmd = tree_dump.ssh_press_command(2222, "/tmp/key", "setup", "0.3.1")
    assert cmd[-1].endswith("python3 - press setup 0.3.1")
    # The guest python takes the image's library environment when it has one.
    assert f"$(cat {tree_dump.GUEST_PYTHON_ENV} 2>/dev/null) python3" in cmd[-1]
    with pytest.raises(ValueError):
        tree_dump.ssh_press_command(2222, "/tmp/key", "setup", "0; reboot")


def test_walk_install_picks_the_disk_row_then_confirms():
    def node(name, role, path):
        return {"name": name, "role": role, "states": ["showing", "sensitive"], "path": path, "text": ""}

    pages = [
        [node("Select a Disk", "label", "0.1"), node("QEMU HARDDISK 64 GB", "list item", "0.2")],
        [node("Select a Disk", "label", "0.1"), node("Use Entire Disk", "button", "0.3")],
        [node("Begin Installation?", "label", "0.1"), node("Cancel", "button", "0.4"),
         node("Erase and Install", "button", "0.5")],
        [node("Installing Albacore", "label", "0.1")],
    ]
    state = {"at": 0}
    pressed = []

    def press(_app, n):
        pressed.append(n["name"])
        state["at"] += 1

    def keys(key):
        # The row has no action: Return on the focused row opens it.
        pressed.append(f"{key} on the row")
        state["at"] += 1

    drv = driver_mod.Driver(lambda _a: pages[min(state["at"], 3)], lambda _c: None, poll_interval=0, press=press)
    shots = []
    assert run_e2e.walk_install(drv, "setup", shots.append, lambda *_a: True, keys, timeout=60) == 3
    assert pressed == ["ret on the row", "Use Entire Disk", "Erase and Install"]
    # The install page is photographed once, where the walk ends on it.
    assert [s for s in shots if "progress" in s] == ["3-progress"]


def _node(name, role="label", states=("showing", "sensitive"), path="0.0"):
    return {"name": name, "role": role, "states": list(states), "text": "", "path": path, "ext": None}


def test_the_native_walk_chooses_the_disk_and_fills_the_account():
    """A native frontend: the walk records the disk page and stops at the install."""
    from atspi_match import classify_native
    from driver import Driver

    state = {"page": 0, "disk": False, "text": {}}

    def dump(_app):
        step = ["Welcome", "Target Disk", "User Account", "Confirm Installation", "Installing"]
        nodes = [_node(f"Step {state['page'] + 1} of 5 \u00b7 {step[state['page']]}")]
        if state["page"] == 1:
            states = ["showing", "sensitive"] + (["checked"] if state["disk"] else [])
            nodes.append(_node("QEMU disk /dev/vda", "radio button", states, "0.1"))
        if state["page"] == 2:
            nodes.append(_node("Username", "text", path="0.2"))
        ready = {1: state["disk"], 2: bool(state["text"])}.get(state["page"], True)
        name = "Install" if state["page"] == 3 else "Next"
        nodes.append(_node(name, "push button", ["showing"] + (["sensitive"] if ready else []), "0.9"))
        return nodes

    def press(_app, node):
        if node["role"] == "push button":
            state["page"] += 1

    def act(_app, verb, node, *words):
        if verb == "settext":
            state["text"][node["name"]] = words[0]

    def keys(*_names):
        state["disk"] = True

    driver = Driver(dump, None, poll_interval=0, press=press, classify=classify_native)
    seen, shots = [], []
    run_e2e.time.sleep, sleep = (lambda _s: None), run_e2e.time.sleep
    try:
        run_e2e.walk_native(driver, "org.tunaos.InstallerKde", shots.append, act, keys, seen.append)
    finally:
        run_e2e.time.sleep = sleep
    assert state["page"] == 4
    # The walk ends on the install page and photographs it once (bonito:kde 45836370728).
    assert [s for s in shots if "progress" in s] == ["3-progress"]
    assert any("/dev/vda" in n["name"] for n in seen[0])
    assert state["text"] == {"Username": run_e2e.E2E_USER}


def test_a_walk_that_ends_on_the_key_or_done_page_takes_no_progress_picture():
    from atspi_match import Page

    shots = []
    for page in (Page.RECOVERY_KEY, Page.COMPLETE, Page.NEXT, Page.WAIT):
        run_e2e.photograph_progress(page, shots.append)
    assert shots == []
    run_e2e.photograph_progress(Page.PROGRESS, shots.append)
    assert shots == ["3-progress"]


def test_a_hidden_step_of_a_qt_tree_does_not_name_the_page():
    from atspi_match import Page, classify_native

    hidden = _node("Installation failed", states=())
    assert classify_native([hidden, _node("Step 2 of 5 \u00b7 Target Disk")]) is Page.DISK
    assert classify_native([_node("Installation failed")]) is Page.FAILURE


def test_the_stamp_of_a_sandboxed_frontend_is_found():
    """Flatpak keeps $XDG_RUNTIME_DIR of the sandbox in .flatpak/APP/xdg-run."""
    assert ".flatpak/*/xdg-run/tuna-installer-ready" in run_e2e.STAMP_LOOKUP
    assert "app/*/tuna-installer-ready" in run_e2e.STAMP_LOOKUP


def test_the_locale_state_probe_reads_what_the_install_copies():
    """tunaOS#5064: the record says which language, keyboard and environment the
    guest held. The probe is a shell string: it must parse."""
    probe = run_e2e.LOCALE_STATE
    for want in ("/etc/locale.conf", "/etc/vconsole.conf", "/etc/gnome-initial-setup/vendor.conf", "localectl status", "LANG", "rd\\.vconsole", "lsinitrd", "lsinitramfs"):
        assert want in probe
    subprocess.run(["bash", "-n", "-c", probe], check=True)


def test_the_installed_system_boots_without_the_medium(tmp_path):
    """With the medium attached the firmware can start the live system again."""
    cmd = run_e2e.build_qemu_cmd(
        "m.iso", "t.qcow2", tmp_path, 2222, "disk", "/code.fd", serial="serial-usb-installed.log"
    )
    assert "m.iso" not in " ".join(cmd)
    assert any(c.endswith("serial-usb-installed.log") for c in cmd)


def test_stage_2_needs_the_target_disk_on_the_page():
    """Run 45606046787 recorded a pass on a page with no disk."""
    from atspi_match import lists_target

    assert lists_target([_node("Select a Disk"), _node("/dev/vda")])
    assert lists_target([_node("68.7\u00a0GB")])
    assert not lists_target([_node("Select a Disk"), _node("Power Off", "push button")])
    assert not lists_target([_node("Unusable Disks"), _node("/dev/vda")])
    assert not lists_target([_node("/dev/vda", states=())])


def test_the_ocr_walk_reads_the_header_the_labels_and_the_accent_button():
    """COSMIC has no AT-SPI tree (run 45624842877): the walk reads the screen."""
    ocr = load("ocr_fallback")
    row = "5\t1\t1\t1\t1\t{n}\t{x}\t{y}\t100\t20\t{conf}\t{text}"
    tsv = "header\n" + "\n".join(
        [
            row.format(n=i, x=40 + 120 * i, y=30, conf=90, text=t)
            for i, t in enumerate(["Step", "15", "of", "21", "-", "Account"])
        ]
        + [
            row.format(n=1, x=40, y=800, conf=90, text="Confirm"),
            row.format(n=2, x=160, y=800, conf=90, text="password"),
            row.format(n=3, x=40, y=900, conf=5, text="noise"),
        ]
    )
    found = ocr.parse_tsv(tsv)
    assert ocr.step_name(found) == "account"
    assert ocr.label_at(found, "Confirm", "password") == (405, 20)
    assert ocr.label_at(found, "Username") is None
    assert "noise" not in ocr.page_text(found)

    width, height = 400, 300
    rgb = bytearray(width * height * 3)

    def fill(x0, y0, x1, y1):
        for y in range(y0, y1):
            for x in range(x0, x1):
                rgb[(y * width + x) * 3 : (y * width + x) * 3 + 3] = bytes(ocr.ACCENT)

    fill(0, 10, 400, 14)  # the window border
    assert ocr.accent_button(bytes(rgb), width, height) is None
    fill(250, 200, 350, 230)  # the button
    assert ocr.accent_button(bytes(rgb), width, height) == (300, 214)


def test_the_ocr_walk_finds_the_niri_accent_button():
    """The niri frontend's button is lilac, not the COSMIC accent: with the
    COSMIC accent alone the walk stayed on the welcome page (pod run of
    medium 45822993049)."""
    ocr = load("ocr_fallback")
    width, height = 400, 300
    rgb = bytearray(width * height * 3)
    for y in range(200, 230):
        for x in range(250, 350):
            rgb[(y * width + x) * 3 : (y * width + x) * 3 + 3] = bytes(ocr.NIRI_ACCENT)
    assert ocr.accent_button(bytes(rgb), width, height) == (300, 214)
    assert ocr.accent_button(bytes(rgb), width, height, accents=(ocr.ACCENT,)) is None


def test_a_button_that_runs_below_the_dock_line_is_found_but_no_dock_item():
    """niri's full screen installer has Continue at y 698 to 737 (run
    46305569097): with rows only above y 715 it had too few rows, and the walk
    pressed the old place 40 times. A block that starts below the line is
    still the dock."""
    ocr = load("ocr_fallback")
    width, height = 1280, 800
    rgb = bytearray(width * height * 3)

    def block(x0, y0, x1, y1):
        for y in range(y0, y1):
            for x in range(x0, x1):
                rgb[(y * width + x) * 3 : (y * width + x) * 3 + 3] = bytes(ocr.NIRI_ACCENT)

    block(1162, 698, 1255, 738)
    assert ocr.accent_button(bytes(rgb), width, height) == (1208, 717)
    rgb[:] = bytes(width * height * 3)
    block(600, 740, 680, 790)
    assert ocr.accent_button(bytes(rgb), width, height) is None


def test_a_run_with_an_unverified_stage_is_not_a_success(tmp_path):
    """The exit status is the publish gate: unverified is not pass."""
    done = [{"id": "live-boot", "status": "pass"}]
    assert run_e2e.finish(tmp_path, "usb", done, 0) == 0
    assert run_e2e.finish(tmp_path, "usb", [*done, {"id": "x", "status": "unverified"}], 0) == 3
    assert run_e2e.finish(tmp_path, "usb", [*done, {"id": "x", "status": "todo"}], 0) == 3
    assert run_e2e.finish(tmp_path, "usb", done, 1) == 1


def test_stage_4_needs_the_key_to_open_the_disk_without_the_tpm():
    """DESKTOP-STANDARD C.4: a key shown and saved is not enough."""
    def unlock():
        return [{"id": "unlock", "status": "pass"}]

    stages_ = unlock()
    run_e2e.unlock_verdict(stages_, True, "atspi")
    assert stages_[0]["status"] == "pass"
    stages_ = unlock()
    run_e2e.unlock_verdict(stages_, False, "atspi")
    assert stages_[0]["status"] == "fail"
    stages_ = unlock()
    run_e2e.unlock_verdict(stages_, False, "ocr")
    assert stages_[0]["status"] == "unverified"
    stages_ = unlock()
    run_e2e.unlock_verdict(stages_, None, None)
    assert stages_[0]["status"] == "unverified"
    failed = [{"id": "unlock", "status": "fail"}]
    run_e2e.unlock_verdict(failed, True, "atspi")
    assert failed[0]["status"] == "fail"


def test_a_run_that_stops_before_stage_6_leaves_stage_4_unverified(tmp_path):
    stages_ = [{"id": "live-boot", "status": "pass"}, {"id": "unlock", "status": "pass"}]
    assert run_e2e.finish(tmp_path, "usb", stages_, 0) == 3
    assert stages_[1]["status"] == "unverified"


KEY_FIXTURES = ROOT / "tests/fixtures/installer-e2e"
# Pictures of real runs, cut to the key and the line above it (the key of a
# throwaway test VM). The truth was read from the pictures by eye.
COSMIC_CD_KEY = "tubtevgb-vnlbfgcj-jubjvvvg-rhdvfrhd-bnutiurb-uujluglk-rjtvcbdn-cddujeie"
COSMIC_CD_DOUBT_KEY = "fnhfhbfe-rgirkcgr-rbftfebf-ghenntbj-vuvtrikn-diekkfht-iuunlchb-vibrehgj"
KDE_WRAPPED_KEY = "gkiigjbv-ttfhkhgb-eibggivr-nkhevrcb-vbfevhcf-eihvbril-elruiltk-iefkfhth"
NIRI_KEY = "ngiinenb-ugnbfinn-lbvucbrr-rdrtdbtv-rbjnvhhu-hgeitrhn-kflniecn-jljilrbl"


@pytest.fixture
def ocr_tools():
    """The key tests read real pictures: a missing tool is a failure, not a skip (the skip ratchet)."""
    import shutil

    missing = [t for t in ("tesseract", "ffmpeg", "ffprobe") if shutil.which(t) is None]
    assert not missing, f"missing {missing}: the Unit Tests job installs tesseract-ocr and ffmpeg"


def test_the_key_of_bonito_cosmic_on_cd_is_read_where_the_page_pass_dropped_two_groups(ocr_tools):
    """Run 45925317913 stage 4: the page pass lost the first groups and read l as i."""
    png = KEY_FIXTURES / "recovery-key-cosmic-cd.png"
    candidates = ocr_fallback.recovery_key_candidates(png)
    # l and i are both modhex: the picture leaves them in doubt for the
    # readings, so the disk picks; the true key is among a few.
    assert COSMIC_CD_KEY in candidates
    assert 1 <= len(candidates) <= 4
    assert all(ocr_fallback.RECOVERY_KEY_RE.fullmatch(c) for c in candidates)


def test_a_key_in_doubt_between_t_and_f_gives_both_with_the_voted_one_first(ocr_tools):
    candidates = ocr_fallback.recovery_key_candidates(KEY_FIXTURES / "recovery-key-cosmic-cd-doubt.png")
    assert COSMIC_CD_DOUBT_KEY in candidates
    assert 1 <= len(candidates) <= 4


def test_a_key_wrapped_over_two_lines_is_one_key(ocr_tools):
    """Run 45836370728 (KDE): the second line is short and has one hyphen."""
    candidates = ocr_fallback.recovery_key_candidates(KEY_FIXTURES / "recovery-key-kde-wrapped.png")
    assert KDE_WRAPPED_KEY in candidates
    assert len(candidates) <= 4


def test_the_key_on_the_niri_page_is_read_where_the_page_pass_reads_l_as_bang(ocr_tools):
    """Run 46155011978 (bonito:niri) stage 4: the page pass read the key as one
    word ending in "j|jilrb!", so no line counted as a key line."""
    candidates = ocr_fallback.recovery_key_candidates(KEY_FIXTURES / "recovery-key-niri.png")
    # l and i are both modhex; which reading comes first depends on the
    # tesseract build (CI's put the i first), so the disk picks.
    assert NIRI_KEY in candidates
    assert 1 <= len(candidates) <= 4


def test_a_page_without_a_key_has_no_candidates(ocr_tools):
    assert ocr_fallback.recovery_key_candidates(KEY_FIXTURES / "recovery-key-no-key.png") == []


ACCOUNT_LABELS = [("Username",), ("Password",), ("Password", "again")]


def test_the_labels_of_the_full_screen_niri_account_page_are_read(ocr_tools):
    """Run 46703632252 (yellowfin:niri, usb-2-ocr-07.png): the first read gave
    "UI", "rd" and "ag" for the labels on the card, so nothing was typed and
    Continue was pressed 40 times on an empty form."""
    png = KEY_FIXTURES / "account-page-niri.png"
    found = ocr_fallback.form_words(png, ocr_fallback.words(png), ACCOUNT_LABELS)
    rows = [ocr_fallback.label_at(found, *label) for label in ACCOUNT_LABELS]
    assert all(rows), rows
    # Username, Password and Password again, top to bottom, at their rows.
    assert [round(y, -1) for y, _x in rows] == [170, 270, 320]


def test_a_form_the_first_read_serves_is_not_read_again():
    found = [("Username", 36, 166, 70, 12)]

    def read(_png):
        raise AssertionError("the contrast read was taken")

    assert ocr_fallback.form_words("page.png", found, ACCOUNT_LABELS, read) is found


def test_the_contrast_read_is_kept_only_when_it_finds_a_label():
    first = [("UI", 68, 136, 10, 8), ("rd", 90, 318, 7, 8)]
    good = [("Username", 36, 166, 70, 12)]
    assert ocr_fallback.form_words("p.png", first, ACCOUNT_LABELS, lambda _p: good) is good
    noise = [("ag", 105, 317, 14, 14)]
    assert ocr_fallback.form_words("p.png", first, ACCOUNT_LABELS, lambda _p: noise) is first


def _stub_key_reading(monkeypatch, per_scale):
    """Stand in for tesseract: `per_scale` maps a scale to the text it reads."""
    monkeypatch.setattr(ocr_fallback, "ocr_available", lambda: True)
    monkeypatch.setattr(ocr_fallback, "_image_size", lambda _png: (1280, 800))
    monkeypatch.setattr(ocr_fallback, "_key_box", lambda *_a: (0, 1280, 300, 20, True))
    monkeypatch.setattr(ocr_fallback, "_read_line", lambda _png, _box, scale: per_scale[scale])


KEY_PAGE_WORDS = [
    ("Write", 233, 259, 34, 10),
    ("it", 273, 259, 7, 10),
    ("tubtevgb-vnlbfgcj-jubj", 233, 295, 160, 15),
    ("vvvg-rhdvfrhd-bnutiurb-uuj", 396, 295, 200, 15),
]
KEY = "tubtevgb-vnlbfgcj-jubjvvvg-rhdvfrhd-bnutiurb-uujluglk-rjtvcbdn-cddujeie"


def test_readings_that_agree_are_one_key(monkeypatch):
    _stub_key_reading(monkeypatch, dict.fromkeys(ocr_fallback._KEY_SCALES, KEY))
    assert ocr_fallback.recovery_key_candidates("page.png", KEY_PAGE_WORDS) == [KEY]


def test_readings_that_differ_in_l_and_i_give_every_combination_voted_first(monkeypatch):
    scales = ocr_fallback._KEY_SCALES
    # Position 9 (l/i) is read l by four scales and i by two; position 49 the other way.
    read = {}
    for n, scale in enumerate(scales):
        text = list(KEY)
        text[9] = "l" if n < 4 else "i"
        text[49] = "l" if n >= 4 else "i"
        read[scale] = "".join(text)
    _stub_key_reading(monkeypatch, read)
    found = ocr_fallback.recovery_key_candidates("page.png", KEY_PAGE_WORDS)
    assert len(found) == 4
    assert len(set(found)) == 4
    assert found[0][9] == "l" and found[0][49] == "i"
    assert all(ocr_fallback.RECOVERY_KEY_RE.fullmatch(k) for k in found)


def test_more_doubt_than_four_letters_is_no_key(monkeypatch):
    scales = ocr_fallback._KEY_SCALES
    read = {}
    for n, scale in enumerate(scales):
        text = list(KEY)
        for pos in (0, 1, 2, 3, 4):
            text[pos] = "c" if n % 2 else "b"
        read[scale] = "".join(text)
    _stub_key_reading(monkeypatch, read)
    assert ocr_fallback.recovery_key_candidates("page.png", KEY_PAGE_WORDS) == []


def test_a_reading_that_is_not_the_shape_of_a_key_is_dropped(monkeypatch):
    # A letter outside the alphabet, a missing group, a wrong group length.
    bad = {
        2: KEY.replace("t", "x", 1),
        3: "-".join(KEY.split("-")[:7]),
        4: KEY.replace("-", "", 1),
    }
    good = dict.fromkeys(ocr_fallback._KEY_SCALES[3:], KEY)
    _stub_key_reading(monkeypatch, {**bad, **good})
    assert ocr_fallback.recovery_key_candidates("page.png", KEY_PAGE_WORDS) == [KEY]
    _stub_key_reading(monkeypatch, {**bad, 5: bad[2], 6: bad[3], 8: bad[4]})
    assert ocr_fallback.recovery_key_candidates("page.png", KEY_PAGE_WORDS) == []


def test_a_key_that_wraps_at_a_hyphen_is_joined_with_or_without_it(monkeypatch):
    groups = KEY.split("-")
    first, second = "-".join(groups[:4]), "-".join(groups[4:])
    for lead in ("", "-"):
        monkeypatch.setattr(ocr_fallback, "ocr_available", lambda: True)
        monkeypatch.setattr(ocr_fallback, "_image_size", lambda _png: (1280, 800))
        monkeypatch.setattr(ocr_fallback, "_key_box", lambda *_a: (0, 1280, 300, 20, True))
        reads = {}

        def read(_png, _box, scale, reads=reads, lead=lead):
            # Two rows per scale, in order.
            reads.setdefault(scale, iter([first + lead, second]))
            return next(reads[scale])

        monkeypatch.setattr(ocr_fallback, "_read_line", read)
        words_ = [
            ("tubtevgb-vnlbfgcj-jubjvvvg-rhdvfrhd-", 233, 295, 250, 15),
            ("bnutiurb-uujluglk-rjtvcbdn-cddujeie", 233, 316, 250, 15),
        ]
        assert ocr_fallback.recovery_key_candidates("page.png", words_) == [KEY]


def test_the_key_rows_are_the_lines_with_key_letters_not_prose():
    prose = [
        (w, 233 + 40 * i, 259, 35, 11)
        for i, w in enumerate("Save it somewhere safe, like a password manager".split())
    ]
    # KDE of run 45836370728: six groups on the first line, two on the wrapped one.
    first = [("gkiigjbv-ttfhkhgb-eibggivr-nkhevrcb-vbfevhcf-eihvbril", 397, 347, 460, 15), ("-", 860, 347, 6, 15)]
    wrapped = [("elruiltk-iefkfhth", 564, 369, 152, 15)]
    rows = ocr_fallback._key_rows(prose + first + wrapped)
    assert [[w[0] for w in r] for r in rows] == [[w[0] for w in first], [w[0] for w in wrapped]]
    assert ocr_fallback._key_rows(prose) == []


def test_stage_6_tries_every_reading_until_one_opens_the_disk(monkeypatch):
    tried = []

    def fake_run(cmd, input=None, **_kw):
        tried.append(input)
        return subprocess.CompletedProcess(cmd, 0 if input == "the-key" else 2)

    monkeypatch.setattr(run_e2e.subprocess, "run", fake_run)
    args = type("A", (), {})()
    args.ssh_port, args.ssh_key = 2222, "/k"
    args.recovery_key_candidates = ["wrong-1", "the-key", "never"]
    args.recovery_key = "wrong-1"
    assert run_e2e.recovery_key_opens_the_disk(args) is True
    assert tried == ["wrong-1", "the-key"]
    tried.clear()
    args.recovery_key_candidates = ["wrong-1", "wrong-2"]
    assert run_e2e.recovery_key_opens_the_disk(args) is False
    assert tried == ["wrong-1", "wrong-2"]
    # The AT-SPI path has one key and no candidates; no key is not a verdict.
    tried.clear()
    args.recovery_key_candidates = None
    args.recovery_key = "the-key"
    assert run_e2e.recovery_key_opens_the_disk(args) is True
    args.recovery_key = None
    assert run_e2e.recovery_key_opens_the_disk(args) is None


def test_a_disk_radio_named_by_model_is_found_by_its_label():
    """fisherman#537 names the disk by model; the path is a label of its own (run 45742289429)."""
    radio = {"role": "radio button", "name": "Virtual disk", "states": [], "path": "0.3.1.0"}
    label = {"role": "label", "name": "/dev/vda \u2022 64 GiB \u2022 VirtIO", "states": [], "path": "0.3.1.1"}
    other = {"role": "push button", "name": "Next", "states": [], "path": "0.4"}
    assert run_e2e.disk_radio_by_label([radio, label, other]) == [radio]
    # Two disks: the radio nearest the target label.
    radio2 = {"role": "radio button", "name": "Virtual disk", "states": [], "path": "0.3.2.0"}
    label2 = {"role": "label", "name": "/dev/vdb \u2022 32 GiB \u2022 VirtIO", "states": [], "path": "0.3.2.1"}
    assert run_e2e.disk_radio_by_label([radio, label, radio2, label2]) == [radio]
    # No label that names the target: nothing is chosen.
    assert run_e2e.disk_radio_by_label([radio, other]) == []


def test_a_kirigami_radio_delegate_wins_over_its_indicator():
    """FormRadioDelegate holds an unnamed RadioButton under it; both tie with the label (run 45756690146)."""
    radio = {"role": "radio button", "name": "Virtual disk", "states": [], "path": "0.3.1.0"}
    indicator = {"role": "radio button", "name": "", "states": [], "path": "0.3.1.0.2"}
    label = {"role": "label", "name": "/dev/vda \u2022 64 GiB \u2022 VirtIO", "states": [], "path": "0.3.1.1"}
    assert run_e2e.disk_radio_by_label([radio, indicator, label]) == [radio]
    radio2 = {"role": "radio button", "name": "Virtual disk", "states": [], "path": "0.3.2.0"}
    indicator2 = {"role": "radio button", "name": "", "states": [], "path": "0.3.2.0.2"}
    label2 = {"role": "label", "name": "/dev/vdb \u2022 32 GiB \u2022 VirtIO", "states": [], "path": "0.3.2.1"}
    assert run_e2e.disk_radio_by_label([radio, indicator, label, radio2, indicator2, label2]) == [radio]


def test_elementary_setup_entries_take_the_label_before_them():
    """io.elementary.initial-setup entries sit under labels (AccountView)."""
    entry = {"role": "text", "name": "", "states": ["sensitive"], "path": "0.1"}
    assert run_e2e.setup_entry_value(entry, "Full Name") == "Tester"
    assert run_e2e.setup_entry_value(entry, "Username") == run_e2e.E2E_USER
    assert run_e2e.setup_entry_value(entry, "Choose a Password") == run_e2e.E2E_PASSWORD
    assert run_e2e.setup_entry_value(entry, "Confirm Password") == run_e2e.E2E_PASSWORD
    assert run_e2e.setup_entry_value(entry, "Device name") == "e2e-host"
    # The entry's own name wins over the label.
    assert run_e2e.setup_entry_value({**entry, "name": "Full Name"}, "Device name") == "Tester"


def test_ubuntus_time_zone_entry_gets_a_city():
    """Ubuntu's Time Zone page keeps Next off until a city is chosen
    (grouper:tuna run 46226872513)."""
    entry = {"role": "text", "name": "Search cities", "states": ["sensitive"], "path": "0.1"}
    assert run_e2e.setup_entry_value(entry, "") == run_e2e.E2E_CITY
    assert run_e2e.setup_entry_value({**entry, "name": ""}, "Please search for a nearby city") == run_e2e.E2E_CITY
    assert run_e2e.setup_entry_value({**entry, "name": "Full Name"}, "") == "Tester"
    assert run_e2e.setup_entry_value({**entry, "name": "Device name"}, "") == "e2e-host"


def test_elementary_setup_row_prefers_english():
    rows = [
        {"role": "list item", "name": "Deutsch", "path": "0.2.0"},
        {"role": "list item", "name": "English", "path": "0.2.1"},
    ]
    assert run_e2e.setup_row(rows)["name"] == "English"
    assert run_e2e.setup_row(rows[:1])["name"] == "Deutsch"
    assert run_e2e.setup_row([{"role": "push button", "name": "Select"}]) is None


def test_the_first_boot_app_is_found_by_process_for_gnome_and_elementary():
    import re

    rx = re.compile(run_e2e.GIS_PROCESS)
    assert rx.search("/usr/libexec/gnome-initial-setup")
    assert rx.search("io.elementary.initial-setup")
    assert rx.search("/usr/bin/io.elementary.initial-setup --foo")
    assert not rx.search("/usr/libexec/gnome-initial-setup-copy-worker")
    # The SSH command line holds the pattern itself and must not match it.
    assert not rx.search(run_e2e.GIS_PROCESS)


def test_bootc_digest_reads_a_boothost():
    status = {"status": {"booted": {"image": {"imageDigest": "sha256:abc"}}, "rollback": None}}
    assert run_e2e.bootc_digest(json.dumps(status)) == "sha256:abc"


def _screen(monkeypatch, pixels):
    monkeypatch.setattr(run_e2e.ocr_fallback, "raw_rgb", lambda _p: b"".join(bytes(p) for p in pixels))


def test_a_black_screen_is_blank(monkeypatch):
    """bonito:niri wrote its stamp on a black screen (run 45651256265)."""
    _screen(monkeypatch, [(0, 0, 0)] * 100)
    assert run_e2e.blank("x.png")


def test_a_console_line_on_black_is_no_desktop(monkeypatch):
    """Run 46008379629 (hosted bonito:niri): stage 1 passed on one kernel console line on black."""
    # 1280x800 with ~0.2% white pixels, as one line of console text.
    pixels = [(0, 0, 0)] * 1_000_000 + [(255, 255, 255)] * 2000
    _screen(monkeypatch, pixels)
    assert run_e2e.blank("x.png")


def test_a_whole_screen_of_console_text_is_no_desktop(monkeypatch):
    # 10% of the pixels are text, but there are two colors: a console, not a desktop.
    _screen(monkeypatch, [(0, 0, 0)] * 900 + [(170, 170, 170)] * 100)
    assert run_e2e.blank("x.png")


def test_a_screen_with_a_desktop_on_it_is_not_blank(monkeypatch):
    # A wallpaper gradient under a window: many colors, no color covers 99.5%.
    pixels = [(n % 256, (n * 3) % 256, (n * 7) % 256) for n in range(10_000)]
    _screen(monkeypatch, pixels)
    assert not run_e2e.blank("x.png")
    # A dark installer on a dark wallpaper: one color 60%, 30 more colors.
    _screen(monkeypatch, [(20, 20, 20)] * 600 + [(30 + n % 30, 40, 50) for n in range(400)])
    assert not run_e2e.blank("x.png")


def test_the_ocr_walk_presses_the_screen_reader_button_only_when_shown(monkeypatch):
    """COSMIC's first page has "Turn on" (installer#481); niri's has none."""
    row = "5\t1\t1\t1\t1\t{n}\t{x}\t{y}\t100\t20\t90\t{text}"

    def page(*words):
        return ocr_fallback.parse_tsv(
            "header\n" + "\n".join(row.format(n=i, x=x, y=y, text=t) for i, (t, x, y) in enumerate(words))
        )

    class FakeQmp:
        def __init__(self):
            self.calls = []

        def run(self, *commands):
            self.calls.append(commands)

    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(ocr_fallback, "words", lambda _png: page(("Turn", 1340, 880), ("off", 1450, 880)))
    qmp, a11y = FakeQmp(), {"status": "not run"}
    shown = page(("Screen", 480, 880), ("reader", 600, 880), ("Turn", 1340, 880), ("on", 1450, 880))
    assert run_e2e.press_screen_reader(shown, qmp, a11y, lambda: "after.png") == "after.png"
    assert a11y["pressed"] is True and a11y["live-button-off"] is True
    # One click: move, press, release, right of the label's left edge.
    assert len(qmp.calls) == 1 and len(qmp.calls[0]) == 3

    qmp, a11y = FakeQmp(), {"status": "not run"}
    assert run_e2e.press_screen_reader(page(("Get", 100, 900), ("started", 200, 900)), qmp, a11y, lambda: None) is None
    assert a11y == {"status": "not run", "pressed": False}
    assert qmp.calls == []

    # COSMIC after the owner review: one "Accessibility" button opens the
    # panel with "Turn on". Two clicks: the button, then Turn on.
    panel = page(("Screen", 480, 300), ("reader", 600, 300), ("Turn", 1340, 300), ("on", 1450, 300))
    after = page(("Turn", 1340, 300), ("off", 1450, 300))
    readings = iter([panel, after])
    monkeypatch.setattr(ocr_fallback, "words", lambda _png: next(readings))
    qmp, a11y = FakeQmp(), {"status": "not run"}
    closed = page(("Accessibility", 1900, 140), ("Get", 1800, 1230), ("started", 1900, 1230))
    assert run_e2e.press_screen_reader(closed, qmp, a11y, lambda: "panel.png") == "panel.png"
    assert a11y["pressed"] is True and a11y["live-button-off"] is True
    assert len(qmp.calls) == 2


def test_the_ocr_walk_presses_the_screen_reader_on_a_welcome_header_with_the_title(monkeypatch):
    """The header line holds the window title too: OCR reads "welcome bonito"
    (run 45819747629, usb-2-ocr-00.png), and the walk never pressed "Turn on"."""
    row = "5\t1\t1\t1\t1\t{n}\t{x}\t{y}\t60\t20\t90\t{text}"

    def page(*words):
        return ocr_fallback.parse_tsv(
            "header\n" + "\n".join(row.format(n=i, x=x, y=y, text=t) for i, (t, x, y) in enumerate(words))
        )

    # Raw tesseract boxes at twice the screen size, as parse_tsv expects.
    welcome = page(
        ("Step", 440, 234), ("1", 520, 234), ("of", 550, 234), ("11", 590, 234), ("-", 630, 242),
        ("Welcome", 650, 234), ("Bonito", 1172, 232), ("Installer", 1300, 232),
        ("Turn", 1650, 962), ("on", 1720, 962),
    )
    installing = page(("Step", 440, 234), ("8", 520, 234), ("of", 550, 234), ("11", 590, 234),
                      ("-", 630, 242), ("Installing", 650, 234))
    pages = iter([welcome, installing])
    assert ocr_fallback.step_name(welcome) == "welcome bonito"

    class FakeQmp:
        def run(self, *commands):
            pass

    pressed = []
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(ocr_fallback, "words", lambda _png: next(pages))
    monkeypatch.setattr(ocr_fallback, "raw_rgb", lambda _png: b"")
    monkeypatch.setattr(ocr_fallback, "accent_button", lambda *_a: (987, 616))
    monkeypatch.setattr(run_e2e, "press_screen_reader", lambda found, *_a: pressed.append(found))
    run_e2e.walk_ocr(lambda _name: "x.png", FakeQmp(), {}, a11y={"status": "not run"})
    assert pressed == [welcome]


def test_the_ocr_walk_types_into_niris_passphrase_placeholders(monkeypatch):
    """No-TPM run 46190708959 (usb-2-ocr-39.png): niri's entries say "Enter
    passphrase" and "Confirm passphrase" inside them, "Passphrase" is the radio
    row and the card title, and nothing was typed. The walk clicks on the
    placeholders and types the passphrase twice, never on the radio row."""
    row = "5\t1\t1\t1\t1\t{n}\t{x}\t{y}\t60\t20\t90\t{text}"

    def page(*words):
        return ocr_fallback.parse_tsv(
            "header\n" + "\n".join(row.format(n=i, x=x, y=y, text=t) for i, (t, x, y) in enumerate(words))
        )

    # Raw tesseract boxes at twice the screen size, as parse_tsv expects.
    encryption = page(
        ("Step", 86, 236), ("5", 166, 236), ("of", 196, 236), ("11", 236, 236), ("-", 276, 244),
        ("Encryption", 296, 236),
        ("Passphrase", 118, 450), ("Passphrase", 110, 588),
        ("Enter", 134, 656), ("passphrase", 254, 656),
        ("Confirm", 134, 756), ("passphrase", 290, 756),
    )
    installing = page(("Step", 86, 236), ("8", 166, 236), ("of", 196, 236), ("11", 236, 236),
                      ("-", 276, 244), ("Installing", 296, 236))
    pages = iter([encryption, installing])
    clicks, keys = [], []

    class FakeQmp:
        def run(self, *commands):
            clicks.append(commands)

        def send_keys(self, *k):
            keys.append(k)

    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(ocr_fallback, "words", lambda _png: next(pages))
    monkeypatch.setattr(ocr_fallback, "raw_rgb", lambda _png: b"")
    monkeypatch.setattr(ocr_fallback, "accent_button", lambda *_a: (1189, 696))
    run_e2e.walk_ocr(lambda _name: "x.png", FakeQmp(), {})
    assert keys == [tuple(run_e2e.E2E_PASSWORD)] * 2

    def y_of(commands):
        return commands[0]["arguments"]["events"][1]["data"]["value"]

    radio_y = y_of(run_e2e.click_at(0, ocr_fallback.label_at(encryption, "Passphrase")[0]))
    typed_at = [y_of(c) for c in clicks[:2]]
    assert len(set(typed_at)) == 2 and radio_y not in typed_at


def test_the_ocr_walk_picks_the_disk_when_ocr_loses_a_slash(monkeypatch):
    """niri full screen run 46308610826 (usb-2-ocr-04.png): OCR read
    "/dev/vda" as "/devivda", the walk never picked the disk, and Continue
    stayed off 36 times."""
    row = "5\t1\t1\t1\t1\t{n}\t{x}\t{y}\t60\t20\t90\t{text}"

    def page(*words):
        return ocr_fallback.parse_tsv(
            "header\n" + "\n".join(row.format(n=i, x=x, y=y, text=t) for i, (t, x, y) in enumerate(words))
        )

    disk = page(("Step", 48, 52), ("4", 110, 52), ("of", 132, 52), ("11", 166, 52), ("-", 202, 60),
                ("Disk", 218, 52), ("Virtual", 80, 264), ("disk", 180, 264), ("/devivda", 78, 302))
    installing = page(("Step", 48, 52), ("8", 110, 52), ("of", 132, 52), ("11", 166, 52),
                      ("-", 202, 60), ("Installing", 218, 52))
    pages = iter([disk, disk, installing])

    class FakeQmp:
        def run(self, *commands):
            pass

    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(ocr_fallback, "words", lambda _png: next(pages))
    monkeypatch.setattr(ocr_fallback, "raw_rgb", lambda _png: b"")
    monkeypatch.setattr(ocr_fallback, "accent_button", lambda *_a: (1208, 717))
    disk_page = {}
    run_e2e.walk_ocr(lambda _name: "x.png", FakeQmp(), disk_page)
    assert disk_page.get("target") is True


def test_the_a11y_result_needs_the_key_the_done_marker_and_the_record():
    on = (
        "gsettings=true\ndconf-profile=cosmic\nfirst-login-done=yes\natspi=b true\n"
        "orca-installed=yes\norca-running=yes\n[Accessibility]\nScreenReader=yes\nScalePercent=0\n"
    )
    result = run_e2e.a11y_result(on)
    assert result["status"] == "pass" and result["dconf-profile"] == "cosmic"
    assert run_e2e.a11y_result(on.replace("gsettings=true", "gsettings=false"))["status"] == "fail"
    # cosmic-initial-setup can turn the reader on by itself: without the
    # script's done marker a true key proves no carry.
    no_script = run_e2e.a11y_result(on.replace("first-login-done=yes", "first-login-done=no"))
    assert no_script["status"] == "fail" and no_script["first-login-done"] is False
    # An image with no reader fails the gate even with the key on (#5127).
    bare = run_e2e.a11y_result(on.replace("orca-installed=yes", "orca-installed=no"))
    assert bare["status"] == "fail" and bare["orca-installed"] is False
    assert run_e2e.a11y_result(on)["orca-running"] is True
    missing = on.replace("[Accessibility]\nScreenReader=yes\n", "cat: /etc/tunaos/accessibility.conf: No such file\n")
    result = run_e2e.a11y_result(missing)
    assert result["status"] == "fail" and result["accessibility-conf"] is False
    assert "gsettings get org.gnome.desktop.a11y.applications screen-reader-enabled" in run_e2e.A11Y_READ
    assert "as_user tester" in run_e2e.A11Y_READ and "/etc/tunaos/accessibility.conf" in run_e2e.A11Y_READ


@pytest.mark.parametrize("profile", ["cosmic", ""])
def test_the_a11y_read_uses_the_session_dconf_profile(tmp_path, profile):
    """Run 45826150571: start-cosmic sets DCONF_PROFILE=cosmic, the script wrote
    ~/.config/dconf/cosmic, and a gsettings without the profile read false.
    The read runs here with stubs: gsettings says true only in the profile
    that systemctl --user show-environment names."""
    stubs, home = tmp_path / "bin", tmp_path / "home"
    stubs.mkdir()
    (home / ".local/state/tunaos").mkdir(parents=True)
    (home / ".local/state/tunaos/first-login-accessibility.done").write_text("")
    scripts = {
        "id": "echo 1000",
        "getent": f"echo 'tester:x:1000:1000::{home}:/bin/bash'",
        # runuser -u USER -- CMD...: run CMD.
        "runuser": 'while [ "$1" != -- ]; do shift; done; shift; exec "$@"',
        "systemctl": f"echo HOME={home}; " + (f"echo DCONF_PROFILE={profile}" if profile else ":"),
        "gsettings": f'[ "${{DCONF_PROFILE:-user}}" = "{profile or "user"}" ] && echo true || echo false',
        "busctl": "echo 'b true'",
        "pgrep": "exit 0",
        "orca": "exit 0",
        "sleep": ":",
    }
    for name, body in scripts.items():
        stub = stubs / name
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(0o755)
    seen = subprocess.run(
        ["/bin/sh", "-c", run_e2e.A11Y_READ],
        env={"PATH": f"{stubs}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    result = run_e2e.a11y_result(seen)
    assert result["gsettings"] == "true", seen
    assert result["dconf-profile"] == profile
    assert result["first-login-done"] is True
    assert result["orca-installed"] is True and result["orca-running"] is True


def test_the_a11y_field_never_changes_the_verdict(tmp_path):
    done = [{"id": "live-boot", "status": "pass"}]
    failed = {"status": "fail", "gsettings": "false"}
    assert run_e2e.finish(tmp_path, "usb", done, 0, a11y=failed) == 0
    record = json.loads((tmp_path / "usb-stages.json").read_text())
    assert record["a11y"] == failed and record["stages"] == done
    run_e2e.finish(tmp_path, "usb", done, 0)
    assert "a11y" not in json.loads((tmp_path / "usb-stages.json").read_text())


def test_the_native_walk_ticks_the_xfce_screen_reader_box(monkeypatch):
    """XFCE's first page has a "Screen reader" check box (installer#491)."""
    from atspi_match import Page

    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    shown = ["showing", "sensitive"]

    class FakeDriver:
        poll_interval = 0

        def __init__(self, box):
            self.box, self.pages, self.last_nodes = box, [], []

        def poll(self, _app):
            if self.pages and self.pages[-1] == "pressed":
                self.last_nodes = []
                return Page.PROGRESS
            nodes = [{"role": "push button", "name": "Next", "states": shown}]
            if self.box is not None:
                nodes.append(self.box)
            self.last_nodes = nodes
            return Page.NEXT

        def press(self, _app, _node):
            self.pages.append("pressed")

    def walk(box):
        driver, done = FakeDriver(box), []

        def keys(*k):
            done.extend(k)
            if box is not None and "spc" in k:
                box["states"] = [*box["states"], "checked"]

        a11y = {"status": "not run"}
        run_e2e.walk_native(driver, "app", lambda _n: None, lambda *_a: None, keys,
                            lambda _n: None, a11y=a11y)
        return a11y, done

    a11y, keys = walk({"role": "check box", "name": "Screen reader", "states": list(shown)})
    assert a11y["pressed"] is True and a11y["live-checked"] is True and keys == ["spc"]
    # Already ticked: no key, still pressed (the choice is on).
    a11y, keys = walk({"role": "check box", "name": "Screen reader", "states": [*shown, "checked"]})
    assert a11y["pressed"] is True and keys == []
    # No control: "not run".
    a11y, keys = walk(None)
    assert a11y == {"status": "not run", "pressed": False} and keys == []


class RecoveryPageTree:
    """The recovery key page of XFCE: Done is sensitive once the box is checked.

    `lost` ticks have no effect. `box_lag` and `done_lag` are the dumps until a
    tick, and then the button, shows in the tree."""

    def __init__(self, lost=0, box_lag=0, done_lag=0):
        self.lost, self.box_lag, self.done_lag = lost, box_lag, done_lag
        self.checked, self.ticks, self.age, self.pressed = False, 0, 0, []

    def dump(self, _app):
        self.age += 1
        shown = self.checked and self.age > self.box_lag
        ready = shown and self.age > self.box_lag + self.done_lag
        base = ["showing", "visible"]
        return [
            {"role": "check box", "name": "I have saved my recovery key", "path": "0.1",
             "states": [*base, "sensitive", *(["checked"] if shown else [])]},
            # A sensitive panel with the same name is not the button.
            {"role": "panel", "name": "Done", "path": "0.2", "states": [*base, "sensitive"]},
            {"role": "push button", "name": "Done", "path": "0.3",
             "states": [*base, *(["sensitive"] if ready else [])]},
        ]

    def press(self, _app, node):
        self.pressed.append(node["role"])
        if node["role"] == "check box":
            self.ticks += 1
            if self.ticks > self.lost:
                self.checked, self.age = not self.checked, 0


@pytest.fixture
def fake_clock(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(run_e2e.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(run_e2e.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    return now


def acknowledge(tree):
    driver = run_e2e.Driver(tree.dump, None, press=tree.press)
    return run_e2e.acknowledge_recovery_key(driver, "app", lambda *_k: None)


def test_the_recovery_key_tick_waits_for_a_late_done_button(fake_clock):
    """tunaOS#5998: a fixed 2 s sleep missed a button that came later."""
    tree = RecoveryPageTree(done_lag=8)
    ack = acknowledge(tree)
    assert ack["ready"] is True and ack["ticks"] == 1
    assert "sensitive" in ack["done"] and fake_clock[0] > 2


def test_a_slow_recovery_key_tick_is_not_undone(fake_clock):
    """A second tick on a box that is only slow to show would clear it."""
    tree = RecoveryPageTree(box_lag=3)
    ack = acknowledge(tree)
    assert ack["ready"] is True and tree.ticks == 1 and tree.checked


def test_a_lost_recovery_key_tick_is_sent_again(fake_clock):
    tree = RecoveryPageTree(lost=1)
    ack = acknowledge(tree)
    assert ack["ready"] is True and ack["ticks"] == 2 and tree.checked


def test_a_done_button_that_stays_insensitive_ends_the_wait(fake_clock):
    """The wait is bounded and the states of the box and Done are returned."""
    tree = RecoveryPageTree(done_lag=10**6)
    ack = acknowledge(tree)
    assert ack["ready"] is False and ack["ticks"] == 1
    assert "checked" in ack["box"] and "sensitive" not in ack["done"]
    assert 20 <= fake_clock[0] < 30


def test_the_record_names_the_fishermand_commit(tmp_path, monkeypatch):
    """The record says which fishermand the medium carries."""
    monkeypatch.setenv("E2E_FISHERMAN_REF", "8212b98f64bdb8c50126ca9fea86b06ffa31e082")
    run_e2e.finish(tmp_path, "usb", [{"id": "live-boot", "status": "pass"}], 0)
    record = json.loads((tmp_path / "usb-stages.json").read_text())
    assert record["fisherman_ref"].startswith("8212b98f")
    monkeypatch.delenv("E2E_FISHERMAN_REF")
    run_e2e.finish(tmp_path, "usb", [{"id": "live-boot", "status": "pass"}], 0)
    assert "fisherman_ref" not in json.loads((tmp_path / "usb-stages.json").read_text())


def test_the_ocr_walk_takes_the_tpm_row_of_niri_in_passphrase_mode():
    # niri opens its encryption page on Passphrase (medium run 45828155977);
    # boxes are what tesseract read on usb-2-ocr-04.png of that run.
    rows = [
        ("Passphrase", 59, 195, 79, 12),
        ("TPM", 59, 253, 28, 10),
        ("TPM", 59, 311, 28, 10),
        ("+", 94, 313, 9, 9),
        ("passphrase", 108, 311, 75, 12),
    ]
    entries = [("Enter", 67, 414, 40, 12), ("passphrase", 112, 414, 76, 12)]
    assert run_e2e.tpm_row(rows + entries) == (73, 258)
    # TPM already chosen: the entries are gone, nothing to press.
    assert run_e2e.tpm_row(rows) is None


def test_the_ocr_walk_finds_niris_second_password_entry():
    ocr = load("ocr_fallback")
    found = [
        ("Username", 56, 213, 70, 12),
        ("Password", 56, 313, 70, 12),
        ("Password", 56, 363, 70, 12),
        ("again", 130, 363, 40, 12),
        ("Show", 232, 412, 40, 12),
        ("passwords", 276, 412, 70, 12),
    ]
    assert ocr.label_at(found, "Password") == (319, 56)
    assert ocr.label_at(found, "Password", "again") == (369, 56)


def test_the_entry_is_found_right_of_its_label_not_left_of_the_button():
    # Maximized niri window: entries at x 384-683, Continue at x 1189 (pod run
    # on medium 45986432375, usb-2-ocr-06-again.png). button - 108 missed them.
    ocr = load("ocr_fallback")
    width, height, bg, line = 1280, 800, (43, 41, 47), (73, 69, 79)
    img = bytearray(bytes(bg) * width * height)

    def put(x, y, color):
        o = (y * width + x) * 3
        img[o:o + 3] = bytes(color)

    for y in range(241, 282):
        for x in (384, 683):
            put(x, y, line)
    for x in range(384, 684):
        put(x, 241, line)
        put(x, 281, line)
    for x in range(56, 126, 3):  # label letters: short strokes only
        for y in range(255, 267):
            put(x, y, (200, 200, 200))
    assert ocr.entry_x(bytes(img), width, 261, 55, 1149) == 414
    # No outlined entry (a filled one, as on COSMIC): None, the caller falls back.
    assert ocr.entry_x(bytes(bytearray(bytes(bg) * width * height)), width, 261, 55, 1149) is None


def test_the_login_picks_the_account_on_a_dms_greeter(monkeypatch):
    # bonito:niri's DMS greeter opens on "Select user..." (medium run 45828155977).
    screens = {
        "g.png": [("Select", 538, 486, 40, 11), ("user...", 583, 488, 38, 8)],
        "5-greeter-users": [("tester", 594, 437, 38, 12), ("Auto-login", 578, 537, 70, 12)],
    }
    clicks = []

    class FakeQmp:
        def run(self, *cmds):
            clicks.append(cmds)

    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(run_e2e.ocr_fallback, "ocr_available", lambda: True)
    monkeypatch.setattr(run_e2e.ocr_fallback, "words", lambda png, **_k: screens.get(png, []))
    run_e2e.pick_greeter_user(lambda name: name, FakeQmp(), "g.png")
    assert len(clicks) == 2
    # Another greeter (no "Select user..."): nothing is pressed.
    clicks.clear()
    screens["g.png"] = [("Password", 500, 480, 70, 12)]
    run_e2e.pick_greeter_user(lambda name: name, FakeQmp(), "g.png")
    assert clicks == []


def test_the_emergency_lines_type_on_a_us_keyboard():
    assert run_e2e.qcodes("ls -l /a.b=1,c") == [
        "l", "s", "spc", "minus", "l", "spc", "slash", "a", "dot", "b", "equal", "1",
        "comma", "c", "ret",
    ]
    for line in run_e2e.EMERGENCY_LINES:
        assert run_e2e.qcodes(line)[-1] == "ret"
    try:
        run_e2e.qcodes("a | b")
    except ValueError:
        pass
    else:
        raise AssertionError("a pipe has no plain qcode")


def emergency_fakes(monkeypatch, screen):
    keys, dumps = [], []

    class FakeQmp:
        def send_keys(self, *k):
            keys.extend(k)

        def screendump(self, path):
            dumps.append(Path(path).name)

    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(run_e2e, "to_png", lambda ppm, png: png)
    monkeypatch.setattr(run_e2e.ocr_fallback, "ocr_text", lambda _p: screen)
    return FakeQmp(), keys, dumps


def test_a_failed_boot_photographs_the_emergency_shell(tmp_path, monkeypatch):
    qmp, keys, dumps = emergency_fakes(monkeypatch, "entering emergency mode. press enter for maintenance")
    assert run_e2e.emergency_status(qmp, tmp_path, "cdrom") is True
    assert keys[0] == "ret"
    numbered = [d for d in dumps if "failed" in d]
    assert numbered == [f"cdrom-0-boot-failed-{n}.ppm" for n in range(1, len(run_e2e.EMERGENCY_LINES) + 1)]
    assert keys.count("ret") == 1 + 2 * len(run_e2e.EMERGENCY_LINES)


def test_a_live_desktop_that_never_answers_ssh_gets_no_keys(tmp_path, monkeypatch):
    # brussels:xfce run 45910882687: the keys went into the installer's language search box.
    qmp, keys, dumps = emergency_fakes(monkeypatch, "welcome search languages english deutsch")
    assert run_e2e.emergency_status(qmp, tmp_path, "usb") is False
    assert keys == []
    assert dumps == ["usb-0-boot-probe.ppm"]


def test_the_recovery_key_check_tries_the_keyslots_only():
    # cryptsetup open tries LUKS2 tokens before the key file: with the
    # systemd-tpm2 token on, a TPM install would pass any key.
    # --disable-external-tokens stops plugin tokens only; the token type no
    # volume has also stops the built-in ones (luks2-keyring).
    check = run_e2e.RECOVERY_KEY_CHECK
    assert "--test-passphrase" in check
    assert "--disable-external-tokens" in check
    assert "--token-type=fisherman-keyslots-only" in check
    assert "--key-file=-" in check


def test_the_disk_passphrase_is_typed_only_when_the_boot_screen_asks(tmp_path, monkeypatch):
    keys = []

    class FakeQmp:
        def screendump(self, path):
            pass

        def send_keys(self, *k):
            keys.extend(k)

    monkeypatch.setattr(run_e2e, "to_png", lambda ppm, png: png)
    ppm = tmp_path / "probe.ppm"
    for screen, typed in (
        ("starting plymouth", False),
        ("please enter passphrase for disk root (luks-1234)!", True),
        ("please unlock disk root:", True),
    ):
        keys.clear()
        monkeypatch.setattr(run_e2e.ocr_fallback, "ocr_text", lambda _p, screen=screen: screen)
        assert run_e2e.type_disk_passphrase(FakeQmp(), ppm) is typed
        assert (keys == [*run_e2e.E2E_PASSWORD, "ret"]) is typed
        assert typed or keys == []


def test_a_boot_that_ssh_never_reached_carries_the_last_serial_lines(tmp_path):
    """albacore:kde run 45931354890: the first look at the cause is the serial log."""
    log = tmp_path / "serial-usb.log"
    lines = [f"[{n:4}.000] line {n}" for n in range(200)]
    log.write_text("\n".join(lines[:100]) + "\n\x1b[1;31mFAILED\x1b[0m start of x\r\n\n" + "\n".join(lines[100:]) + "\n")
    error = run_e2e.failed_boot_error(DriverError("guest sshd never answered"), log)
    assert error.startswith("guest sshd never answered\n--- last 80 lines of serial-usb.log ---\n")
    body = error.split("---\n", 1)[1].splitlines()
    assert len(body) == 80
    assert body[-1] == "[ 199.000] line 199"
    assert "\x1b" not in error and "\r" not in error
    # Blank lines do not count, and the older lines are cut.
    assert "line 100" not in error and "line 120" in error


def test_a_boot_without_serial_output_keeps_its_error(tmp_path):
    exc = DriverError("guest sshd never answered")
    assert run_e2e.failed_boot_error(exc, tmp_path / "no-such.log") == "guest sshd never answered"
    empty = tmp_path / "serial-cdrom.log"
    empty.write_text("\n\n")
    assert run_e2e.failed_boot_error(exc, empty) == "guest sshd never answered"


def test_the_stage_record_of_a_boot_that_ssh_never_reached_holds_the_serial_tail(tmp_path, monkeypatch):
    import io
    import types

    work, shots, evidence = tmp_path / "work", tmp_path / "shots", tmp_path / "evidence"
    for d in (work, shots, evidence):
        d.mkdir()
    (tmp_path / "key.pub").write_text("ssh-ed25519 AAAA test\n")
    (tmp_path / "vars.fd").write_text("")
    args = types.SimpleNamespace(
        work=str(work), medium="m.iso", ssh_port=2222, ssh_key=str(tmp_path / "key"),
        ovmf_code="/code.fd", ovmf_vars=str(tmp_path / "vars.fd"), target_size="1G",
        tpm=False, offline=False, virgl=False, kvm=False,
    )
    (work / "target-usb.qcow2").write_text("")
    (work / "serial-usb.log").write_text("Booting `Albacore (ostree:0)'\nLoading initrd\n")
    monkeypatch.setattr(run_e2e, "build_qemu_cmd", lambda *_a, **_k: ["qemu"])
    monkeypatch.setattr(
        run_e2e.subprocess,
        "Popen",
        lambda _c, **_k: types.SimpleNamespace(
            poll=lambda: None, terminate=lambda: None, wait=lambda **_k: 0, stderr=io.BytesIO()
        ),
    )
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)

    def never(*_a, **_k):
        raise DriverError("guest sshd never answered")

    monkeypatch.setattr(run_e2e, "wait_ssh", never)

    class NoQmp:
        def __init__(self, *_a):
            pass

        def screendump(self, _p):
            raise DriverError("no QMP in the test")

    monkeypatch.setattr(run_e2e, "Qmp", NoQmp)
    assert run_e2e.run_boot(args, "usb", shots, evidence) == 1
    record = json.loads((evidence / "usb-stages.json").read_text())
    error = record["stages"][0]["error"]
    assert record["stages"][0]["id"] == "live-boot"
    assert "guest sshd never answered" in error
    assert "Booting `Albacore (ostree:0)'" in error and "Loading initrd" in error


def test_the_first_boot_driver_presses_start_setup():
    """gnome-initial-setup 49 opens on a Welcome page whose only button is
    "Start Setup" (bonito:tuna run 45996411588 never got past it)."""
    assert "Start Setup" in run_e2e.GIS_NAMES


def test_a_blank_desktop_picture_is_taken_again_then_counts_as_blank(monkeypatch):
    """Stages 5-7 fail on a one-colour picture (albacore:kde run 46083819054)."""
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    taken = []

    def shot(name):
        taken.append(name)
        return f"{name}-{len(taken)}.png"

    # Black while the system boots, then the desktop: not blank.
    monkeypatch.setattr(run_e2e, "blank", lambda png: png.endswith("-1.png"))
    assert run_e2e.settled_shot(shot, "7-switch") == ("7-switch-2.png", False)
    # Black every time: blank after every try.
    taken.clear()
    monkeypatch.setattr(run_e2e, "blank", lambda _png: True)
    assert run_e2e.settled_shot(shot, "6-desktop-status", tries=3) == ("6-desktop-status-3.png", True)
    assert taken == ["6-desktop-status"] * 3
    # No picture at all is no proof of a desktop.
    assert run_e2e.settled_shot(lambda _n: None, "5-login", tries=2) == (None, True)
    assert "journalctl -b" in run_e2e.DESKTOP_DIAG and "/dev/dri" in run_e2e.DESKTOP_DIAG


def test_the_emergency_shell_capture_types_only_known_keys():
    """Every character of the capture commands has a QMP key, and the first
    command sends the shell's output to the serial port (the installed boot
    has no console, gurnard:pantheon run 46083846171)."""
    assert run_e2e.EMERGENCY_COMMANDS[0] == "exec >/dev/ttyS0 2>&1"
    sent = []

    class Fake(run_e2e.Qmp):
        def __init__(self):
            pass

        def run(self, cmd):
            sent.append(cmd)

        def send_keys(self, *keys):
            sent.append(keys)

    fake = Fake()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(run_e2e.time, "sleep", lambda _s: None)
        for line in run_e2e.EMERGENCY_COMMANDS:
            fake.type_line(line)
    assert sent
    with pytest.raises(run_e2e.DriverError):
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(run_e2e.time, "sleep", lambda _s: None)
            fake.type_line("\u00e9")


def test_the_first_boot_driver_names_the_device():
    """io.elementary.initial-setup holds "Finish Setup" until the device name is
    filled (gurnard:pantheon run 46109887836: six 'no button' steps)."""
    assert run_e2e.setup_entry_value({"name": "Device name"}, "") == "e2e-host"
    assert run_e2e.setup_entry_value({"name": "Full Name"}, "") == "Tester"


@pytest.mark.parametrize(
    ("sessions", "want"),
    [
        # A greeter belongs to the display manager's user: gurnard:pantheon
        # run 46112524928 counted it as a desktop.
        ("c4 106 lightdm seat0 - active no -\n", False),
        ("c1 60578 gdm seat0 tty1 active no -\n", False),
        ("c2 977 sddm seat0 tty2 active no -\n", False),
        ("2 1000 tester seat0 tty2 active no -\n", True),
        ("2 1000 tester seat0 - active no -\n25 0 root - - active no -\n", True),
        # The user without a seat (ssh) is no desktop.
        ("36 1000 tester - pts/0 active no -\n", False),
        ("", False),
    ],
)
def test_only_a_session_of_the_user_on_a_seat_is_a_desktop(sessions, want):
    assert run_e2e.user_session(sessions) is want


def test_the_login_diagnostics_never_print_the_hash():
    """The probe names the hash type (four characters) and nothing more."""
    probe = run_e2e.LOGIN_DIAGNOSTICS
    assert "cut -d: -f2 | cut -c1-4" in probe
    for want in ("lightdm", "/var/log/lightdm", "ausearch", ".xsession-errors", "loginctl list-sessions",
                 "lightdm --show-config", "/usr/share/wayland-sessions", "AccountsService/users"):
        assert want in probe
    subprocess.run(["bash", "-n", "-c", probe], check=True)


def test_stage_6_and_7_fail_without_a_user_session():
    """A greeter on screen is no desktop (like the black-screen case)."""
    src = Path(run_e2e.__file__).read_text()
    assert '"status": "fail" if dark or not desktop or shell_missing or not picture_ok else "pass"' in src
    assert 'if desktop:\n            record["status"] = "pass"' in src


def test_a_pantheon_session_without_panel_and_dock_is_no_desktop():
    """gurnard:pantheon run 46122173243: gala and a '+' on the wallpaper."""
    gala_only = "gala\n/usr/bin/io.elementary.gala\ngnome-session --session=pantheon\n"
    assert run_e2e.missing_shell("pantheon", gala_only) == ["io.elementary.wingpanel", "io.elementary.dock"]
    full = gala_only + "io.elementary.wingpanel\nio.elementary.dock\n"
    assert run_e2e.missing_shell("pantheon", full) == []
    # Flavors with no list are not checked here.
    assert run_e2e.missing_shell("gnome", "") == []
    subprocess.run(["bash", "-n", "-c", run_e2e.SHELL_DIAGNOSTICS], check=True)


def test_an_xfce_cell_needs_the_xfce_panel():
    """brussels:xfce run 46211400923: a GNOME Shell session passed stage 6."""
    gnome = "gnome-shell\n/usr/libexec/gnome-session-binary\n"
    assert run_e2e.missing_shell("xfce", gnome) == ["xfce4-panel"]
    assert run_e2e.missing_shell("xfce-nvidia", gnome) == ["xfce4-panel"]
    assert run_e2e.missing_shell("xfce", gnome + "xfce4-panel --display=:0\n") == []


def test_a_pantheon_picture_needs_a_clock_and_launchers(monkeypatch):
    """gurnard:pantheon run 46122173243: wallpaper and a lone '+' with every
    shell process running is no desktop."""
    monkeypatch.setattr(run_e2e, "top_bar_clock", lambda png: False)
    monkeypatch.setattr(run_e2e, "dock_icon_count", lambda png: 5)
    assert run_e2e.picture_verdict("pantheon", "x.png")[0] is False
    monkeypatch.setattr(run_e2e, "top_bar_clock", lambda png: True)
    monkeypatch.setattr(run_e2e, "dock_icon_count", lambda png: 0)
    assert run_e2e.picture_verdict("pantheon", "x.png")[0] is False
    monkeypatch.setattr(run_e2e, "dock_icon_count", lambda png: 5)
    ok, evidence = run_e2e.picture_verdict("pantheon", "x.png")
    assert ok and evidence["dock-launcher-icons"] == 5
    # No OCR or ffmpeg (None) never fails on its own; other flavors are not judged here.
    monkeypatch.setattr(run_e2e, "top_bar_clock", lambda png: None)
    monkeypatch.setattr(run_e2e, "dock_icon_count", lambda png: None)
    assert run_e2e.picture_verdict("pantheon", "x.png")[0] is True
    assert run_e2e.picture_verdict("gnome", "x.png") == (True, {})


def test_the_dock_counter_reads_the_launchers_of_the_picture(tmp_path):
    """gurnard:pantheon run 46167189245: a real desktop whose dock the AT-SPI tree
    names as one node, "!": five icons (files, mail, tasks, calendar, photos) on
    the panel; the no-shell picture has none."""
    import shutil

    if not shutil.which("ffmpeg"):
        return  # The Unit Tests job installs it; the ratchet allows no new skips.
    fixtures = Path(__file__).parent / "fixtures/installer-e2e"
    assert run_e2e.dock_icon_count(fixtures / "pantheon-desktop-6.png") == 5
    assert run_e2e.dock_icon_count(fixtures / "pantheon-no-shell-6.png") == 0


def test_the_clock_reader_says_no_on_the_wallpaper_and_lone_plus_picture(tmp_path):
    """The picture of run 46122173243 (wallpaper, '+'): no clock in the top strip."""
    import shutil

    import ocr_fallback

    src = Path(__file__).parent / "fixtures/installer-e2e/pantheon-no-shell-6.png"
    assert src.exists()
    if not (shutil.which("ffmpeg") and ocr_fallback.ocr_available()):
        # The Unit Tests job installs both; the ratchet allows no new skips.
        return
    png = tmp_path / "shot.png"
    png.write_bytes(src.read_bytes())
    assert run_e2e.top_bar_clock(png) is False


def test_the_clock_reader_finds_the_centred_clock_over_a_busy_wallpaper(tmp_path):
    """marlin:pantheon installer run 47546954639 (both boots): the picture shows
    "Sat, Dec 5 17:59" in the top bar, but the whole strip read as noise over the
    wallpaper's stars, so stage 6 reported a login screen. The fixture is the top
    40 rows of that picture, which is all the reader looks at."""
    import shutil

    import ocr_fallback

    src = Path(__file__).parent / "fixtures/installer-e2e/marlin-pantheon-desktop-6-topbar-strip.png"
    assert src.exists()
    if not (shutil.which("ffmpeg") and ocr_fallback.ocr_available()):
        # The Unit Tests job installs both; the ratchet allows no new skips.
        return
    png = tmp_path / "shot.png"
    png.write_bytes(src.read_bytes())
    assert run_e2e.top_bar_clock(png) is True


def test_qemu_gl_display_faults_are_found_in_its_log(tmp_path):
    """Run 46150465103 (bonito:niri, hosted): these lines came with every frozen picture."""
    log = tmp_path / "qemu-usb.log"
    log.write_text(
        "MESA-LOADER: failed to retrieve device information\n"
        "qemu-system-x86_64: egl: eglMakeCurrent failed: EGL_BAD_ACCESS\n"
        "make_current: Error switching context: -1\n"
        'vrend_decode_ctx_submit_cmd: context error reported 4 "quickshell" Illegal command buffer 852011\n'
    )
    assert len(run_e2e.host_display_fault(log)) == 2
    clean = tmp_path / "qemu-cdrom.log"
    clean.write_text("MESA-LOADER: failed to retrieve device information\n")
    assert run_e2e.host_display_fault(clean) == []
    assert run_e2e.host_display_fault(tmp_path / "missing.log") == []


def test_the_guest_picture_is_kept_only_when_it_is_a_png(tmp_path, monkeypatch):
    args = type("Args", (), {"ssh_port": 2222, "ssh_key": "id"})()
    replies = iter(
        [
            subprocess.CompletedProcess([], 0, b"\x89PNG\r\n\x1a\nrest", b""),
            subprocess.CompletedProcess([], 1, b"", b"no compositor"),
            subprocess.CompletedProcess([], 0, b"not a picture", b""),
        ]
    )
    seen = []

    def fake_run(cmd, **_kw):
        seen.append(cmd)
        return next(replies)

    monkeypatch.setattr(run_e2e.subprocess, "run", fake_run)
    out = tmp_path / "usb-3-install-poll-guest.png"
    assert run_e2e.guest_picture(args, out) == out
    assert out.read_bytes().startswith(b"\x89PNG")
    assert run_e2e.guest_picture(args, tmp_path / "b.png") is None
    assert run_e2e.guest_picture(args, tmp_path / "c.png") is None
    # grim first, niri's own screenshot action when there is no grim.
    assert "grim -" in seen[0][-1] and "screenshot-screen" in seen[0][-1]


def test_the_display_record_is_its_own_field_and_no_verdict(tmp_path, monkeypatch):
    monkeypatch.setitem(
        run_e2e.DISPLAY_RECORDS, "usb", {"source": "vnc", "host-display-fault": {"lines": 18}}
    )
    done = [{"id": s, "status": "pass"} for s in ("live-boot", "installer-pages")]
    assert run_e2e.finish(tmp_path, "usb", done, 0) == 0
    record = json.loads((tmp_path / "usb-stages.json").read_text())
    assert record["display"]["host-display-fault"] == {"lines": 18}
    assert "note" not in record["display"]
    failed = [*done, {"id": "install", "status": "fail"}]
    assert run_e2e.finish(tmp_path, "usb", failed, 1) == 1
    record = json.loads((tmp_path / "usb-stages.json").read_text())
    assert "not a frontend failure" in record["display"]["note"]


def test_qemu_stderr_goes_to_the_job_log_and_to_its_file(tmp_path, capfdbinary):
    proc = subprocess.Popen(
        [sys.executable, "-c", "import sys; sys.stderr.write('egl: eglMakeCurrent failed\\n')"],
        stderr=subprocess.PIPE,
    )
    run_e2e.tee_lines(proc.stderr, tmp_path / "qemu-usb.log")
    proc.wait()
    assert b"eglMakeCurrent failed" in capfdbinary.readouterr().err
    assert run_e2e.host_display_fault(tmp_path / "qemu-usb.log")


# Screen recording (--record-fps): opt-in footage for the install walkthrough
# video. Falsification: a recording that is on by default, that shares the
# stages' QMP socket, that drops wall-clock time when a grab is slow, or whose
# index loses the stage shots all fail here.


def _copy_encoder(out, fps):
    """A stand-in for ffmpeg: stdin bytes into the output file."""
    code = "import shutil, sys; shutil.copyfileobj(sys.stdin.buffer, open(sys.argv[1], 'wb'))"
    return [sys.executable, "-c", code, str(out)]


def _frame(n, w=4, h=2):
    return b"P6\n%d %d\n255\n" % (w, h) + bytes([n % 256, 0, 0]) * (w * h)


def test_recording_is_off_by_default_and_has_its_own_qmp_socket(tmp_path):
    assert run_e2e.main(["--dry-run", "--work", str(tmp_path / "w")]) == 0
    plain = run_e2e.build_qemu_cmd("m.iso", "t.qcow2", tmp_path, 2222, "cdrom", "/code.fd")
    assert plain.count("-qmp") == 1
    rec = run_e2e.build_qemu_cmd(
        "m.iso", "t.qcow2", tmp_path, 2222, "cdrom", "/code.fd", record=True
    )
    sockets = [rec[i + 1] for i, arg in enumerate(rec) if arg == "-qmp"]
    assert len(sockets) == 2
    assert sockets[0].startswith(f"unix:{tmp_path}/qmp.sock")
    assert sockets[1].startswith(f"unix:{tmp_path}/{run_e2e.RECORD_QMP}")


def test_recording_dry_run_names_the_videos(tmp_path, capsys):
    work = tmp_path / "w"
    argv = ["--dry-run", "--work", str(work), "--boot", "usb", "--record-fps", "10"]
    assert run_e2e.main(argv) == 0
    out = capsys.readouterr().out
    assert f"recording: {work}/recordings/usb-live.mp4, usb-installed.mp4 at 10 fps" in out
    assert not work.exists()


def test_recorder_keeps_wall_clock_time_and_indexes_stage_shots(tmp_path):
    n = [0]

    def slow_grab():
        # Slower than the frame interval: the recorder repeats frames.
        n[0] += 1
        time.sleep(0.25)
        return _frame(n[0])

    rec = run_e2e.ScreenRecorder(
        tmp_path / "s", tmp_path / "rec" / "usb-live.mp4", 10, grab=slow_grab, encoder=_copy_encoder
    ).start()
    time.sleep(0.6)
    rec.mark("1-live-boot")
    time.sleep(0.6)
    assert rec.stop() == tmp_path / "rec" / "usb-live.mp4"
    index = json.loads((tmp_path / "rec" / "usb-live.json").read_text())
    # About 1.2 s at 10 fps, though only about five grabs finished.
    assert 9 <= index["frames"] <= 16
    assert n[0] < index["frames"]
    assert index["marks"][0]["shot"] == "1-live-boot"
    assert 0.4 <= index["marks"][0]["t"] <= 0.9
    assert (tmp_path / "rec" / "usb-live.mp4").stat().st_size == index["frames"] * len(_frame(0))


def test_a_held_recorder_takes_no_screendump(tmp_path):
    grabs = [0]

    def grab():
        grabs[0] += 1
        return _frame(grabs[0])

    rec = run_e2e.ScreenRecorder(tmp_path / "s", tmp_path / "v.mp4", 20, grab=grab, encoder=_copy_encoder)
    rec.hold(True)
    rec.start()
    time.sleep(0.3)
    assert grabs[0] == 0
    rec.hold(False)
    time.sleep(0.3)
    rec.stop()
    assert grabs[0] > 0


def test_recorder_survives_grab_errors_and_a_vm_that_ends(tmp_path):
    calls = [0]

    def flaky_grab():
        calls[0] += 1
        if calls[0] % 2:
            raise DriverError("QMP connect failed")
        return _frame(calls[0])

    vm = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.5)"])
    rec = run_e2e.ScreenRecorder(
        tmp_path / "s", tmp_path / "v.mp4", 10, proc=vm, grab=flaky_grab, encoder=_copy_encoder
    ).start()
    vm.wait()
    time.sleep(0.5)
    # The loop ended with the VM; stop() still writes the video and the index.
    assert rec.stop() == tmp_path / "v.mp4"
    index = json.loads((tmp_path / "v.json").read_text())
    assert index["grab_errors"] >= 1 and index["frames"] >= 1


def test_recorder_with_no_picture_writes_no_video(tmp_path):
    def never():
        raise DriverError("QMP connect failed: no such file")

    rec = run_e2e.ScreenRecorder(
        tmp_path / "s", tmp_path / "v.mp4", 10, grab=never, encoder=_copy_encoder
    ).start()
    time.sleep(0.3)
    # No frame: the stop reports no video, and the stages go on.
    assert rec.stop() is None
    assert json.loads((tmp_path / "v.json").read_text())["frames"] == 0


def test_record_mark_without_a_recording_is_a_no_op():
    run_e2e.RECORDERS.pop("usb", None)
    run_e2e.record_mark("usb", "2-page-01")
    run_e2e.stop_recording("usb")


def test_recorder_encoder_pads_every_frame_to_one_size(tmp_path):
    cmd = run_e2e.recorder_encoder(tmp_path / "v.mp4", 10)
    flat = " ".join(cmd)
    assert "image2pipe" in flat and "-framerate 10" in flat
    assert "scale=1280:800:force_original_aspect_ratio=decrease" in flat
    assert "pad=1280:800" in flat and "libx264" in flat
    assert cmd[-1] == str(tmp_path / "v.mp4")


@pytest.mark.parametrize(
    "probe, module, mode",
    [
        ("SELINUX=Enforcing\nAPPARMOR=absent\nAPPARMOR_PROFILES=0\nLSM=selinux", "selinux", "Enforcing"),
        ("SELINUX=Permissive\nAPPARMOR=absent", "selinux", "Permissive"),
        ("SELINUX=absent\nAPPARMOR=Y\nAPPARMOR_PROFILES=42\nAPPARMOR_ENFORCING=1\nLSM=apparmor", "apparmor", "Enforcing"),
        ("SELINUX=absent\nAPPARMOR=Y\nAPPARMOR_PROFILES=2\nAPPARMOR_ENFORCING=0", "none", "none"),
        ("SELINUX=absent\nAPPARMOR=Y\nAPPARMOR_PROFILES=2\nAPPARMOR_ENFORCING=", "none", "none"),
        ("SELINUX=absent\nAPPARMOR=Y\nAPPARMOR_PROFILES=2", "none", "none"),
        ("SELINUX=absent\nAPPARMOR=Y\nAPPARMOR_PROFILES=0", "apparmor", "Permissive"),
        ("SELINUX=absent\nAPPARMOR=absent", "none", "none"),
        ("", "none", "none"),
    ],
)
def test_mac_state_names_the_module_and_mode(probe, module, mode):
    state = run_e2e.mac_state(probe)
    assert (state["module"], state["mode"]) == (module, mode)


def test_qemu_cmd_disk_cache_is_opt_in():
    with tempfile.TemporaryDirectory() as work:
        default = run_e2e.build_qemu_cmd("m.iso", "t.qcow2", work, 2222, "cdrom", "/code.fd")
        assert not any("cache=" in a for a in default)
        fast = run_e2e.build_qemu_cmd(
            "m.iso", "t.qcow2", work, 2222, "cdrom", "/code.fd", disk_cache="unsafe"
        )
        assert any(a.startswith("file=t.qcow2,") and a.endswith(",cache=unsafe") for a in fast)


def test_screendump_asks_for_png_and_falls_back_to_ppm(tmp_path):
    seen = []

    class Fake(run_e2e.Qmp):
        def __init__(self, refuse):
            super().__init__(tmp_path / "qmp.sock")
            self.refuse = refuse

        def run(self, *commands):
            args = commands[0]["arguments"]
            seen.append(args["format"])
            if args["format"] == "png" and self.refuse:
                raise run_e2e.DriverError("QMP screendump: unknown format")
            return []

    got = Fake(False).screendump(tmp_path / "s.ppm")
    assert got == tmp_path / "s.png" and seen == ["png"]
    seen.clear()
    got = Fake(True).screendump(tmp_path / "s.ppm")
    assert got == tmp_path / "s.ppm" and seen == ["png", "ppm"]
    seen.clear()
    Fake(False).screendump(tmp_path / "s.ppm", png=False)
    assert seen == ["ppm"]


def test_to_png_keeps_a_screendump_that_is_already_png(tmp_path):
    png = tmp_path / "s.png"
    png.write_bytes(b"png")
    assert run_e2e.to_png(tmp_path / "s.ppm", png) == png


def test_a_finished_lane_frees_its_target_disk_before_the_next_lane(tmp_path, monkeypatch):
    """brussels:xfce run 47538228973: the CD-ROM lane's disk stayed, and the USB
    install ran the runner out of disk."""
    import types

    work = tmp_path / "work"
    seen = []

    def lane(args, boot, shots, evidence):
        seen.append((boot, sorted(p.name for p in work.glob("target-*.qcow2"))))
        (work / f"target-{boot}.qcow2").write_text("installed system")
        return 0

    monkeypatch.setattr(run_e2e, "run_boot", lane)
    args = types.SimpleNamespace(cell="brussels:xfce", work=str(work), dry_run=False, boot="both", offline=False)
    assert run_e2e.run_cell(args) == 0
    assert seen == [("cdrom", []), ("usb", [])]
    assert not list(work.glob("target-*.qcow2"))
    assert json.loads((work / "evidence" / "results.json").read_text())["boot"] == {"cdrom": 0, "usb": 0}


def test_shell_diagnostics_keep_a_rust_panic_and_core_dumps(tmp_path):
    """wolffish:cosmic run 47905867282: cosmic-panel exited 101 eleven times and
    the 80-line journal tail held only the restarts, never the panic."""
    import os
    bindir = tmp_path / "bin"
    bindir.mkdir()
    noise = "".join(f"[ {n}.0] host cosmic-session[1]: ERROR pipewire service exited in error\\n" for n in range(200))
    panic = ("[ 5.0] host cosmic-panel[9]: thread 'main' panicked at src/main.rs:42:5:\\n"
             "[ 5.0] host cosmic-panel[9]: no audio device\\n")
    stubs = {
        "journalctl": f"#!/bin/sh\nprintf '{panic}{noise}'\n",
        "coredumpctl": "#!/bin/sh\necho \"coredumpctl $*\"\n",
        "id": "#!/bin/sh\necho 1000\n",
        "runuser": "#!/bin/sh\nexit 0\n",
        "ps": "#!/bin/sh\nexit 0\n",
    }
    for name, body in stubs.items():
        (bindir / name).write_text(body)
        (bindir / name).chmod(0o755)
    done = subprocess.run(["bash", "-c", run_e2e.SHELL_DIAGNOSTICS], capture_output=True, text=True,
                          env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"})
    out = done.stdout
    section = out[out.index("--- rust panics"):out.index("--- core dumps")]
    assert "panicked at src/main.rs:42:5" in section
    assert "no audio device" in section
    assert "coredumpctl list" in out and "coredumpctl info" in out


def test_live_boot_diagnostics_keep_the_session_journal(tmp_path):
    """wolffish:cosmic run 48546032680: live boot logged only "cosmic-comp ...
    failed with code 1", and systemd-resolved's lines filled the system tail."""
    import os
    bindir = tmp_path / "bin"
    bindir.mkdir()
    resolved = "".join(
        f"Dec 10 wolffish systemd-resolved[5]: Using degraded feature set UDP for DNS server {n}\\n"
        for n in range(100))
    session = "[ 9.0] wolffish cosmic-comp[7]: ERROR no usable render node\\n"
    stubs = {
        # The session journal is read by uid; the system tail by priority.
        "journalctl": ("#!/bin/sh\ncase \"$*\" in *_UID=*) printf '%b' '" + session + "';; esac\n"
                       "printf '%b' '" + resolved + "'\n"),
        "sudo": "#!/bin/sh\nshift\nexec \"$@\"\n",
        "id": "#!/bin/sh\necho 1000\n",
        # The host's pgrep would list this command line itself.
        "pgrep": "#!/bin/sh\nexit 1\n",
    }
    for name, body in stubs.items():
        (bindir / name).write_text(body)
        (bindir / name).chmod(0o755)
    done = subprocess.run(["bash", "-c", run_e2e.LIVE_BOOT_DIAGNOSTICS], capture_output=True, text=True, check=False,
                          env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"})
    out = done.stdout
    assert "no usable render node" in out[out.index("--- live session journal"):]
    assert "Using degraded feature set" not in out


def test_unlock_waits_for_the_done_button_to_draw(monkeypatch):
    """wolffish:cosmic run 48612894514: 2 s after the box was ticked the page
    still had no Done button, so the harness never clicked it."""
    frames = iter([None, None, (900, 550)])
    monkeypatch.setattr(run_e2e.ocr_fallback, "raw_rgb", lambda png: png)
    monkeypatch.setattr(run_e2e.ocr_fallback, "accent_button", lambda rgb, w, h: next(frames))
    slept = []
    button = run_e2e.wait_for_accent_button(lambda name: b"png", sleep=slept.append)
    assert button == (900, 550)
    assert len(slept) == 3


def test_unlock_stops_waiting_for_a_button_that_never_draws(monkeypatch):
    monkeypatch.setattr(run_e2e.ocr_fallback, "raw_rgb", lambda png: png)
    monkeypatch.setattr(run_e2e.ocr_fallback, "accent_button", lambda rgb, w, h: None)
    slept = []
    assert run_e2e.wait_for_accent_button(lambda name: b"png", wait=10, step=2, sleep=slept.append) is None
    assert sum(slept) == 10


@pytest.mark.parametrize("has_runuser", [True, False])
def test_as_user_needs_no_runuser(tmp_path, has_runuser):
    """Run 48678087627 (ohio:tuna): freedesktop-sdk builds util-linux without
    runuser, so stage 5's AT-SPI dump failed with "runuser: command not found"
    and the first-boot app was never driven. as_user takes runuser where the
    image has it, else setpriv, and runs the same command either way."""
    stubs = tmp_path / "bin"
    stubs.mkdir()
    scripts = {
        "id": "echo 1000",
        "setpriv": 'echo "setpriv $*"; while [ "$1" != -- ]; do shift; done; shift; exec "$@"',
        "echo": 'printf "%s\\n" "$*"',
    }
    if has_runuser:
        scripts["runuser"] = 'echo "runuser $*"; while [ "$1" != -- ]; do shift; done; shift; exec "$@"'
    for name, body in scripts.items():
        stub = stubs / name
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(0o755)
    seen = subprocess.run(
        ["/bin/sh", "-c", run_e2e.AS_USER + "as_user tester echo ran"],
        env={"PATH": str(stubs)},
        capture_output=True,
        text=True,
        check=False,
    ).stdout.splitlines()
    assert seen[-1] == "ran"
    if has_runuser:
        assert seen[0] == "runuser -u tester -- echo ran"
    else:
        assert seen[0] == "setpriv --reuid=tester --regid=1000 --init-groups --reset-env -- echo ran"


def test_the_first_boot_app_is_driven_without_runuser():
    command = run_e2e.initial_setup_command(type("A", (), {"ssh_port": 2222, "ssh_key": "k"})(), "dump")[-1]
    assert command.startswith(run_e2e.AS_USER) and "runuser -u" not in command.replace(run_e2e.AS_USER, "")


@pytest.mark.parametrize("runtime_dir", [None, "/run/user/4242"])
def test_a_login_without_a_logind_session_still_finds_the_runtime_dir(tmp_path, runtime_dir):
    """Run 48680910185 (tromso:kde): sshd registered no logind session, so the
    login had no XDG_RUNTIME_DIR and the stamp lookup read
    /tuna-installer-ready while the installer was running. The commands that
    read the runtime dir fall back to /run/user/UID, and keep a set one."""
    stubs = tmp_path / "bin"
    stubs.mkdir()
    (stubs / "id").write_text("#!/bin/sh\necho 1000\n")
    (stubs / "id").chmod(0o755)
    env = {"PATH": f"{stubs}:/usr/bin:/bin"}
    if runtime_dir:
        env["XDG_RUNTIME_DIR"] = runtime_dir
    seen = subprocess.run(
        ["/bin/sh", "-c", run_e2e.RUNTIME_DIR + 'echo "$XDG_RUNTIME_DIR"'],
        env=env, capture_output=True, text=True, check=False,
    ).stdout.strip()
    assert seen == (runtime_dir or "/run/user/1000")
    for command in (run_e2e.STAMP_LOOKUP, run_e2e.ENABLE_A11Y, run_e2e.LIVE_BOOT_DIAGNOSTICS):
        assert command.startswith(run_e2e.RUNTIME_DIR)
    tree_dump = load("tree_dump")
    assert "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bus" in tree_dump.GUEST_BUS


def test_the_ocr_walk_does_not_click_passphrase_when_tpm_is_already_selected(monkeypatch):
    """Run 48900317732 (yellowfin:niri cdrom-2-ocr-04.png): when TPM is already
    active on niri's Encryption page (no passphrase placeholder inputs and OCR
    did not return a clickable TPM row), the walk must advance via Continue
    instead of clicking the Passphrase radio row and toggling TPM off."""
    row = "5\t1\t1\t1\t1\t{n}\t{x}\t{y}\t60\t20\t90\t{text}"

    def page(*words):
        return ocr_fallback.parse_tsv(
            "header\n" + "\n".join(row.format(n=i, x=x, y=y, text=t) for i, (t, x, y) in enumerate(words))
        )

    encryption_tpm_on = page(
        ("Step", 86, 236), ("5", 166, 236), ("of", 196, 236), ("11", 236, 236),
        ("-", 276, 244), ("Encryption", 296, 236),
        ("Passphrase", 118, 450),
    )
    installing = page(
        ("Step", 86, 236), ("8", 166, 236), ("of", 196, 236), ("11", 236, 236),
        ("-", 276, 244), ("Installing", 296, 236),
    )
    pages = iter([encryption_tpm_on, installing])
    clicks, keys = [], []

    class FakeQmp:
        def run(self, *commands):
            clicks.append(commands)

        def send_keys(self, *k):
            keys.append(k)

    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(ocr_fallback, "words", lambda _png: next(pages))
    monkeypatch.setattr(ocr_fallback, "raw_rgb", lambda _png: b"")
    monkeypatch.setattr(ocr_fallback, "accent_button", lambda *_a: (1189, 696))
    run_e2e.walk_ocr(lambda _name: "x.png", FakeQmp(), {}, tpm=True)
    assert keys == []
    assert len(clicks) == 1
    assert clicks[0][0]["arguments"]["events"][0]["data"]["value"] == run_e2e.click_at(1189, 696)[0]["arguments"]["events"][0]["data"]["value"]


def test_progress_log_mentioning_a_recovery_key_does_not_end_the_install():
    log = "only the tpm unlocks this disk: add a recovery key before changing firmware settings"
    assert not run_e2e.ocr_install_ended("installing", log)
    assert run_e2e.ocr_install_ended("recovery key", "back up recovery key")
    assert run_e2e.ocr_install_ended("", "save your recovery key")
    assert run_e2e.ocr_install_ended("", "tunaos is installed")
    assert not run_e2e.ocr_install_ended("", "copying the installer image")


def test_timed_stages_records_seconds_per_stage_with_fake_clock():
    """stage_seconds comes from the clock; a stage that never ran has no key (#5089)."""
    run_e2e = load("run_e2e")
    ticks = iter([0.0, 10.0, 25.5, 125.5])
    stages_ = run_e2e.TimedStages(clock=lambda: next(ticks))
    stages_.append({"id": "live-boot", "status": "pass"})
    stages_.append({"id": "installer-pages", "status": "pass"})
    stages_.append({"id": "install", "status": "pass"})
    assert stages_.seconds == {"1": 10.0, "2": 15.5, "3": 100.0}
    assert "4" not in stages_.seconds


def test_finish_writes_stage_seconds_and_disk_cache(tmp_path):
    run_e2e = load("run_e2e")
    ticks = iter([0.0, 5.0])
    stages_ = run_e2e.TimedStages(clock=lambda: next(ticks))
    stages_.append({"id": "live-boot", "status": "pass"})
    run_e2e.RUN_META["disk_cache"] = "unsafe"
    try:
        run_e2e.finish(tmp_path, "cdrom", stages_, code=1)
    finally:
        run_e2e.RUN_META["disk_cache"] = "none"
    rec = json.loads((tmp_path / "cdrom-stages.json").read_text())
    assert rec["stage_seconds"] == {"1": 5.0}
    assert rec["disk_cache"] == "unsafe"


def test_compare_paths_records_disk_cache_and_stage_seconds(tmp_path, capsys):
    compare = load("compare_paths")
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    (evidence / "cdrom-stages.json").write_text(
        json.dumps(
            {
                "boot": "cdrom",
                "code": 0,
                "stages": [{"id": "live-boot", "status": "pass"}],
                "disk_cache": "unsafe",
                "stage_seconds": {"3": 412.7},
            }
        )
    )
    (evidence / "usb-stages.json").write_text(
        json.dumps({"boot": "usb", "code": 0, "stages": [{"id": "live-boot", "status": "pass"}]})
    )
    medium = tmp_path / "medium.iso"
    medium.write_bytes(b"0")
    summary = tmp_path / "summary.md"
    out = tmp_path / "comparison.json"
    args = ["--evidence", str(evidence), "--medium", str(medium), "--out", str(out)]
    assert compare.main(args + ["--summary", str(summary)]) == 0
    data = json.loads(out.read_text())
    assert data["disk_cache"] == "unsafe"
    assert data["stage_seconds"] == {"cdrom": {"3": 412.7}, "usb": {}}
    text = summary.read_text()
    assert "disk_cache: unsafe" in text
    assert "| cdrom | 3 | 412.7 |" in text
    assert "stage3_seconds=cdrom:412.7" in capsys.readouterr().out


def test_compare_paths_accepts_files_without_timing_keys(tmp_path):
    compare = load("compare_paths")
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    (evidence / "usb-stages.json").write_text(json.dumps({"stages": []}))
    medium = tmp_path / "m.iso"
    out = tmp_path / "c.json"
    summary = tmp_path / "s.md"
    assert (
        compare.main(
            ["--evidence", str(evidence), "--medium", str(medium), "--out", str(out), "--summary", str(summary)]
        )
        == 0
    )
    data = json.loads(out.read_text())
    assert data["disk_cache"] is None
    assert data["stage_seconds"] == {"usb": {}}
    assert "disk_cache: unrecorded" in summary.read_text()


def _qemu(tmp_path, **kwargs):
    return run_e2e.build_qemu_cmd(
        "m.iso", "t.qcow2", tmp_path, 2222, "usb", "/code.fd", ovmf_vars="/vars.fd", kvm=False, **kwargs
    )


def test_secure_boot_adds_smm_and_the_protected_store_and_nothing_else(tmp_path):
    """tunaOS#4955: without the flag the QEMU command is the one of every earlier run."""
    plain, secure = _qemu(tmp_path), _qemu(tmp_path, secure_boot=True)
    assert plain == _qemu(tmp_path, secure_boot=False)
    assert plain[plain.index("-machine") + 1] == "q35" and "-global" not in plain
    at = secure.index("-machine")
    assert secure[at + 1 : at + 4] == ["q35,smm=on", "-global", "driver=cfi.pflash01,property=secure,value=on"]
    assert secure[: at + 1] + ["q35"] + secure[at + 4 :] == plain


def _parsed(monkeypatch, *argv):
    """The args that main() gives to run_cell."""
    seen = []
    monkeypatch.setattr(run_e2e, "run_cell", lambda args: seen.append(args) or 0)
    assert run_e2e.main(["--dry-run", *argv]) == 0
    return seen[0]


def test_the_firmware_files_follow_the_flag_and_explicit_paths_win(monkeypatch):
    share = "/usr/share/OVMF/"
    args = _parsed(monkeypatch)
    assert (args.secure_boot, args.ovmf_code, args.ovmf_vars) == (
        False, share + "OVMF_CODE_4M.fd", share + "OVMF_VARS_4M.fd",
    )
    args = _parsed(monkeypatch, "--secure-boot")
    assert (args.secure_boot, args.ovmf_code, args.ovmf_vars) == (
        True, share + "OVMF_CODE_4M.secboot.fd", share + "OVMF_VARS_4M.ms.fd",
    )
    args = _parsed(monkeypatch, "--secure-boot", "--ovmf-code", "/c.fd", "--ovmf-vars", "/v.fd")
    assert (args.ovmf_code, args.ovmf_vars) == ("/c.fd", "/v.fd")


def test_secure_boot_refuses_the_virgl_firmware(tmp_path, capsys):
    with pytest.raises(SystemExit) as stopped:
        run_e2e.main(["--dry-run", "--secure-boot", "--virgl", "--work", str(tmp_path / "w")])
    assert stopped.value.code != 0
    err = capsys.readouterr().err
    assert "--secure-boot" in err and "--virgl" in err
    with pytest.raises(ValueError):
        _qemu(tmp_path, secure_boot=True, virgl=True)


@pytest.mark.parametrize("flag,mode", [([], "off"), (["--secure-boot"], "on")])
def test_the_dry_run_names_the_secure_boot_mode(tmp_path, capsys, flag, mode):
    assert run_e2e.main(["--dry-run", "--boot", "usb", "--work", str(tmp_path / "w"), *flag]) == 0
    assert f"secure-boot={mode}" in capsys.readouterr().out


SB_ANSWERS = [
    ((0, "   6   0   0   0   1\n"), True, 1),
    ((0, "   6   0   0   0   0\n"), False, 0),
    ((1, "od: SecureBoot-8be4df61: No such file or directory\n"), False, None),
    ((0, ""), False, None),
    # Cut short: the 1 is an attribute byte, not the value.
    ((0, "   6   0   0   1\n"), False, None),
    (subprocess.TimeoutExpired("ssh", 60), False, None),
]


def _guest_answers(monkeypatch, answer):
    asked = []

    def ssh_run(_port, _key, command, **_k):
        asked.append(command)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(run_e2e, "ssh_run", ssh_run)
    return asked


@pytest.mark.parametrize("answer,enabled,value", SB_ANSWERS)
def test_secure_boot_state_comes_from_the_guest_variable(monkeypatch, answer, enabled, value):
    asked = _guest_answers(monkeypatch, answer)
    state = run_e2e.secure_boot_state(types.SimpleNamespace(ssh_port=2222, ssh_key="id"))
    assert "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c" in asked[0]
    assert (state["enabled"], state["value"]) == (enabled, value)
    assert ("error" in state) == (value is None)


def _stage_args(tmp_path, secure_boot):
    return types.SimpleNamespace(
        cell="bonito:kde", work=str(tmp_path), ssh_port=2222, ssh_key="id", secure_boot=secure_boot,
        virgl=False, tpm=False, no_atspi=False, filesystem="btrfs", stamp_timeout=0, candidate="", baseline="",
    )


def _run_the_stages(monkeypatch, tmp_path, secure_boot, live, installed):
    """The stage loop with a guest whose SecureBoot reads `live`, then `installed`."""
    calls = {"restarts": 0, "reads": 0}
    monkeypatch.setattr(run_e2e, "SECURE_BOOT_RECORDS", {})
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(run_e2e, "to_png", lambda _ppm, png: png)
    monkeypatch.setattr(run_e2e, "blank", lambda _png: False)
    monkeypatch.setattr(run_e2e, "locale_state", lambda *_a: "")
    monkeypatch.setattr(run_e2e, "middle_stages_atspi", lambda *_a: 0)
    monkeypatch.setattr(run_e2e, "wait_installed_system", lambda *_a, **_k: (True, "installed"))
    monkeypatch.setattr(run_e2e, "installer_made_account", lambda *_a: (_ for _ in ()).throw(DriverError("stage 5")))
    monkeypatch.setattr(run_e2e, "Qmp", lambda _p: types.SimpleNamespace(screendump=lambda _ppm: None))

    def ssh_run(_port, _key, command, **_k):
        if "SecureBoot-" in command:
            calls["reads"] += 1
            return 0, f"6 0 0 0 {installed if calls['restarts'] else live}"
        return 0, "app_id=org.tunaos.Installer\n"

    monkeypatch.setattr(run_e2e, "ssh_run", ssh_run)

    def restart():
        calls["restarts"] += 1

    reached_login = False
    try:
        run_e2e.run_stages(_stage_args(tmp_path, secure_boot), "usb", tmp_path, tmp_path, restart)
    except DriverError:
        reached_login = True
    path = tmp_path / "usb-stages.json"
    return calls, reached_login, json.loads(path.read_text()) if path.exists() else None


def test_a_live_session_without_secure_boot_fails_stage_1_before_the_install(monkeypatch, tmp_path):
    calls, login, record = _run_the_stages(monkeypatch, tmp_path, True, live=0, installed=1)
    assert not login and calls["restarts"] == 0 and record["code"] != 0
    assert [(s["id"], s["status"]) for s in record["stages"]] == [("live-boot", "fail")]
    assert record["secure_boot"] == {"live": {"enabled": False, "value": 0}}


def test_an_installed_system_without_secure_boot_fails_first_boot(monkeypatch, tmp_path):
    calls, login, record = _run_the_stages(monkeypatch, tmp_path, True, live=1, installed=0)
    assert not login and calls["restarts"] == 1 and record["code"] != 0
    assert (record["stages"][-1]["id"], record["stages"][-1]["status"]) == ("first-boot-setup", "fail")
    assert record["secure_boot"]["live"]["enabled"] and not record["secure_boot"]["installed"]["enabled"]


def test_secure_boot_on_in_both_systems_goes_on_to_the_login(monkeypatch, tmp_path):
    calls, login, _ = _run_the_stages(monkeypatch, tmp_path, True, live=1, installed=1)
    assert login and calls["reads"] == 2


def _guest_with_esp(monkeypatch, tmp_path, efi):
    """Run the real ESP script against a directory that `mount` puts in place."""
    esp, tools = tmp_path / "esp", tmp_path / "bin"
    tools.mkdir()
    for name, data in efi.items():
        (esp / name).parent.mkdir(parents=True, exist_ok=True)
        (esp / name).write_bytes(data)
    stubs = {
        "lsblk": "echo /dev/vda2 0fc63daf-8483-4772-8e79-3d69d8477de4; echo /dev/vda1 c12a7328-f81f-11d2-ba4b-00a0c93ec93b",
        "mount": f'[ "$1" = /dev/vda1 ] && cp -r {esp}/. "$2"',
        "umount": ":",
        "sync": ":",
        "efibootmgr": "echo BootCurrent: 0003; echo Timeout: 0; echo 'Boot0003* Debian shim'",
    }
    for name, body in stubs.items():
        (tools / name).write_text(f"#!/bin/sh\n{body}\n")
        (tools / name).chmod(0o755)

    def ssh_run(_port, _key, command, **_k):
        done = subprocess.run(
            ["bash", "-c", command], capture_output=True, text=True, check=False,
            env={"PATH": f"{tools}:/usr/bin:/bin", "TMPDIR": str(tmp_path)},
        )
        return done.returncode, done.stdout

    monkeypatch.setattr(run_e2e, "ssh_run", ssh_run)
    return types.SimpleNamespace(ssh_port=2222, ssh_key="id")


def test_the_esp_record_tells_shim_from_systemd_boot(monkeypatch, tmp_path):
    """SecureBoot=1 does not say what started: the record names it (tunaOS#6597)."""
    args = _guest_with_esp(monkeypatch, tmp_path, {
        "EFI/BOOT/BOOTX64.EFI": b"MZ\0.vendor_cert\0",
        "EFI/BOOT/grubx64.efi": b"MZ\0#### LoaderInfo: systemd-boot 257 ####\0",
        "EFI/BOOT/mmx64.efi": b"MZ\0",
    })
    chain = run_e2e.esp_chain(args)
    assert {name: f["kind"] for name, f in chain["files"].items()} == {
        "EFI/BOOT/BOOTX64.EFI": "shim", "EFI/BOOT/grubx64.efi": "systemd-boot", "EFI/BOOT/mmx64.efi": "other",
    }
    assert chain["nvram"] == ["BootCurrent: 0003", "Boot0003* Debian shim"]


def test_an_esp_that_was_not_read_is_an_error_not_an_empty_chain(monkeypatch, tmp_path):
    (tmp_path / "esp/EFI").mkdir(parents=True)
    assert "error" in run_e2e.esp_chain(_guest_with_esp(monkeypatch, tmp_path, {}))


def test_a_default_lane_never_asks_for_secure_boot(monkeypatch, tmp_path):
    calls, login, _ = _run_the_stages(monkeypatch, tmp_path, False, live=0, installed=0)
    assert login and calls["reads"] == 0


def test_the_variable_store_survives_the_restart_into_the_installed_system(monkeypatch, tmp_path):
    import io

    (tmp_path / "key.pub").write_text("ssh-ed25519 AAAA test\n")
    (tmp_path / "vars.fd").write_text("enrolled")
    (tmp_path / "target-usb.qcow2").write_text("")
    started = []

    def build(*args, **kwargs):
        store = Path(kwargs["ovmf_vars"])
        started.append((args[4], kwargs["secure_boot"], store, store.read_text()))
        return ["qemu"]

    def stages(_args, _boot, _shots, _evidence, restart):
        started[0][2].write_text("enrolled + boot entry")
        restart()
        return 0

    vm = lambda *_a, **_k: types.SimpleNamespace(
        poll=lambda: 0, terminate=lambda: None, wait=lambda **_k: 0, stderr=io.BytesIO()
    )
    monkeypatch.setattr(run_e2e, "build_qemu_cmd", build)
    monkeypatch.setattr(run_e2e, "run_stages", stages)
    monkeypatch.setattr(run_e2e, "wait_ssh", lambda *_a, **_k: None)
    monkeypatch.setattr(run_e2e.subprocess, "Popen", vm)
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    args = types.SimpleNamespace(
        work=str(tmp_path), medium="m.iso", ssh_port=2222, ssh_key=str(tmp_path / "key"), ovmf_code="/code.fd",
        ovmf_vars=str(tmp_path / "vars.fd"), target_size="1G", tpm=False, offline=False, virgl=False, kvm=False,
        secure_boot=True,
    )
    assert run_e2e.run_boot(args, "usb", tmp_path, tmp_path) == 0
    assert [(s[0], s[1], s[3]) for s in started] == [
        ("usb", True, "enrolled"), ("disk", True, "enrolled + boot entry"),
    ]
    # The template itself is never written.
    assert (tmp_path / "vars.fd").read_text() == "enrolled"


@pytest.mark.parametrize("asked", [False, True])
def test_results_json_records_the_secure_boot_mode(monkeypatch, tmp_path, asked):
    monkeypatch.setattr(run_e2e, "run_boot", lambda *_a: 0)
    args = types.SimpleNamespace(
        cell="bonito:kde", work=str(tmp_path), dry_run=False, boot="usb", offline=True, secure_boot=asked
    )
    assert run_e2e.run_cell(args) == 0
    assert json.loads((tmp_path / "evidence/results.json").read_text())["secure_boot"] is asked


def _installer_workflow():
    import yaml

    doc = yaml.safe_load((ROOT / ".github/workflows/image-installer.yml").read_text())
    return doc, doc.get("on", doc.get(True))


def _step(doc, job, name):
    return next(s for s in doc["jobs"][job]["steps"] if s.get("name") == name)


def test_the_workflow_secure_boot_input_is_off_by_default_and_never_publishes():
    doc, triggers = _installer_workflow()
    for trigger in ("workflow_dispatch", "workflow_call"):
        entry = triggers[trigger]["inputs"]["secure_boot"]
        assert entry["type"] == "boolean" and entry["default"] is False
    publishing = [s for s in doc["jobs"]["e2e"]["steps"] if "env.PUBLISH" in str(s.get("if", ""))]
    assert publishing
    for step in publishing:
        # Every term is joined with &&: an || could let a Secure Boot run through.
        assert "||" not in step["if"], step["name"]
        assert "!inputs.secure_boot" in [term.strip(" ${}") for term in step["if"].split("&&")], step["name"]
    build = _step(doc, "e2e", "Build the medium")
    assert build["env"]["MEDIUM_SECURE_BOOT"] == "${{ inputs.secure_boot && matrix.secure_boot || '' }}"


@pytest.mark.parametrize("secure_boot,visudo_exit", [("true", 0), ("true", 1), ("false", 0)])
def test_the_install_step_keeps_the_secure_boot_mode_through_sudo_only_when_asked(secure_boot, visudo_exit):
    """Runs the step's own SECURE_BOOT block with a sudo that prints its command and input."""
    doc, _ = _installer_workflow()
    run = next(s["run"] for s in doc["jobs"]["e2e"]["steps"] if "sbsigntool" in str(s.get("run", "")))
    block = re.search(r'^if \[\[ "\$SECURE_BOOT" == "true" \]\]; then\n.*?^fi$', run, re.MULTILINE | re.DOTALL)
    assert block, "the install step has no SECURE_BOOT block"
    assert "MEDIUM_SECURE_BOOT" not in run.replace(block.group(0), "")
    # The stub writes to stderr: the block sends the output of tee to /dev/null.
    stub = (
        'sudo() { echo "sudo $*" >&2; [[ "$1" != tee ]] || cat >&2; '
        f'[[ "$1" != visudo ]] || return {visudo_exit}; }}'
    )
    done = subprocess.run(
        ["bash", "-c", f"{stub}\nset -euo pipefail\n{block.group(0)}"],
        env={"PATH": "/usr/bin:/bin", "SECURE_BOOT": secure_boot}, capture_output=True, text=True, check=False,
    )
    wanted = secure_boot == "true"
    assert done.returncode == visudo_exit, done.stdout + done.stderr
    assert ('Defaults env_keep += "MEDIUM_SECURE_BOOT"' in done.stderr) == wanted
    # Without -f, visudo also checks files of the runner image (run 51235381040).
    drop_in = "/etc/sudoers.d/medium-secure-boot"
    calls = [line.split()[2:] for line in done.stderr.splitlines() if line.startswith("sudo visudo")]
    assert calls in ([["-cf", drop_in]], [["-c", "-f", drop_in]]) if wanted else calls == []
    errors = [line for line in done.stdout.splitlines() if line.startswith("::error::")]
    assert any(drop_in in line for line in errors) == (visudo_exit != 0)


@pytest.mark.parametrize(
    "mode,sudo_keeps,ok",
    [("distro-chain", True, True), ("distro-chain", False, False), ("", False, True)],
)
def test_the_build_step_stops_when_sudo_drops_the_secure_boot_mode(tmp_path, mode, sudo_keeps, ok):
    """build-medium.sh skips the chain check when the mode is empty, so a dropped mode must fail."""
    doc, _ = _installer_workflow()
    drop = "" if sudo_keeps else "unset MEDIUM_SECURE_BOOT; "
    # A sudo that keeps or drops the mode, and reports the build instead of running it.
    stub = (
        f'sudo() ( {drop}[[ "$1" != --preserve-env=* ]] || shift\n'
        '  if [[ "$1" == installer-medium/build-medium.sh ]]; then echo BUILD; else "$@"; fi )\n'
        "ssh-keygen() { :; }"
    )
    done = subprocess.run(
        ["bash", "-c", f'{stub}\n{_step(doc, "e2e", "Build the medium")["run"]}'],
        env={"PATH": "/usr/bin:/bin", "WORK": str(tmp_path), "CELL": "bonito:kde", "MEDIUM_SECURE_BOOT": mode},
        capture_output=True, text=True, check=False,
    )
    assert (done.returncode == 0) == ok, done.stdout + done.stderr
    assert ("BUILD" in done.stdout) == ok


@pytest.mark.parametrize(
    "secure_boot,gpu,want,refused",
    [("false", "true", "--virgl", "--secure-boot"), ("true", "true", "--secure-boot", "--virgl")],
)
def test_the_e2e_step_swaps_virgl_for_secure_boot(tmp_path, secure_boot, gpu, want, refused):
    """Runs the step's own shell lines that choose the display and firmware flags."""
    doc, _ = _installer_workflow()
    run = _step(doc, "e2e", "End-to-end with screenshots")["run"]
    node = tmp_path / "renderD128"
    node.write_text("")
    choice = run[run.index("virgl=()") : run.index("# Hardware acceleration")].replace("/dev/dri/renderD128", str(node))
    script = f'sudo() {{ "$@"; }}\nset -euo pipefail\n{choice}\necho "${{virgl[@]}}" "${{sb[@]}}"'
    done = subprocess.run(
        ["bash", "-c", script], env={"PATH": "/usr/bin:/bin", "SECURE_BOOT": secure_boot, "CELL_GPU": gpu},
        capture_output=True, text=True, check=True,
    )
    assert want in done.stdout.split() and refused not in done.stdout.split()
    assert '"${sb[@]}"' in run[run.index("run_e2e.py") :]


@pytest.mark.parametrize(
    "secure_boot,cell,ok",
    [
        ("true", "bonito:kde", True),
        ("true", "flounder:kde", True),
        ("true", "marlin:gnome", False),
        ("false", "marlin:gnome", True),
        ("true", "grid", False),
    ],
)
def test_the_resolve_step_refuses_cells_that_ci_cannot_sign(tmp_path, secure_boot, cell, ok):
    doc, _ = _installer_workflow()
    out = tmp_path / "output"
    out.write_text("")
    done = subprocess.run(
        ["bash", "-c", _step(doc, "resolve", "Matrix from the resolved installer_medium cells")["run"]],
        cwd=ROOT, capture_output=True, text=True, check=False,
        env={
            "PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin", "GITHUB_OUTPUT": str(out),
            "SECURE_BOOT": secure_boot, "CELL_FILTER": cell,
        },
    )
    assert (done.returncode == 0) == ok, done.stdout + done.stderr
    assert out.read_text().startswith("matrix=") == ok
    if not ok:
        assert "::error::" in done.stdout


def test_image_installer_workflow_wires_disk_cache():
    import yaml

    path = Path(__file__).resolve().parent.parent / ".github/workflows/image-installer.yml"
    text = path.read_text()
    doc = yaml.safe_load(text)
    triggers = doc.get("on", doc.get(True))
    dispatch = triggers["workflow_dispatch"]["inputs"]["disk_cache"]
    assert dispatch["type"] == "choice"
    assert dispatch["options"] == ["default", "none", "writeback", "unsafe"]
    assert dispatch["default"] == "default"
    call = triggers["workflow_call"]["inputs"]["disk_cache"]
    assert call["type"] == "string" and call["default"] == "default"
    env = doc["jobs"]["e2e"]["env"]
    assert env["DISK_CACHE"] == "${{ inputs.disk_cache || 'default' }}"
    assert "(inputs.disk_cache || 'default') == 'default'" in env["PUBLISH"]
    assert '--disk-cache "$DISK_CACHE"' in text
    assert '"${dc[@]}"' in text


def _workflow():
    import yaml

    doc = yaml.safe_load((ROOT / ".github/workflows/image-installer.yml").read_text())
    return doc.get("on", doc.get(True)), doc["jobs"]["e2e"]


def test_image_installer_workflow_wires_btrfs_seed_and_never_publishes_it():
    triggers, job = _workflow()
    for event in ("workflow_dispatch", "workflow_call"):
        entry = triggers[event]["inputs"]["btrfs_seed"]
        assert entry["type"] == "boolean" and entry["default"] is False
    # An && chain with no || at the top level: the term is a veto.
    terms = [t.strip() for t in job["env"]["PUBLISH"].strip("${} ").split("&&")]
    assert "!inputs.btrfs_seed" in terms
    steps = {s.get("name"): s for s in job["steps"]}
    build = steps["Build the medium"]
    assert "inputs.btrfs_seed" in build["env"]["MEDIUM_BTRFS_SEED"]
    kept = re.search(r"--preserve-env=(\S+)", build["run"]).group(1).split(",")
    assert {"MEDIUM_LIVE_KARGS", "MEDIUM_BTRFS_SEED"} <= set(kept)
    e2e = steps["End-to-end with screenshots"]
    assert "inputs.btrfs_seed" in e2e["env"]["BTRFS_SEED"]
    assert "seed=(--btrfs-seed)" in e2e["run"] and '"${seed[@]}"' in e2e["run"]


SEEDED = {
    "seed-dev": "/dev/vda3",
    "seed-zram": "0",
    "findmnt": "/var /dev/zram0[/var] btrfs rw",
    "btrfs-show": "devid 1 path /dev/vda3",
    "units": "Id=medium-migrate.socket\nActiveState=active",
    "check": "",
    "check-exit": "0",
}


def _probe_output(**changes):
    facts = {**SEEDED, **{k.replace("_", "-"): v for k, v in changes.items()}}
    return "motd noise\n" + "".join(f"@@ {name}\n{text}\n" for name, text in facts.items())


def _seed_args(**extra):
    return types.SimpleNamespace(ssh_port=2222, ssh_key="/k", **extra)


def test_the_seed_probe_passes_on_a_sprout_that_can_migrate(monkeypatch):
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (0, _probe_output()))
    record = run_e2e.seed_sprout_record(_seed_args())
    assert record["id"] == "seed-sprout" and record["status"] == "pass"
    assert record["seed-dev"] == "/dev/vda3" and record["check-exit"] == "0"
    assert "medium-migrate.socket" in record["units"]


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"seed_dev": ""}, "/run/medium-seed-dev"),
        ({"seed_zram": ""}, "/run/medium-seed-zram"),
        ({"check": "ERROR: not live media", "check_exit": "2"}, "ERROR: not live media"),
        ({"check_exit": ""}, "--check"),
    ],
)
def test_the_seed_probe_fails_with_the_reason(monkeypatch, changes, message):
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (0, _probe_output(**changes)))
    record = run_e2e.seed_sprout_record(_seed_args())
    assert record["status"] == "fail" and message in record["error"]


def test_the_seed_probe_asks_root_when_the_live_user_does_not_answer(monkeypatch):
    def ssh_run(*_a, user="liveuser", **_k):
        if user == "liveuser":
            raise subprocess.TimeoutExpired("ssh", 60)
        return 0, _probe_output()

    monkeypatch.setattr(run_e2e, "ssh_run", ssh_run)
    assert run_e2e.seed_sprout_record(_seed_args())["status"] == "pass"
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (255, ""))
    record = run_e2e.seed_sprout_record(_seed_args())
    assert record["status"] == "fail" and "SSH" in record["error"]


def test_the_seed_probe_script_reads_a_guest(tmp_path):
    """The real shell, with no sprout on this host: every section is there and
    a missing file reads as empty, not as cat's error text."""
    fakes = tmp_path / "bin"
    fakes.mkdir()
    # No sudo password prompt and no guest tools here.
    for name in ("sudo", "findmnt", "btrfs", "systemctl", "journalctl"):
        (fakes / name).write_text('#!/bin/sh\ncase "$*" in *migrate-btrfs*) echo "ERROR: no" >&2; exit 2 ;; esac\n')
        (fakes / name).chmod(0o755)
    (fakes / "id").write_text("#!/bin/sh\necho 1000\n")
    (fakes / "id").chmod(0o755)
    out = subprocess.run(
        ["sh", "-c", run_e2e.SEED_PROBE], env={"PATH": f"{fakes}:/usr/bin:/bin"},
        capture_output=True, text=True, check=True,
    ).stdout
    facts = run_e2e.seed_facts(out)
    assert set(SEEDED) <= set(facts)
    assert facts["seed-dev"] == "" and facts["seed-zram"] == ""
    assert facts["check"] == "ERROR: no" and facts["check-exit"] == "2"
    # The probe only looks: it never starts a migration.
    assert ".Run" not in run_e2e.SEED_PROBE


def _run_live_stages(monkeypatch, tmp_path, *, seed, stamp_rc=0, probe=None, migrate=False, tpm=True,
                     flatpak=lambda: (0, "")):
    """_run_stages up to the installer pages, which are a stub that fails."""
    order = []

    class NoQmp:
        def __init__(self, *_a):
            pass

        def screendump(self, _p):
            raise DriverError("no QMP in the test")

    def ssh_run(_port, _key, command, **_k):
        if command == run_e2e.SEED_PROBE:
            order.append("probe")
            return 0, probe or _probe_output()
        if command == run_e2e.FLATPAK_STATE:
            return flatpak()
        return (stamp_rc, "app_id=org.gnome.Setup\n") if command == run_e2e.STAMP_LOOKUP else (0, "")

    def pages(_args, _shot, _qmp, stage_results, *_a):
        order.append("pages")
        stage_results.append({"id": "installer-pages", "status": "fail"})
        return 1

    monkeypatch.setattr(run_e2e, "Qmp", NoQmp)
    monkeypatch.setattr(run_e2e, "ssh_run", ssh_run)
    monkeypatch.setattr(run_e2e, "to_png", lambda *_a: tmp_path / "live.png")
    monkeypatch.setattr(run_e2e, "blank", lambda _p: False)
    monkeypatch.setattr(run_e2e, "locale_state", lambda *_a: "")
    monkeypatch.setattr(run_e2e, "middle_stages_atspi", pages)
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(NoQmp, "screendump", lambda _self, _p: None)
    args = _seed_args(work=str(tmp_path), virgl=False, tpm=tpm, no_atspi=False, stamp_timeout=-1,
                      **({"btrfs_seed": True} if seed else {}), **({"btrfs_migrate": True} if migrate else {}))
    code = run_e2e.run_stages(args, "usb", tmp_path, tmp_path, lambda: None)
    record = json.loads((tmp_path / "usb-stages.json").read_text())
    return code, order, {s["id"]: s["status"] for s in record["stages"]}


def test_the_seed_probe_runs_between_the_live_boot_and_the_pages(monkeypatch, tmp_path):
    bad = _probe_output(seed_dev="")
    code, order, seen = _run_live_stages(monkeypatch, tmp_path, seed=True, probe=bad)
    # A failed probe does not stop the later stages.
    assert order == ["probe", "pages"] and code != 0
    assert list(seen.items())[:2] == [("live-boot", "pass"), ("seed-sprout", "fail")]


def test_the_seed_probe_is_off_by_default(monkeypatch, tmp_path):
    _, order, seen = _run_live_stages(monkeypatch, tmp_path, seed=False)
    assert order == ["pages"] and "seed-sprout" not in seen


def test_a_failed_live_boot_still_gets_the_seed_facts(monkeypatch, tmp_path):
    code, order, seen = _run_live_stages(monkeypatch, tmp_path, seed=True, stamp_rc=1)
    assert code == 1 and order == ["probe"]
    assert seen == {"live-boot": "fail", "seed-sprout": "pass"}


def _live_boot_record(tmp_path):
    return json.loads((tmp_path / "usb-stages.json").read_text())["stages"][0]


def test_the_live_boot_record_carries_the_flatpak_probe(monkeypatch, tmp_path):
    _run_live_stages(monkeypatch, tmp_path, seed=False, flatpak=lambda: (0, "/usr/bin/rpak\n"))
    record = _live_boot_record(tmp_path)
    assert (record["id"], record["status"], record["flatpak"]) == ("live-boot", "pass", "/usr/bin/rpak\n")


@pytest.mark.parametrize("failure", [
    subprocess.TimeoutExpired("ssh", 60), OSError("no ssh"), (255, ""),
])
def test_a_failed_flatpak_probe_leaves_the_stage_passing(monkeypatch, tmp_path, failure):
    def flatpak():
        if isinstance(failure, Exception):
            raise failure
        return failure

    _, order, seen = _run_live_stages(monkeypatch, tmp_path, seed=False, flatpak=flatpak)
    assert order == ["pages"] and seen["live-boot"] == "pass"
    assert _live_boot_record(tmp_path)["flatpak"].startswith("no answer")


def test_a_failed_seed_record_fails_a_lane_whose_stages_pass(tmp_path):
    # finish() takes a stage 4 without this field as a key that nobody tried.
    stages_seen = [
        {"id": i, "status": "pass", "recovery-key-opens-the-disk": True} for i in stages.stage_ids()
    ]
    assert run_e2e.finish(tmp_path, "usb", stages_seen, 0) == 0
    assert run_e2e.finish(tmp_path, "usb", [*stages_seen, {"id": "seed-sprout", "status": "fail"}], 0) != 0


@pytest.mark.parametrize("answers", [True, False])
def test_a_boot_that_fails_the_ssh_wait_keeps_the_seed_facts_when_root_answers(tmp_path, monkeypatch, answers):
    import io

    (tmp_path / "key.pub").write_text("ssh-ed25519 AAAA test\n")
    (tmp_path / "vars.fd").write_text("")
    (tmp_path / "target-usb.qcow2").write_text("")
    args = _seed_args(
        work=str(tmp_path), medium="m.iso", ovmf_code="/code.fd", ovmf_vars=str(tmp_path / "vars.fd"),
        target_size="1G", tpm=False, offline=False, virgl=False, kvm=False, btrfs_seed=True,
    )
    args.ssh_key = str(tmp_path / "key")
    vm = types.SimpleNamespace(poll=lambda: None, terminate=lambda: None, wait=lambda **_k: 0, stderr=io.BytesIO())
    monkeypatch.setattr(run_e2e, "build_qemu_cmd", lambda *_a, **_k: ["qemu"])
    monkeypatch.setattr(run_e2e.subprocess, "Popen", lambda _c, **_k: vm)
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)

    def fail(*_a, **_k):
        raise DriverError("guest sshd never answered")

    monkeypatch.setattr(run_e2e, "wait_ssh", fail)
    monkeypatch.setattr(run_e2e, "Qmp", fail)
    monkeypatch.setattr(
        run_e2e, "ssh_run",
        lambda *_a, user="liveuser", **_k: (0, _probe_output()) if answers and user == "root" else (255, ""),
    )
    assert run_e2e.run_boot(args, "usb", tmp_path, tmp_path) == 1
    seen = [s["id"] for s in json.loads((tmp_path / "usb-stages.json").read_text())["stages"]]
    assert seen == (["live-boot", "seed-sprout"] if answers else ["live-boot"])


# --- the migration probe, --btrfs-migrate (tunaOS#4908) ---------------------

MIGRATE_SCRIPT_FILE = E2E / "migrate_probe.sh"


def _stats(*names):
    """What `btrfs device stats` prints for the devices NAMES."""
    counters = ("write_io_errs", "read_io_errs", "flush_io_errs", "corruption_errs", "generation_errs")
    return "\n".join(f"[{name}].{counter:<16} 0" for name in names for counter in counters)


MIGRATED = {
    "target": "/dev/vda",
    "live-mounts": "/var /dev/zram0[/ostree/deploy/default/var] btrfs rw",
    "devices-before": _stats("/dev/zram0"),
    "sha-before": "aa11",
    "boot-id-before": "b-1",
    "mapper": "/dev/mapper/medium-migrate0\n/dev/dm-0",
    "replies": '{"step":"add_target","progress":0}\n\x1e{"step":"copy","progress":13}\n{"step":"copy","progress":40}\n'
    '{"step":"copy","progress":71}\n{"step":"done","progress":100}',
    "run-exit": "0",
    "devices-after": _stats("/dev/mapper/medium-migrate0"),
    "sha-after": "aa11",
    "boot-id-after": "b-1",
    "write-exit": "0",
    "marker": "/var/tmp/medium-migrate-marker.abc",
    "luks-uuid": "33333333-3333-4333-8333-333333333333",
    "finish": "+ dd if=/dev/sda1 of=/dev/vda1",
    "finish-exit": "0",
}


def _sections(facts):
    return "".join(f"@@ {name}\n{text}\n" for name, text in facts.items())


def _guest(monkeypatch, answer):
    """ssh_run for the migration record; returns the commands the guest got."""
    sent = []

    def ssh_run(_port, _key, command, user="liveuser", timeout=120, stdin=None):
        sent.append(command)
        if command == run_e2e.MIGRATE_DIAGNOSTICS:
            return 0, "@@ journal\nERROR: error removing device\n@@ kernel\nBTRFS error (device dm-0)\n"
        assert user == "liveuser" and command.startswith("sudo -n ")
        # The passphrase goes over stdin, never on a command line.
        assert stdin == run_e2e.E2E_PASSWORD + "\n" and stdin.strip() not in command
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(run_e2e, "ssh_run", ssh_run)
    return sent


SPROUT = {"id": "seed-sprout", "status": "pass", "seed-dev": "/dev/sda3", "seed-zram": "0"}


def test_the_migrate_record_passes_and_keeps_the_evidence(monkeypatch):
    sent = _guest(monkeypatch, (0, _sections(MIGRATED)))
    record = run_e2e.seed_migrate_record(_seed_args(), SPROUT)
    assert (record["id"], record["status"]) == ("seed-migrate", "pass"), record
    assert record["replies"][0] == {"step": "add_target", "progress": 0} and len(record["replies"]) == 5
    assert "zram0" in record["devices-before"] and "medium-migrate0" in record["devices-after"]
    assert record["elapsed-seconds"] >= 0 and "error" not in record
    assert len(sent) == 1  # The diagnostics are for a failure only.


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"sha-after": "bb22"}, "marker"),
        ({"sha-before": "", "sha-after": ""}, "marker"),
        ({"boot-id-after": "b-2"}, "boot_id"),
        ({"devices-after": _stats("/dev/mapper/medium-migrate0", "/dev/sda3")}, "seed"),
        ({"devices-after": _stats("/dev/mapper/medium-migrate0", "/dev/zram0")}, "zram"),
        ({"devices-after": MIGRATED["devices-before"]}, "zram"),
        ({"devices-after": ""}, "exactly one device"),
        ({"run-exit": "1", "replies": 'ERROR: io.tunaos.Install.Migrate.Failed {"step": "copy"}'}, "Migrate.Failed"),
        ({"run-exit": "124"}, "did not end in"),
        ({"replies": '{"step":"copy","progress":99}'}, "last reply"),
        # What a bar that stands still sends (run 52712199307, tunaOS#6499).
        ({"replies": '{"step":"copy","progress":0}\n{"step":"done","progress":100}'}, "copy step stands still"),
        ({"write-exit": "1"}, "new file"),
        ({"finish-exit": "3", "finish": "ERROR: no ESP"}, "ERROR: no ESP"),
        ({"finish-exit": "", "finish": ""}, "no status"),
        ({"problem": "/dev/disk/by-id/virtio-TARGET is absent"}, "is absent"),
    ],
)
def test_each_failed_migrate_check_is_named(monkeypatch, changes, message):
    _guest(monkeypatch, (0, _sections({**MIGRATED, **changes})))
    record = run_e2e.seed_migrate_record(_seed_args(), SPROUT)
    assert record["status"] == "fail" and message in record["error"]
    assert "error removing device" in record["journal"] and "BTRFS" in record["kernel"]


def _install_os(*overall):
    return "".join(f'{{"event": "progress", "stepId": "install_os", "overallPct": {v}}}\n' for v in overall)


# The edges that fishermand reports itself: the step is 20 to 75 % of the bar.
EDGES = (20, 21, 22, 69, 75)
COMPLETE = '{"event": "complete", "overallPct": 100}'
INSTALLED = {
    **{k: v for k, v in MIGRATED.items() if k not in ("replies", "finish", "finish-exit")},
    "install-events": _install_os(20, 21, 22, 29, 42, 55, 69, 75) + COMPLETE,
    "handoff": '{"mode": "migrate", "started": true, "sessionKeepsRunning": true}',
}
STAYS = '{"event": "warning", "message": "the account of the live session stay on the installed system"}\n'


@pytest.mark.parametrize(
    "changes, message",
    [
        ({}, None),
        ({"install-events": '{"event": "failed", "message": "no space"}', "run-exit": "1"}, "no space"),
        ({"install-events": STAYS + INSTALLED["install-events"]}, "fishermand warns"),
        ({"install-events": _install_os(*EDGES) + COMPLETE}, "install_os stands still"),
        ({"handoff": '{"mode": "reboot", "sessionKeepsRunning": false}'}, "handoff"),
        ({"handoff": ""}, "handoff"),
        ({"devices-after": _stats("/dev/zram0")}, "zram"),
    ],
)
def test_an_install_by_fishermand_is_judged_by_its_events(monkeypatch, changes, message):
    sent = _guest(monkeypatch, (0, _sections({**INSTALLED, **changes})))
    record = run_e2e.seed_migrate_record(_seed_args(fishermand_install=True), SPROUT)
    assert record["installer"] == "fishermand" and " fishermand " in sent[0][-40:]
    assert record["status"] == ("fail" if message else "pass"), record.get("error")
    assert message is None or message in record["error"]


ACCOUNT = {
    "account": "tester:x:1001:1001:Tester:/home/tester:/bin/bash\ntester wheel",
    "account-password": "0",
    "account-file": "tester\nsaved in the live session",
    "account-settings": "tunae2e\nLANG=en_GB.UTF-8\n../usr/share/zoneinfo/Europe/Berlin",
}


@pytest.mark.parametrize(
    "changes, message",
    [
        ({}, None),
        ({"account": ""}, "no account"),
        ({"account": "tester:x:1001:1001::/home/tester:/bin/bash\ntester"}, "no administrator"),
        ({"account-password": "7"}, "password"),
        ({"account-file": "root\nsaved in the live session"}, "file saved"),
        ({"account-settings": "bonito\nLANG=en_GB.UTF-8\nEurope/Berlin"}, "tunae2e"),
    ],
)
def test_the_choices_of_the_install_are_on_the_disk(changes, message):
    facts = {**REBOOTED, **ACCOUNT, **changes}
    problems = run_e2e.seed_reboot_problems(facts, {**MIGRATED, "installer": "fishermand"})
    assert (problems == []) if message is None else message in problems[0]
    # The other lane makes no account.
    assert run_e2e.seed_reboot_problems(facts, MIGRATED) == []


def test_the_mapper_may_show_as_its_dm_node(monkeypatch):
    after = MIGRATED["devices-after"].replace("/dev/mapper/medium-migrate0", "/dev/dm-0")
    _guest(monkeypatch, (0, _sections({**MIGRATED, "devices-after": after})))
    assert run_e2e.seed_migrate_record(_seed_args(), SPROUT)["status"] == "pass"


@pytest.mark.parametrize("partial", [None, _sections({"replies": '{"step":"copy","progress":7}'}).encode()])
def test_a_probe_that_never_ends_is_a_failed_record(monkeypatch, partial):
    _guest(monkeypatch, subprocess.TimeoutExpired("ssh", 9, output=partial))
    record = run_e2e.seed_migrate_record(_seed_args(), SPROUT)
    assert record["status"] == "fail" and "did not end in" in record["error"]
    assert record["replies"] == ([{"step": "copy", "progress": 7}] if partial else [])


def test_a_guest_that_refuses_sudo_is_a_failed_record(monkeypatch):
    _guest(monkeypatch, (1, "sudo: a password is required\n"))
    record = run_e2e.seed_migrate_record(_seed_args(), SPROUT)
    assert record["status"] == "fail" and "a password is required" in record["error"]


@pytest.mark.parametrize("works", [True, False])
def test_a_migrate_lane_runs_no_installer_page(monkeypatch, tmp_path, works):
    verdict = {"id": "seed-migrate", "status": "pass" if works else "fail"}
    reboot = {"id": "seed-reboot", "status": "pass"}
    monkeypatch.setattr(run_e2e, "seed_migrate_record", lambda _a, _s: dict(verdict))
    monkeypatch.setattr(run_e2e, "seed_reboot_record", lambda *_a: dict(reboot))
    monkeypatch.setattr(
        run_e2e, "seed_switch_rollback_record", lambda *_a: {"id": "seed-switch-rollback", "status": "pass"}
    )
    monkeypatch.setattr(
        run_e2e, "seed_upgrade_rollback_record", lambda *_a: {"id": "seed-upgrade-rollback", "status": "pass"}
    )
    code, order, seen = _run_live_stages(monkeypatch, tmp_path, seed=True, migrate=True)
    assert order == ["probe"] and (code == 0) is works
    records = {"live-boot": "pass", "seed-sprout": "pass", "seed-migrate": verdict["status"]}
    # A migration that failed leaves nothing to start.
    assert seen == ({**records, "seed-reboot": "pass", "seed-switch-rollback": "pass", "seed-upgrade-rollback": "pass"} if works else records)


def test_a_failed_reboot_fails_the_migrate_lane(monkeypatch, tmp_path):
    monkeypatch.setattr(run_e2e, "seed_migrate_record", lambda *_a: {"id": "seed-migrate", "status": "pass"})
    monkeypatch.setattr(run_e2e, "seed_reboot_record", lambda *_a: {"id": "seed-reboot", "status": "fail"})
    code, _, seen = _run_live_stages(monkeypatch, tmp_path, seed=True, migrate=True)
    # A disk that does not start gets no switch.
    assert code != 0 and seen["seed-reboot"] == "fail" and "seed-switch-rollback" not in seen


@pytest.mark.parametrize("status", ["pass", "fail", "todo"])
def test_the_switch_record_decides_the_migrate_lane(monkeypatch, tmp_path, status):
    for name, verdict in (
        ("migrate", "pass"), ("reboot", "pass"), ("switch_rollback", status), ("upgrade_rollback", "pass"),
    ):
        record = {"id": f"seed-{name.replace('_', '-')}", "status": verdict}
        monkeypatch.setattr(run_e2e, f"seed_{name}_record", lambda *_a, r=record: dict(r))
    code, _, seen = _run_live_stages(monkeypatch, tmp_path, seed=True, migrate=True)
    assert seen["seed-switch-rollback"] == status
    # As in stage 7: a check that did not run is no success (finish() gives 3).
    assert code == {"pass": 0, "fail": 1, "todo": 3}[status]


# What the migrated system answers after the restart.
LUKS_NAME = "/dev/mapper/luks-33333333-3333-4333-8333-333333333333"
REBOOTED = {
    "cmdline": "root=UUID=2 rw rd.luks.uuid=33333333-3333-4333-8333-333333333333",
    "boot-id": "b-2",
    "root-fstype": "btrfs",
    "devices": _stats(LUKS_NAME),
    "devices-exit": "0",
    "chain": f"{LUKS_NAME} crypt btrfs 2\n/dev/vda3 part crypto_LUKS 33333333-3333-4333-8333-333333333333\n/dev/vda disk",
    "sha": "aa11",
    "btrfs-show": f"Label: 'root'  uuid: 2\n\tTotal devices 1 FS bytes used 1\n\tdevid 3 size 9 used 9 path {LUKS_NAME}",
    "btrfs-exit": "0",
    "marker-exit": "0",
    "marker-error": "",
    "marker-found": "/sysroot/ostree/deploy/default/var/tmp/medium-migrate-marker.abc",
    "user": "uid=0(root) gid=0(root)",
    "live-left": "",
    "account": "",
    "account-password": "7",
    "account-file": "",
    "account-settings": "bonito",
    "live-undo": "success",
    "path": "/usr/bin",
    "selinux": "Enforcing",
    "mounts": f"/sysroot {LUKS_NAME} btrfs rw",
    "files": "-rw-------. 1 root root 1048576 /var/tmp/medium-migrate-marker.abc",
    "system-state": "running",
    "journal": "",
    "end": run_e2e.REBOOT_PROBE_END,
}


class Unlock:
    """MigrateUnlock for the records: ASKED says for each boot if the disk asked on a TPM lane."""

    def __init__(self, *asked, tpm=False, did=None):
        self.left, self.tpm, self.did = list(asked), tpm, [] if did is None else did

    def __call__(self):
        self.did.append("unlock")

    def boot_asked(self):
        return self.left.pop(0) if self.left else False


def _reboot(monkeypatch, tmp_path, *answers, boots=True, restart=None, tpm=False, asked=False):
    """seed_reboot_record with a guest that gives one of ANSWERS to each reboot probe.

    An answer is the output, (SSH status, output, stderr) or an exception. The
    last one repeats."""
    did, left = [], list(answers)

    def ssh_run(_port, _key, command, user="liveuser", timeout=120):
        if command == run_e2e.TPM_DIAGNOSTICS:
            return 0, "systemd-cryptsetup: no TPM2 device"
        assert "poweroff" in command
        did.append("poweroff")
        raise subprocess.TimeoutExpired("ssh", timeout)  # The guest goes away.

    def ssh_result(_port, _key, command, user="liveuser", timeout=120):
        assert user == "root" and MIGRATED["marker"] in command and timeout > 0
        answer = left.pop(0) if len(left) > 1 else left[0]
        if isinstance(answer, Exception):
            raise answer
        return subprocess.CompletedProcess("ssh", *((0, answer, "") if isinstance(answer, str) else answer))

    def wait(_args, _shot, unlock):
        unlock()
        return boots, "cmdline of the guest"

    monkeypatch.setattr(run_e2e, "ssh_run", ssh_run)
    monkeypatch.setattr(run_e2e, "ssh_result", ssh_result)
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(run_e2e, "wait_installed_system", wait)
    monkeypatch.setattr(run_e2e, "capture_emergency_shell", lambda *_a: did.append("emergency"))
    (tmp_path / "serial-usb-installed.log").write_text("dracut: Failed to mount /sysroot\n")
    record = run_e2e.seed_reboot_record(
        _seed_args(work=str(tmp_path)), "usb", {"id": "seed-migrate", **MIGRATED}, None, lambda _n: None,
        restart or (lambda: did.append("restart")), Unlock(asked, tpm=tpm, did=did),
    )
    assert record["id"] == "seed-reboot"
    return record, did


def test_the_reboot_record_passes_on_the_migrated_system(monkeypatch, tmp_path):
    record, did = _reboot(monkeypatch, tmp_path, _sections(REBOOTED))
    assert record["status"] == "pass", record
    assert did == ["poweroff", "restart", "unlock"] and record["boot-id"] == "b-2"
    assert record["attempts"] == 1 and "reboot-summary" not in record
    assert "tpm-unlock" not in record  # Nothing was enrolled on this lane.


def test_a_tpm_lane_records_the_unlock_with_no_prompt(monkeypatch, tmp_path):
    record, _ = _reboot(monkeypatch, tmp_path, _sections(REBOOTED), tpm=True)
    assert (record["status"], record["tpm-unlock"]) == ("pass", "pass"), record


def test_a_prompt_on_a_tpm_lane_fails_the_reboot_and_keeps_the_evidence(monkeypatch, tmp_path):
    record, _ = _reboot(monkeypatch, tmp_path, _sections(REBOOTED), tpm=True, asked=True)
    assert (record["status"], record["tpm-unlock"]) == ("fail", "fail")
    assert "TPM" in record["error"] and "passphrase" in record["error"]
    # The passphrase was typed, so the system started and the facts are there.
    assert record["sha"] == "aa11" and "no TPM2 device" in record["tpm-diagnostics"]


def test_a_tpm_lane_that_does_not_boot_claims_no_unlock(monkeypatch, tmp_path):
    record, _ = _reboot(monkeypatch, tmp_path, "", boots=False, tpm=True)
    assert (record["status"], record["tpm-unlock"]) == ("fail", "not seen")


# The answer of a guest whose connection ends after the root-fstype section.
CUT = (255, _sections({name: REBOOTED[name] for name in ("cmdline", "boot-id", "root-fstype")}), "Connection reset")


@pytest.mark.parametrize(
    "cut",
    [
        CUT,
        (0, CUT[1], ""),
        # subprocess gives bytes here, also with text=True.
        subprocess.TimeoutExpired("ssh", 60, output=CUT[1].encode(), stderr=b"slow"),
        (0, _sections(REBOOTED)[:-3], ""),  # Cut inside the end word.
        (255, _sections(REBOOTED), "Connection reset"),
    ],
)
def test_a_reboot_probe_that_was_cut_short_is_read_again(monkeypatch, tmp_path, cut):
    record, _ = _reboot(monkeypatch, tmp_path, cut, _sections(REBOOTED))
    assert record["status"] == "pass", record
    assert record["attempts"] == 2 and record["ssh-status"] == 0


def test_a_reboot_probe_that_is_always_cut_short_is_not_judged(monkeypatch, tmp_path):
    # A later attempt that gets less does not replace the one that got furthest.
    record, _ = _reboot(monkeypatch, tmp_path, CUT, (255, "", "Connection refused"))
    assert record["status"] == "fail" and record["attempts"] == 5
    for fact in ("cut short", "root-fstype", "255", "Connection reset"):
        assert fact in record["error"][:200]
    for claim in ("exactly one device", "sha256", "LUKS"):
        assert claim not in record["error"]
    assert record["ssh-stderr"] == "Connection reset" and "root-fstype" in record["reboot-summary"]


def test_the_reboot_probe_stops_at_its_total_limit(monkeypatch, tmp_path):
    clock = [1000.0]
    monkeypatch.setattr(run_e2e.time, "monotonic", lambda: clock[0])
    limits = []

    def hangs(_port, _key, _command, user, timeout):
        limits.append(timeout)
        clock[0] += timeout
        raise subprocess.TimeoutExpired("ssh", timeout)

    monkeypatch.setattr(run_e2e, "ssh_result", hangs)
    monkeypatch.setattr(run_e2e.time, "sleep", lambda seconds: clock.__setitem__(0, clock[0] + seconds))
    _, probe = run_e2e.read_reboot_facts(_seed_args(), "/m")
    assert not probe["complete"] and probe["ssh-status"] == "timeout"
    assert probe["attempts"] == len(limits) > 1
    assert clock[0] - 1000 <= run_e2e.REBOOT_PROBE_LIMIT


def test_a_complete_answer_with_wrong_facts_is_judged_at_once(monkeypatch, tmp_path):
    wrong = {
        "devices": "ERROR: not a btrfs filesystem: /sysroot", "devices-exit": "1", "chain": "", "sha": "c" * 64,
        "selinux": "Permissive",
    }
    record, _ = _reboot(monkeypatch, tmp_path, _sections({**REBOOTED, **wrong}), _sections(REBOOTED))
    assert record["status"] == "fail" and record["attempts"] == 1
    assert "exactly one device" in record["error"] and "cut short" not in record["error"]
    summary = record["reboot-summary"]
    for fact in ("SSH status 0", "exit 1", "not a btrfs", "aa11", "c" * 12, "Permissive", "/sysroot"):
        assert fact in summary
    assert "c" * 13 not in summary + record["error"]


def test_the_sha256_check_compares_the_whole_hash():
    facts = {**REBOOTED, "sha": "a" * 63 + "b"}
    problems = run_e2e.seed_reboot_problems(facts, {**MIGRATED, "sha-before": "a" * 64})
    assert len(problems) == 1 and "sha256" in problems[0]


def test_ssh_run_still_returns_the_status_and_the_output(monkeypatch):
    done = subprocess.CompletedProcess("ssh", 3, "out", "err")
    monkeypatch.setattr(run_e2e.subprocess, "run", lambda *_a, **_k: done)
    assert run_e2e.ssh_run(22, "key", "true") == (3, "out")
    assert run_e2e.ssh_result(22, "key", "true").stderr == "err"


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"cmdline": "root=UUID=2 ro tunaos.live"}, "live system"),
        ({"cmdline": ""}, "command line"),
        ({"root-fstype": "xfs"}, "btrfs"),
        ({"boot-id": "b-1"}, "boot_id"),
        ({"boot-id": ""}, "boot_id"),
        ({"sha": "bb22"}, "sha256"),
        ({"sha": ""}, "sha256"),
        ({"devices": _stats(LUKS_NAME, "/dev/zram0")}, "zram"),
        ({"devices": _stats("/dev/zram0")}, "zram"),
        ({"devices": _stats(LUKS_NAME, "/dev/sda3")}, "exactly one device"),
        ({"devices": ""}, "exactly one device"),
        # btrfs-progs names a device by its id when it has no path: it is missing.
        ({"devices": _stats(LUKS_NAME, "devid:1")}, "missing"),
        ({"devices": _stats("devid:1")}, "missing"),
        # The ioctl for a device that went away: the list above it can look good.
        (
            {"devices": _stats(LUKS_NAME) + "\nERROR: device stats ioctl failed on : No such device", "devices-exit": "1"},
            "No such device",
        ),
        ({"devices-exit": ""}, "exactly one device"),
        # A missing marker, also when a copy is in another directory.
        ({"sha": "", "marker-exit": "1", "marker-error": "No such file", "marker-found": "/sysroot/x"}, "sha256"),
        ({"chain": "/dev/vda3 part btrfs 2\n/dev/vda disk"}, "LUKS"),
        ({"chain": REBOOTED["chain"].replace("LUKS 3", "LUKS 4")}, "LUKS"),
        ({"live-left": "/etc/passwd"}, "live session is still on the disk"),
    ],
)
def test_each_failed_reboot_check_is_named(monkeypatch, tmp_path, changes, message):
    record, _ = _reboot(monkeypatch, tmp_path, _sections({**REBOOTED, **changes}))
    assert record["status"] == "fail" and message in record["error"]


# What the migrated disk of run 51502784899 answered: its root was on the right
# LUKS volume, and an unrelated mount on /usr stopped `btrfs filesystem show`.
SHOW_FAILED = "ERROR: not a btrfs filesystem: /usr\nERROR: not a valid btrfs filesystem: /sysroot"


def test_a_failed_btrfs_show_is_not_judged(monkeypatch, tmp_path):
    record, _ = _reboot(monkeypatch, tmp_path, _sections({**REBOOTED, "btrfs-show": SHOW_FAILED, "btrfs-exit": "1"}))
    assert record["status"] == "pass", record
    assert record["btrfs-show"] == SHOW_FAILED and record["btrfs-exit"] == "1"


def test_the_reboot_summary_says_where_the_live_file_went(monkeypatch, tmp_path):
    """Run 51502784899: the live /var was the directory of the deployment, the installed one is of the stateroot."""
    inner = "/ostree/deploy/default/deploy/abc.0/var"
    monkeypatch.setitem(MIGRATED, "live-mounts", f"/var /dev/zram1[{inner}] btrfs rw")
    lost = {"sha": "", "marker-exit": "1", "marker-error": "No such file", "marker-found": f"/sysroot{inner}/tmp/m"}
    record, _ = _reboot(monkeypatch, tmp_path, _sections({**REBOOTED, **lost}))
    summary = record["reboot-summary"]
    assert record["status"] == "fail" and "sha256" in record["error"]
    for fact in (f"/dev/zram1[{inner}]", f"/sysroot{inner}/tmp/m"):
        assert fact in summary and summary.index(fact) < summary.index("mounts now:")


def test_a_disk_that_does_not_boot_leaves_the_serial_and_the_emergency_shell(monkeypatch, tmp_path):
    record, did = _reboot(monkeypatch, tmp_path, "", boots=False)
    assert record["status"] == "fail" and did[-1] == "emergency"
    assert "Failed to mount /sysroot" in record["error"]


@pytest.mark.parametrize("fault", ["probe-timeout", "probe-oserror", "no-answer", "restart"])
def test_a_reboot_fault_is_a_failed_record_and_never_an_exception(monkeypatch, tmp_path, fault):
    def broken():
        raise DriverError("swtpm did not start")

    answer = {
        "probe-timeout": subprocess.TimeoutExpired("ssh", 60), "probe-oserror": OSError("no ssh"), "no-answer": "",
    }.get(fault, _sections(REBOOTED))
    record, _ = _reboot(monkeypatch, tmp_path, answer, restart=broken if fault == "restart" else None)
    assert record["status"] == "fail" and record["error"]


@pytest.mark.parametrize("tpm", [True, False])
def test_only_a_lane_with_no_tpm_types_the_passphrase_at_once(monkeypatch, tmp_path, tpm):
    typed, lines, asked, clock = [], [], [], [1000.0]
    monkeypatch.setattr(run_e2e, "type_disk_passphrase", lambda *_a: typed.append(1) or True)
    monkeypatch.setattr(run_e2e, "disk_prompt_on_screen", lambda *_a: True)
    monkeypatch.setattr(run_e2e, "seed_migrate_record", lambda *_a: {"id": "seed-migrate", "status": "pass"})
    monkeypatch.setattr(run_e2e.time, "monotonic", lambda: clock[0])

    def reboot(_args, _boot, _record, qmp, _shot, _restart, unlock):
        type(qmp).type_line = lambda _self, text: lines.append(text)
        for _ in range(2):  # Two boots: the second starts anew.
            unlock()
            assert lines == [run_e2e.E2E_PASSWORD] * (len(asked) if tpm else 0)
            clock[0] += run_e2e.TPM_GRACE
            unlock()
            asked.append(unlock.boot_asked())
        return {"id": "seed-reboot", "status": "fail"}

    monkeypatch.setattr(run_e2e, "seed_reboot_record", reboot)
    _run_live_stages(monkeypatch, tmp_path, seed=True, migrate=True, tpm=tpm)
    if tpm:
        # The prompt is noticed, and then answered with the test passphrase.
        assert (typed, lines, asked) == ([], [run_e2e.E2E_PASSWORD] * 2, [True, True])
    else:
        # A typed passphrase is what this lane expects. The third look comes
        # less than 45 s after the second, so it types nothing.
        assert (len(typed), lines, asked) == (3, [], [False, False])


SB_ON, SB_OFF = (0, "   6   0   0   0   1\n"), (0, "   6   0   0   0   0\n")


@pytest.mark.parametrize(
    "secure_boot,installed,status,value",
    [
        (True, SB_ON, "pass", 1),
        (True, SB_OFF, "fail", 0),
        (True, (1, "od: SecureBoot: No such file or directory\n"), "fail", None),
        (True, subprocess.TimeoutExpired("ssh", 60), "fail", None),
        (False, SB_OFF, "pass", None),
    ],
)
def test_a_migrate_lane_reads_secure_boot_on_the_migrated_disk(
    monkeypatch, tmp_path, secure_boot, installed, status, value
):
    reads, restarted = [], []

    def ssh_run(_port, _key, command, user="liveuser", timeout=120):
        if "SecureBoot-" in command:
            reads.append("installed" if restarted else "live")
            answer = installed if restarted else SB_ON
            if isinstance(answer, Exception):
                raise answer
            return answer
        if command == run_e2e.SEED_PROBE:
            return 0, _probe_output()
        return 0, "app_id=org.gnome.Setup\n" if command == run_e2e.STAMP_LOOKUP else ""

    monkeypatch.setattr(run_e2e, "SECURE_BOOT_RECORDS", {})
    monkeypatch.setattr(run_e2e, "Qmp", lambda _p: types.SimpleNamespace(screendump=lambda _ppm: None))
    monkeypatch.setattr(run_e2e, "ssh_run", ssh_run)
    monkeypatch.setattr(
        run_e2e, "ssh_result", lambda *_a, **_k: subprocess.CompletedProcess("ssh", 0, _sections(REBOOTED), "")
    )
    monkeypatch.setattr(run_e2e, "to_png", lambda _ppm, png: png)
    monkeypatch.setattr(run_e2e, "blank", lambda _png: False)
    monkeypatch.setattr(run_e2e, "locale_state", lambda *_a: "")
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(run_e2e, "wait_installed_system", lambda *_a, **_k: (True, "installed"))
    monkeypatch.setattr(run_e2e, "seed_migrate_record", lambda *_a: {"id": "seed-migrate", "status": "pass", **MIGRATED})
    for name in ("switch", "upgrade"):
        record = {"id": f"seed-{name}-rollback", "status": "pass"}
        monkeypatch.setattr(run_e2e, f"seed_{name}_rollback_record", lambda *_a, r=record: dict(r))
    args = _seed_args(
        work=str(tmp_path), virgl=False, tpm=False, no_atspi=False, stamp_timeout=-1,
        btrfs_seed=True, btrfs_migrate=True, secure_boot=secure_boot,
    )
    code = run_e2e.run_stages(args, "usb", tmp_path, tmp_path, lambda: restarted.append(True))
    stages = json.loads((tmp_path / "usb-stages.json").read_text())
    reboot = next(s for s in stages["stages"] if s["id"] == "seed-reboot")
    assert reboot["status"] == status, reboot
    assert (code == 0) is (status == "pass")
    if not secure_boot:
        assert reads == [] and "secure_boot" not in stages
        return
    assert reads == ["live", "installed"]
    assert stages["secure_boot"]["installed"]["value"] == value
    assert stages["secure_boot"]["installed"]["enabled"] is (status == "pass")
    if status == "fail":
        assert "installed system does not run with Secure Boot on" in reboot["error"]


@pytest.mark.parametrize("asked", [False, True])
def test_a_secure_boot_fault_keeps_the_other_reboot_errors(monkeypatch, tmp_path, asked):
    monkeypatch.setattr(run_e2e, "secure_boot_fault", lambda *_a: "Secure Boot is off")
    wrong = _sections({**REBOOTED, "sha": "c" * 64})
    record, _ = _reboot(monkeypatch, tmp_path, wrong, tpm=True, asked=asked)
    assert record["status"] == "fail"
    assert "sha256" in record["error"] and "Secure Boot is off" in record["error"]
    assert (run_e2e.TPM_ASKED in record["error"]) is asked


# --- bootc switch and rollback on the migrated disk -------------------------

OLD_DIGEST, NEW_DIGEST = "sha256:" + "a" * 64, "sha256:" + "b" * 64


class MigratedGuest:
    """The migrated system: `bootc switch` and `rollback` choose what the next boot starts."""

    def __init__(self, *, boots_into=None, switch_rc=0, spec=True, markers=()):
        self.digest, self.next, self.boot = OLD_DIGEST, OLD_DIGEST, 1
        self.boots_into, self.switch_rc, self.spec = boots_into, switch_rc, spec
        self.markers, self.sent = list(markers), []

    def ssh_run(self, _port, _key, command, user="liveuser", timeout=120):
        assert user == "root"
        self.sent.append(command)
        if command == run_e2e.TPM_DIAGNOSTICS:
            return 0, "systemd-cryptsetup: no TPM2 device"
        if command == "systemctl reboot":
            self.boot += 1
            self.digest = self.boots_into or self.next
            raise subprocess.TimeoutExpired("ssh", timeout)  # The guest goes away.
        if "boot_id" in command:
            return 0, f"b-{self.boot}\n"
        if command.startswith("bootc rollback"):
            self.next = OLD_DIGEST
            return 0, ""
        assert command == "bootc status --format=json", command
        spec = {"image": {"image": "ghcr.io/tuna-os/bonito:gnome-testing"}} if self.spec else None
        booted = {"image": {"image": {"image": "ghcr.io/x"}, "imageDigest": self.digest}}
        return 0, json.dumps({"spec": spec, "status": {"booted": booted}})

    def switch(self, _root, target, transport=""):
        assert target == f"ghcr.io/tuna-os/bonito@{NEW_DIGEST}"
        self.next = NEW_DIGEST
        return {"rc": self.switch_rc, "output": "no space left" if self.switch_rc else "", "samples": ["t=60s rc=0"]}

    def probe(self, _args, marker):
        assert marker == MIGRATED["marker"]
        sha = self.markers.pop(0) if self.markers else MIGRATED["sha-before"]
        return {"sha": sha or "", "marker-error": "" if sha else "No such file"}, {
            "complete": sha is not None, "attempts": 1, "ssh-status": 0, "ssh-stderr": ""}


def _switch(monkeypatch, tmp_path, guest, *, asked=(), tpm=True, candidate=NEW_DIGEST):
    monkeypatch.setattr(run_e2e, "ssh_run", guest.ssh_run)
    monkeypatch.setattr(run_e2e, "watched_bootc_switch", guest.switch)
    monkeypatch.setattr(run_e2e, "read_reboot_facts", guest.probe)
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    unlock, shots = Unlock(*asked, tpm=tpm), []
    record = run_e2e.seed_switch_rollback_record(
        _seed_args(work=str(tmp_path), candidate=candidate), {"id": "seed-migrate", **MIGRATED}, shots.append, unlock,
    )
    assert record["id"] == "seed-switch-rollback"
    return record, shots, unlock


@pytest.mark.parametrize("tpm", [True, False])
def test_the_migrated_disk_switches_and_rolls_back(monkeypatch, tmp_path, tpm):
    guest = MigratedGuest()
    record, shots, unlock = _switch(monkeypatch, tmp_path, guest, tpm=tpm)
    assert record["status"] == "pass", record
    assert [b["digest"] for b in record["booted"]] == [NEW_DIGEST, OLD_DIGEST]
    assert record["marker-shas"] == [MIGRATED["sha-before"]] * 2
    assert record["baseline"] == OLD_DIGEST and record["candidate"].endswith(NEW_DIGEST)
    assert record.get("tpm-unlock") == ("pass" if tpm else None)
    assert guest.boot == 3 and unlock.did and len(shots) == 2


@pytest.mark.parametrize(
    "guest, message",
    [
        ({"boots_into": OLD_DIGEST}, "expected " + NEW_DIGEST),
        ({"boots_into": NEW_DIGEST}, "expected " + OLD_DIGEST),
        ({"switch_rc": 1}, "no space left"),
        ({"markers": [""]}, "No such file"),
        ({"markers": [MIGRATED["sha-before"], "bb22"]}, "sha256"),
        ({"markers": [None]}, "cut short"),
        # `spec` can be null: a failed record, never an exception.
        ({"spec": False}, "NoneType"),
    ],
)
def test_a_failed_switch_or_rollback_is_named(monkeypatch, tmp_path, guest, message):
    record, _, _ = _switch(monkeypatch, tmp_path, MigratedGuest(**guest))
    assert record["status"] == "fail" and message in record["error"], record


class UpgradeGuest(MigratedGuest):
    """The migrated system with a local OCI reference: `bootc upgrade` pulls whatever it holds."""

    REF_OLD, REF_NEW = "sha256:" + "c" * 64, "sha256:" + "d" * 64

    def __init__(
        self, *, same=False, upgrade_rc=0, copy_rc=0, skopeo_rc=0, fill_rc=0, rollback_rc=0, local_switch_rc=0, bare=False,
        composefs=False, mark_rc=0,
        **kw,
    ):
        super().__init__(**kw)
        self.ref, self.same, self.upgrade_rc, self.copy_rc = None, same, upgrade_rc, copy_rc
        self.skopeo_rc, self.fill_rc, self.rollback_rc, self.local_switch_rc = skopeo_rc, fill_rc, rollback_rc, local_switch_rc
        self.bare = bare  # skopeo prints no digest
        self.stored = self.marked = False
        self.composefs, self.mark_rc = composefs, mark_rc

    def ssh_run(self, port, key, command, user="liveuser", timeout=120):
        # The baseline is the booted deployment, exported to local storage and
        # copied to the layout. GHCR does not hold it.
        self.sent.append(command)
        if command.startswith("rm -rf " + run_e2e.UPGRADE_REF_DIR + " && bootc image copy-to-storage"):
            assert command.endswith("--target " + run_e2e.UPGRADE_BASELINE_IMAGE + " 2>&1"), command
            if self.copy_rc:
                return self.copy_rc, "error: Copying to containers-storage: no space left"
            self.stored = True
            return 0, "Copying local image to containers-storage done"
        if command.startswith("skopeo copy containers-storage:" + run_e2e.UPGRADE_BASELINE_IMAGE):
            assert self.stored and command.split(" ")[3] == "oci:" + run_e2e.UPGRADE_REF, command
            if self.skopeo_rc:
                return self.skopeo_rc, "FATA[0001] writing blob: no space left on device"
            self.ref = self.REF_OLD
            return 0, ("Writing manifest to image destination\n" if self.bare else self.ref + "\n")
        if "podman commit" in command:
            assert self.composefs and self.stored and self.ref is None, command
            self.marked = True
            return self.mark_rc, "Error: no space left" if self.mark_rc else ""
        if command == "bootc status --format=json" and self.composefs:
            rc, out = super().ssh_run(port, key, command, user, timeout)
            status = json.loads(out)
            status["status"]["booted"]["composefs"] = {"verity": "ab"}
            return rc, json.dumps(status)
        if command.startswith("podman rmi " + run_e2e.UPGRADE_BASELINE_IMAGE):
            self.stored = False
            return 0, "Untagged: " + run_e2e.UPGRADE_BASELINE_IMAGE
        if command.startswith("rm -rf " + run_e2e.UPGRADE_REF_DIR):
            assert "docker://ghcr.io/tuna-os/bonito@" + NEW_DIGEST in command, command
            if self.fill_rc:
                return self.fill_rc, "FATA[0002] manifest unknown"
            self.ref = self.REF_OLD if self.same else self.REF_NEW
            return 0, self.ref + "\n"
        if command.startswith("bootc rollback"):
            self.next = self.REF_OLD
            return (self.rollback_rc, "error: no rollback deployment" if self.rollback_rc else "")
        if command.startswith("bootc upgrade"):
            self.next = self.ref
            return (self.upgrade_rc, "no space left" if self.upgrade_rc else "")
        return super().ssh_run(port, key, command, user, timeout)

    def switch(self, _root, target, transport=""):
        assert (target, transport) == (run_e2e.UPGRADE_REF, "oci")
        self.next = self.ref
        rc = self.local_switch_rc
        if self.composefs and not self.marked:
            return {"rc": 1, "output": "Target image has the same fs-verity digest", "samples": []}
        return {"rc": rc, "output": "no such layout" if rc else "", "samples": []}


def _upgrade(monkeypatch, tmp_path, guest, *, asked=(), tpm=True, candidate=NEW_DIGEST):
    monkeypatch.setattr(run_e2e, "ssh_run", guest.ssh_run)
    monkeypatch.setattr(run_e2e, "watched_bootc_switch", guest.switch)
    monkeypatch.setattr(run_e2e, "read_reboot_facts", guest.probe)
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    unlock, shots = Unlock(*asked, tpm=tpm), []
    record = run_e2e.seed_upgrade_rollback_record(
        _seed_args(work=str(tmp_path), candidate=candidate), {"id": "seed-migrate", **MIGRATED}, shots.append, unlock,
    )
    assert record["id"] == "seed-upgrade-rollback"
    return record, shots


@pytest.mark.parametrize("composefs", [False, True])
@pytest.mark.parametrize("tpm", [True, False])
def test_the_migrated_disk_follows_a_changed_reference_and_rolls_back(monkeypatch, tmp_path, tpm, composefs):
    guest = UpgradeGuest(composefs=composefs)
    guest.digest = guest.REF_OLD  # The baseline is booted from the reference after `bootc switch`.
    record, shots = _upgrade(monkeypatch, tmp_path, guest, tpm=tpm)
    assert record["status"] == "pass", record
    assert [b["digest"] for b in record["booted"]] == [guest.REF_OLD, guest.REF_NEW, guest.REF_OLD]
    assert record["marker-shas"] == [MIGRATED["sha-before"]] * 3 and len(shots) == 3
    assert "containers-storage done" in record["baseline-export-output"] and record["reference-baseline"] == guest.REF_OLD
    assert not any("docker://" in c and OLD_DIGEST in c for c in guest.sent), guest.sent
    assert not guest.stored and any(c.startswith("podman rmi") for c in guest.sent)
    assert record.get("tpm-unlock") == ("pass" if tpm else None)


@pytest.mark.parametrize(
    "guest, message",
    [
        ({"same": True}, "same image"),
        ({"upgrade_rc": 1}, "bootc upgrade failed: no space left"),
        # The baseline comes from the booted deployment; its export can fail.
        ({"copy_rc": 1}, "copy-to-storage failed: error: Copying to containers-storage: no space left"),
        ({"markers": [MIGRATED["sha-before"], "bb22"]}, "sha256"),
        ({"markers": [MIGRATED["sha-before"], MIGRATED["sha-before"], "bb22"]}, "sha256"),
        ({"skopeo_rc": 1}, "skopeo copy of the baseline to the local reference failed: FATA[0001] writing blob"),
        ({"composefs": True, "mark_rc": 1}, "another content: Error: no space left"),
        ({"bare": True}, "the layout holds no digest after the baseline fill"),
        ({"fill_rc": 1}, "could not be filled with the candidate: FATA[0002] manifest unknown"),
        ({"local_switch_rc": 1}, "bootc switch to the local reference failed: no such layout"),
        ({"rollback_rc": 1}, "bootc rollback failed: error: no rollback deployment"),
        ({"boots_into": OLD_DIGEST}, "expected"),
    ],
)
def test_a_failed_upgrade_is_named(monkeypatch, tmp_path, guest, message):
    record, _ = _upgrade(monkeypatch, tmp_path, UpgradeGuest(**guest))
    assert record["status"] == "fail" and message in record["error"], record


def test_a_failed_baseline_copy_still_removes_the_storage_image(monkeypatch, tmp_path):
    guest = UpgradeGuest(skopeo_rc=1)
    record, _ = _upgrade(monkeypatch, tmp_path, guest)
    assert record["status"] == "fail" and not guest.stored
    assert "Untagged" in record["baseline-remove-output"]


@pytest.mark.parametrize("candidate", ["latest", "sha256:abc", "sha256:" + "d" * 64 + "'; rm -rf /; '"])
def test_an_upgrade_candidate_that_is_no_digest_is_refused(monkeypatch, tmp_path, candidate):
    guest = UpgradeGuest()
    record, _ = _upgrade(monkeypatch, tmp_path, guest, candidate=candidate)
    assert record["status"] == "fail" and "not an image reference" in record["error"]
    assert not any(c.startswith("rm -rf") for c in guest.sent), guest.sent


def test_an_upgrade_without_a_candidate_is_todo(monkeypatch, tmp_path):
    record, _ = _upgrade(monkeypatch, tmp_path, UpgradeGuest(), candidate="")
    assert record["status"] == "todo"


@pytest.mark.parametrize("asked, boots", [((True,), 1), ((False, True), 2), ((False, False, True), 3)])
def test_a_prompt_on_any_restart_fails_the_upgrade_record(monkeypatch, tmp_path, asked, boots):
    guest = UpgradeGuest()
    guest.digest = guest.REF_OLD
    record, _ = _upgrade(monkeypatch, tmp_path, guest, asked=asked)
    assert (record["status"], record["tpm-unlock"]) == ("fail", "fail")
    assert run_e2e.TPM_ASKED in record["error"] and len(record["booted"]) == boots
    assert "no TPM2 device" in record["tpm-diagnostics"]


def test_the_upgrade_record_shows_a_tpm_unlock_only_after_three_restarts(monkeypatch, tmp_path):
    # A failure after the first restart, with no prompt: the unlock was not seen three times.
    record, _ = _upgrade(monkeypatch, tmp_path, UpgradeGuest(upgrade_rc=1))
    assert record["status"] == "fail" and len(record["booted"]) == 1
    assert record["tpm-unlock"] == "not seen"
    guest = UpgradeGuest()
    guest.digest = guest.REF_OLD
    record, _ = _upgrade(monkeypatch, tmp_path, guest)
    assert (record["status"], len(record["booted"]), record["tpm-unlock"]) == ("pass", 3, "pass")


class SwitchRoot:
    """`root` for watched_bootc_switch: keeps the commands and answers the poll with a finished switch."""

    def __init__(self):
        self.sent = []

    def __call__(self, command, timeout=120):
        self.sent.append(command)
        if command == run_e2e.SWITCH_SAMPLE:
            return 0, "rc=0 boot=b1 last=Queued for next boot"
        return 0, ""


def _real_switch(**kw):
    guest, clock = SwitchRoot(), iter(range(0, 10_000, 5))
    result = run_e2e.watched_bootc_switch(guest, clock=lambda: next(clock), sleep=lambda _s: None, **kw)
    return guest, result


def test_the_switch_command_names_the_transport_before_the_reference():
    guest, result = _real_switch(target="/var/tmp/e2e-upgrade-ref:ref", transport="oci")
    assert result["rc"] == 0
    assert "bootc switch --transport oci /var/tmp/e2e-upgrade-ref:ref;" in guest.sent[0], guest.sent[0]


def test_the_switch_command_has_no_transport_by_default():
    guest, _ = _real_switch(target="ghcr.io/tuna-os/bonito@" + NEW_DIGEST)
    assert "bootc switch ghcr.io/tuna-os/bonito@" + NEW_DIGEST + ";" in guest.sent[0]
    assert "--transport" not in guest.sent[0]


@pytest.mark.parametrize("transport", ["oci; rm", "oci'", "oci registry", "$(id)"])
def test_a_transport_with_shell_syntax_is_refused(transport):
    guest = SwitchRoot()
    with pytest.raises(run_e2e.DriverError, match="not a transport"):
        run_e2e.watched_bootc_switch(guest, "/var/tmp/e2e-upgrade-ref:ref", transport=transport)
    assert guest.sent == []


@pytest.mark.parametrize("asked, boots", [((True,), 1), ((False, True), 2)])
def test_a_prompt_on_either_reboot_fails_the_switch_record(monkeypatch, tmp_path, asked, boots):
    record, _, _ = _switch(monkeypatch, tmp_path, MigratedGuest(), asked=asked)
    assert (record["status"], record["tpm-unlock"]) == ("fail", "fail")
    assert "TPM" in record["error"] and len(record["booted"]) == boots
    assert "no TPM2 device" in record["tpm-diagnostics"]


def test_a_prompt_and_a_boot_that_stops_are_both_named(monkeypatch, tmp_path):
    guest = MigratedGuest()

    def gone(*args, **kwargs):
        # The guest never answers after the reboot.
        if guest.boot > 1:
            raise subprocess.TimeoutExpired("ssh", 30)
        return MigratedGuest.ssh_run(guest, *args, **kwargs)

    guest.ssh_run, clock = gone, [0.0]

    def tick():
        clock[0] += 60
        return clock[0]

    monkeypatch.setattr(run_e2e.time, "monotonic", tick)
    record, _, _ = _switch(monkeypatch, tmp_path, guest, asked=(True,))
    assert record["status"] == "fail" and "did not come back" in record["error"] and "TPM" in record["error"]


def test_no_candidate_leaves_the_switch_a_todo(monkeypatch, tmp_path):
    guest = MigratedGuest()
    record, _, _ = _switch(monkeypatch, tmp_path, guest, candidate="")
    assert record["status"] == "todo" and "candidate" in record["note"] and guest.sent == []


FAKE_BTRFS = f"""
case "$*" in
"device stats /sysroot") printf '%s\\n' '{_stats("/dev/mapper/luks-x")}' ;;
*) printf '%s\\n' '{SHOW_FAILED}' >&2; exit 1 ;;
esac"""


def _run_reboot_probe(tmp_path, marker, **tools):
    """The facts of the probe script, run here with fake tools."""
    fakes = tmp_path / "bin"
    fakes.mkdir()
    for name, body in {
        "findmnt": "echo btrfs",
        "btrfs": FAKE_BTRFS,
        "find": 'echo "$*"',
        "lsblk": 'echo "$* crypt"',
        "getenforce": "echo Enforcing",
        "systemctl": "echo degraded; exit 1",
        "journalctl": "echo '[ 1.0] h kernel: BTRFS info'; echo '[ 2.0] h audit: avc:  denied'; echo '[ 3.0] h x: other'",
        **tools,
    }.items():
        (fakes / name).write_text(f"#!/bin/sh\n{body}\n")
        (fakes / name).chmod(0o755)
    out = subprocess.run(
        ["sh", "-c", run_e2e.reboot_probe(str(marker))], env={"PATH": f"{fakes}:/usr/bin:/bin"},
        capture_output=True, text=True, check=True,
    )
    assert not out.stderr
    facts = run_e2e.seed_facts(out.stdout)
    assert set(facts) == set(REBOOTED)
    # The record puts the facts beside its own keys.
    assert not set(facts) & {"id", "status", "error"}
    assert facts["end"] == run_e2e.REBOOT_PROBE_END
    return facts


def test_the_reboot_probe_script_reads_a_guest(tmp_path):
    marker = tmp_path / "a marker"
    marker.write_text("live\n")
    facts = _run_reboot_probe(tmp_path, marker)
    assert facts["sha"] == hashlib.sha256(b"live\n").hexdigest()
    assert (facts["marker-exit"], facts["marker-error"], facts["btrfs-exit"]) == ("0", "", "1")
    # The scan of all mounts fails as in run 51502784899; the devices do not come from it.
    assert facts["btrfs-show"] == SHOW_FAILED and facts["devices-exit"] == "0"
    assert run_e2e.stats_devices(facts["devices"]) == ["/dev/mapper/luks-x"]
    assert "/sysroot/ostree/deploy" in facts["marker-found"] and marker.name in facts["marker-found"]
    assert "-delete" not in facts["marker-found"] and "-exec" not in facts["marker-found"]
    assert "/dev/mapper/luks-x crypt" in facts["chain"] and facts["root-fstype"] == "btrfs"
    assert str(marker) in facts["files"] and "uid=" in facts["user"] and "/usr/bin" in facts["path"]
    assert facts["selinux"] == "Enforcing" and facts["system-state"] == "degraded"
    assert "BTRFS info" in facts["journal"] and "denied" in facts["journal"] and "other" not in facts["journal"]


def test_the_reboot_probe_script_says_why_a_command_failed(tmp_path):
    facts = _run_reboot_probe(
        tmp_path, tmp_path / "absent", btrfs="echo 'ERROR: cannot open' >&2; exit 7",
        journalctl="echo 'No journal files were found.' >&2; exit 1",
    )
    assert facts["devices-exit"] == facts["btrfs-exit"] == "7" and "cannot open" in facts["devices"] and facts["chain"] == ""
    assert facts["sha"] == "" and facts["marker-exit"] == "1" and "No such file" in facts["marker-error"]
    assert "No such file" in facts["files"] and "No journal files" in facts["journal"]


def test_a_missing_sprout_touches_no_disk(monkeypatch, tmp_path):
    def never(*_a):
        raise AssertionError("the probe ran without a sprout")

    monkeypatch.setattr(run_e2e, "seed_migrate_record", never)
    code, order, seen = _run_live_stages(
        monkeypatch, tmp_path, seed=True, migrate=True, probe=_probe_output(seed_dev="")
    )
    assert code != 0 and order == ["probe"]
    assert seen == {"live-boot": "pass", "seed-sprout": "fail", "seed-migrate": "fail"}
    record = json.loads((tmp_path / "usb-stages.json").read_text())["stages"][-1]
    assert "sprout" in record["error"]


def test_btrfs_migrate_is_opt_in_and_needs_btrfs(monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(run_e2e, "run_cell", lambda args: seen.append(args) or 0)
    run_e2e.main(["--dry-run"])
    run_e2e.main(["--dry-run", "--btrfs-migrate"])
    assert [(a.btrfs_seed, a.btrfs_migrate) for a in seen] == [(False, False), (True, True)]
    with pytest.raises(SystemExit) as stopped:
        run_e2e.main(["--dry-run", "--btrfs-migrate", "--filesystem", "xfs"])
    assert stopped.value.code == 2 and "btrfs" in capsys.readouterr().err


def test_the_migrate_plan_lists_the_probe_and_no_later_stage(capsys):
    assert run_e2e.main(["--dry-run", "--btrfs-migrate", "--boot", "usb"]) == 0
    plan = capsys.readouterr().out
    assert "probe seed-sprout" in plan and "probe seed-migrate" in plan
    assert "probe seed-reboot" in plan and "probe seed-switch-rollback" in plan
    assert "probe seed-upgrade-rollback" in plan
    assert re.findall(r"^  stage (\S+):", plan, re.MULTILINE) == ["live-boot"]
    run_e2e.main(["--dry-run", "--btrfs-seed", "--boot", "usb"])
    plan = capsys.readouterr().out
    assert "seed-migrate" not in plan and "seed-reboot" not in plan and "seed-switch" not in plan
    assert re.findall(r"^  stage (\S+):", plan, re.MULTILINE) == stages.stage_ids()


def test_the_workflow_wires_btrfs_migrate_and_never_publishes_it():
    triggers, job = _workflow()
    for event in ("workflow_dispatch", "workflow_call"):
        entry = triggers[event]["inputs"]["btrfs_migrate"]
        assert entry["type"] == "boolean" and entry["default"] is False
    terms = [t.strip() for t in job["env"]["PUBLISH"].strip("${} ").split("&&")]
    assert "!inputs.btrfs_migrate" in terms and "!inputs.btrfs_seed" in terms
    steps = {s.get("name"): s for s in job["steps"]}
    seed = steps["Build the medium"]["env"]["MEDIUM_BTRFS_SEED"].strip("${} ")
    assert seed == "(inputs.btrfs_seed || inputs.btrfs_migrate || inputs.fishermand_install) && '1' || '0'"
    e2e = steps["End-to-end with screenshots"]
    assert "inputs.btrfs_migrate" in e2e["env"]["BTRFS_MIGRATE"]
    assert "seed+=(--btrfs-migrate)" in e2e["run"]
    assert "!inputs.fishermand_install" in terms and "seed+=(--fishermand-install)" in e2e["run"]


def test_the_evidence_readers_accept_a_migrate_lane(tmp_path, capsys):
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    records = [
        {"id": "live-boot", "status": "pass"},
        {"id": "seed-sprout", "status": "pass"},
        {"id": "seed-migrate", "status": "fail", "error": "boot_id changed", "replies": [{"step": "copy"}]},
    ]
    run_e2e.finish(evidence, "usb", records, 1)
    summary = tmp_path / "summary.md"
    argv = ["--evidence", str(evidence), "--medium", "none.iso", "--out", str(tmp_path / "c.json")]
    assert load("compare_paths").main([*argv, "--summary", str(summary)]) == 0
    assert "| live-boot | — | pass |" in summary.read_text()
    assert len(json.loads((tmp_path / "c.json").read_text())["stages"]["usb"]) == 3
    capsys.readouterr()
    assert load("failed_lane_log").main(["x", str(tmp_path)]) == 0
    assert "seed-migrate: fail: boot_id changed" in capsys.readouterr().out


# The guest script itself, with fakes for the disk tools and the real Varlink
# service behind the socket. It names its paths outright, with no override, so
# the test rewrites them.
MIGRATE_FAKES = {
    "findmnt": 'case "$*" in *FSTYPE*) echo "${ROOTFS-btrfs}" ;; *) echo /var ;; esac',
    "btrfs": """
case "$*" in *dump-super*) printf 'dev_item.bytes_used\\t1000\\n' ;;
"device add"*) echo "$*" >>"$T/calls"; touch "$T/moved" ;; "device remove"*) echo "$*" >>"$T/calls" ;; esac
case "$*" in
"filesystem show"*) echo "ERROR: not a btrfs filesystem: /usr" >&2; exit 1 ;;
"device stats"*)
  if [ -e "$T/moved" ]; then d="$T/dev/mapper/medium-migrate0"; else d=/dev/zram0; fi
  printf '[%s].write_io_errs 0\\n[%s].read_io_errs 0\\n' "$d" "$d" ;; esac
""",
    "lsblk": """
for last; do :; done
case "$*" in
*-nrspo*) [ "$last" = /dev/sda3 ] && printf '/dev/sda3\\n%s\\n' "${SEED_DISK-/dev/sda}" ;;
*SIZE*) case "$last" in /dev/sda1) echo 536870912 ;; *) echo 2147483649 ;; esac ;;
*PARTTYPE*) if [ "$last" = /dev/sda ]; then
     printf '/dev/sda \\n/dev/sda1 C12A7328-F81F-11D2-BA4B-00A0C93EC93B\\n'
     [ -n "${NO_BOOT-}" ] || echo '/dev/sda2 bc13c2ff-59e6-4262-a352-b275fd6f7172'
   fi
   echo "${last}3 4f68bce3-e8cd-4db1-96e7-fbcaf984b709" ;;
*-dnro*) echo "${KIND-disk}" ;;
*) printf '%s disk\\n' "$last"
   [ -z "${OLD_PART-}" ] && [ ! -e "$T/parted" ] || printf '%s1 part\\n' "$last" ;;
esac
""",
    "wipefs": 'printf "%s" "${SIGNATURE-}"',
    "sfdisk": 'cat >"$T/table"; echo "sfdisk $*" >>"$T/calls"; touch "$T/parted"',
    "udevadm": "",
    "cryptsetup": """
echo "cryptsetup $*" >>"$T/calls"
while [ $# -gt 0 ]; do [ "$1" != --key-file ] || cat "$2" >>"$T/key"; verb="${verb:-$1}"; last="$1"; shift; done
[ "$verb" != open ] || : >"$T/dev/mapper/$last"
[ "$verb" != luksUUID ] || echo 33333333-3333-4333-8333-333333333333
[ "$verb" != luksDump ] || { printf 'Keyslots:\n  0: luks2\nTokens:\n'
  [ ! -e "$T/enrolled" ] || printf '  0: systemd-tpm2\n\ttpm2-blob:  c0 ff ee\n'
  printf 'Digests:\n  0: pbkdf2\n'; }
""",
    "systemd-cryptenroll": """
echo "systemd-cryptenroll $*" >>"$T/calls"
[ -z "${NO_TPM-}" ] || { echo "No TPM2 device found." >&2; exit 1; }
for a; do case "$a" in --unlock-key-file=*) cat "${a#*=}" >"$T/enrol-key" ;; esac; done
[ -n "${NO_TOKEN-}" ] || : >"$T/enrolled"
""",
    "sync": "",
    # As absent: the host may have a real one, of any version.
    "varlinkctl": "exit 1",
}


@pytest.fixture
def migrate_guest():
    # Not tmp_path: under xdist it makes the socket path longer than the 107
    # bytes of AF_UNIX, and bind() fails.
    with tempfile.TemporaryDirectory(prefix="mg", dir="/tmp") as root:
        yield _migrate_guest(Path(root))


def _migrate_guest(tmp_path):
    fakes = tmp_path / "bin"
    fakes.mkdir()
    for name, body in MIGRATE_FAKES.items():
        (fakes / name).write_text(f"#!/bin/sh\n{body}\n")
        (fakes / name).chmod(0o755)
    for name in ("dev/disk/by-id", "dev/mapper", "run/tunaos", "var/tmp"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "dev/vda").write_text("")
    (tmp_path / "dev/disk/by-id/virtio-TARGET").symlink_to(tmp_path / "dev/vda")
    (tmp_path / "run/medium-seed-dev").write_text("/dev/sda3\n")
    finish = tmp_path / "usr/libexec/medium-migrate-finish"
    finish.parent.mkdir(parents=True)
    finish.write_text('#!/bin/sh\necho "finish $*" >>"$T/calls"; echo "ERROR: fake" >&2; exit "${FINISH-0}"\n')
    finish.chmod(0o755)
    script = MIGRATE_SCRIPT_FILE.read_text()
    for path in ("/dev/disk/", "/dev/mapper/", "/run/", "/var/tmp", "/usr/libexec/"):
        assert path in script
        script = script.replace(path, f"{tmp_path}{path}")

    def run(lane="no-tpm", **env):
        out = subprocess.run(
            ["bash", "-c", script, "migrate-probe", "20", lane], capture_output=True, text=True, check=False, timeout=60,
            env={"PATH": f"{fakes}:/usr/bin:/bin", "T": str(tmp_path), **env},
            input=env.pop("STDIN", "secret passphrase\n"),
        )
        log = tmp_path / "calls"
        return run_e2e.seed_facts(out.stdout), log.read_text() if log.exists() else "", out

    return tmp_path, run


def test_the_migrate_script_parses():
    subprocess.run(["bash", "-n", str(MIGRATE_SCRIPT_FILE)], check=True)
    # The service is under test, and the target is never guessed.
    code = re.sub(r"^\s*#.*$", "", MIGRATE_SCRIPT_FILE.read_text(), flags=re.MULTILINE)
    assert "medium-migrate-btrfs" not in code and "/dev/vd" not in code


@pytest.mark.parametrize(
    "env, message",
    [
        ({"absent": "1"}, "absent"),
        ({"KIND": "part"}, "whole disk"),
        ({"OLD_PART": "1"}, "partitions"),
        ({"SIGNATURE": "0x0 xfs"}, "signature"),
        ({"SEED_DISK": "TARGET"}, "medium"),
        ({"ROOTFS": "tmpfs"}, "btrfs"),
        ({"STDIN": ""}, "passphrase"),
    ],
)
def test_the_disk_guard_writes_nothing_to_a_wrong_target(migrate_guest, env, message):
    tmp, run = migrate_guest
    if env.pop("absent", None):
        (tmp / "dev/disk/by-id/virtio-TARGET").unlink()
    if "SEED_DISK" in env:
        env["SEED_DISK"] = str(tmp / "dev/vda")
    facts, calls, _ = run(**env)
    assert message in facts["problem"] and calls == ""
    assert "replies" not in facts


def test_a_systemd_boot_medium_gets_no_boot_partition(migrate_guest):
    tmp, run = migrate_guest
    run(NO_BOOT="1")
    table = (tmp / "table").read_text().lower().split()
    assert [w for w in table if w.startswith("type=")] == [
        "type=c12a7328-f81f-11d2-ba4b-00a0c93ec93b", "type=4f68bce3-e8cd-4db1-96e7-fbcaf984b709"
    ]


@pytest.fixture
def migrate_service(migrate_guest):
    """The real medium-migrate-varlink, its peer check off (no polkit here)."""
    tmp, _ = migrate_guest
    step = tmp / "step"
    step.write_text(
        '#!/bin/sh\n[ "$1" != --check ] || exit 0\necho "step: add_target"\nbtrfs device add "$1"\n'
        'echo "step: copy"\n[ ! -e "$T/fail" ] || { echo "ERROR: No space left"; exit 1; }\n'
        '[ -e "$T/no-ioctl" ] || sleep 1\n'
    )
    step.chmod(0o755)
    (tmp / "bin/pkcheck").write_text("#!/bin/sh\n")
    (tmp / "bin/pkcheck").chmod(0o755)
    service = ROOT / "installer-medium/live/usr/libexec/medium-migrate-varlink"
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(tmp / "run/tunaos/io.tunaos.Install.Migrate"))
        listener.listen()
        proc = subprocess.Popen(
            ["bash", "-c", f'exec 3<&{listener.fileno()}; exec "{sys.executable}" "{service}"'],
            pass_fds=[listener.fileno()],
            env={"PATH": f"{tmp}/bin:/usr/bin:/bin", "T": str(tmp), "LISTEN_FDS": "1", "MIGRATE_SCRIPT": str(step),
                 "MIGRATE_RUN": str(tmp / "run"), "MIGRATE_POLL": "0.05",
                 "PYTHONPATH": str(ROOT / "tests/fixtures/btrfs_ioctl"),
                 "BTRFS_TARGET": f"{tmp}/dev/mapper/medium-migrate0"},
        )
        yield tmp
        proc.kill()
        proc.wait()


@pytest.mark.parametrize("works", [True, False])
def test_the_migrate_script_calls_the_real_service(migrate_guest, migrate_service, monkeypatch, works):
    tmp, run = migrate_guest
    if not works:
        (tmp / "fail").write_text("")
    facts, calls, out = run()
    mapper = f"{tmp}/dev/mapper/medium-migrate0"
    # The boot partitions are at least as large as those of the medium.
    assert (tmp / "table").read_text().upper().split("\n")[:3] == [
        "SIZE=512MIB, TYPE=C12A7328-F81F-11D2-BA4B-00A0C93EC93B",
        "SIZE=2049MIB, TYPE=BC13C2FF-59E6-4262-A352-B275FD6F7172",
        "TYPE=4F68BCE3-E8CD-4DB1-96E7-FBCAF984B709",
    ]
    assert f"device add {mapper}" in calls and "luksFormat" in calls
    # The passphrase that the harness types after the restart, with no newline,
    # and nothing of it is left or printed.
    assert (tmp / "key").read_text() == "secret passphrase" * 2
    assert not list((tmp / "run").glob("*key*"))
    assert "secret" not in out.stdout + out.stderr + calls
    # The finish step runs only after a migration that worked.
    assert (f"finish {tmp}/dev/vda" in calls) is works and ("finish-exit" in facts) is works
    _guest(monkeypatch, (0, out.stdout))
    record = run_e2e.seed_migrate_record(_seed_args(), SPROUT)
    if works:
        assert record["status"] == "pass", record
        assert record["replies"][-1] == {"step": "done", "progress": 100}
        assert Path(record["marker"]).is_file() and record["luks-uuid"] and "ERROR: fake" in record["finish"]
        assert record["live-mounts"]
    else:
        assert record["status"] == "fail" and "No space left" in record["error"]


def test_a_tpm_lane_enrols_the_target_before_the_migration(migrate_guest, migrate_service):
    tmp, run = migrate_guest
    facts, calls, out = run("tpm")
    assert "problem" not in facts and facts["run-exit"] == "0"
    enrol = next(c for c in calls.splitlines() if c.startswith("systemd-cryptenroll"))
    assert "--tpm2-device=auto" in enrol and "--tpm2-pcrs=7" in enrol and enrol.endswith("/dev/vda3")
    # The key goes in by file, and the passphrase slot stays as the fallback.
    assert (tmp / "enrol-key").read_text() == "secret passphrase" and "wipe" not in enrol
    assert "secret" not in out.stdout + out.stderr + calls and not list((tmp / "run").glob("*key*"))
    assert calls.index("luksFormat") < calls.index("cryptenroll") < calls.index("device add")
    # The type of the token only: no slot, digest or blob of the header.
    assert facts["luks-tokens"] == "systemd-tpm2" and "c0 ff ee" not in out.stdout


def test_a_lane_with_no_tpm_enrols_nothing(migrate_guest, migrate_service):
    _, run = migrate_guest
    facts, calls, _ = run("no-tpm")
    assert facts["run-exit"] == "0" and "cryptenroll" not in calls and "luks-tokens" not in facts


@pytest.mark.parametrize("env, message", [({"NO_TPM": "1"}, "No TPM2 device"), ({"NO_TOKEN": "1"}, "token")])
def test_a_failed_enrolment_stops_before_the_migration(migrate_guest, migrate_service, monkeypatch, env, message):
    tmp, run = migrate_guest
    facts, calls, out = run("tpm", **env)
    assert message in facts["problem"] and "replies" not in facts
    assert "device add" not in calls and "finish" not in calls and not list((tmp / "run").glob("*key*"))
    _guest(monkeypatch, (0, out.stdout))
    assert "no migration started" in run_e2e.seed_migrate_record(_seed_args(tpm=True), SPROUT)["error"]


def test_an_unknown_lane_writes_nothing(migrate_guest):
    _, run = migrate_guest
    facts, calls, _ = run("")
    assert "tpm" in facts["problem"] and calls == ""


@pytest.mark.parametrize("tpm", [True, False])
def test_the_harness_tells_the_guest_script_which_lane_it_is(monkeypatch, tpm):
    sent = _guest(monkeypatch, (0, _sections(MIGRATED)))
    run_e2e.seed_migrate_record(_seed_args(tpm=tpm), SPROUT)
    assert shlex.split(sent[0])[-3:-1] == [str(run_e2e.MIGRATE_LIMIT), "tpm" if tpm else "no-tpm"]


def test_the_migrate_script_gives_varlinkctl_no_short_timeout(migrate_guest):
    tmp, run = migrate_guest
    fake = tmp / "bin/varlinkctl"
    fake.write_text(
        '#!/bin/sh\ncase "$*" in *--help*) echo "  --timeout=SECS" ; exit ;; esac\n'
        'echo "varlinkctl $*" >>"$T/calls"; printf \'\\036{"step":"done","progress":100}\\n\'\n'
    )
    fake.chmod(0o755)
    facts, calls, _ = run()
    # varlinkctl stops after 45 s with no reply unless it is told not to.
    assert "--more" in calls and "--timeout=infinity" in calls
    assert run_e2e.migrate_replies(facts["replies"])[0] == [{"step": "done", "progress": 100}]


# What the installed system of grouper:kde and hummingbird:tuna answered in
# run 50838111534, with the lines of the other commands around it (tunaOS#5982).
def _desktop_guest(*units):
    failed = "".join(f"\u25cf {u:<36} loaded failed failed Some description\n" for u in units)
    return (
        "Disabled\nactive\nactive\n 8 1000 tester seat0 2141 user tty2 no -\n"
        + failed
        + "NAME SIZE TYPE FSTYPE PARTLABEL MOUNTPOINTS\nvda 64G disk\n"
        "root UUID=1 none tpm2-device=auto,discard\n"
    )


def _locale(lang):
    return f"--- /etc/locale.conf\nLANG=x\n--- localectl\nSystem Locale: LANG={lang}\n    VC Keymap: (unset)\n"


def _lane(units=(), live="en_US.UTF-8", installed="en_US.UTF-8", **live_boot):
    return [
        {"id": "live-boot", "status": "pass", "app": "org.tunaos.InstallerNiri",
         "locale-at-end": _locale(live), **live_boot},
        {"id": "desktop-status", "status": "pass", "guest": _desktop_guest(*units),
         "installed-system": f"root=UUID=1\n{_locale(installed)}"},
    ]


def test_a_failed_unit_with_no_issue_is_a_warning_and_a_tracked_one_is_listed():
    judged = evidence_checks.judge(
        "grouper:kde", _lane(["bootc-image-factory-build.service", "example.service"])
    )
    assert len(judged["warnings"]) == 1
    assert "example.service" in judged["warnings"][0]
    assert "bootc-image-factory-build" not in judged["warnings"][0]
    assert len(judged["known"]) == 1
    assert "#5976" in judged["known"][0]
    # The entry holds for its cells only.
    other = evidence_checks.judge("sailfin:kde", _lane(["bootc-image-factory-build.service"]))
    assert "bootc-image-factory-build.service" in other["warnings"][0]


def test_failed_units_reads_only_the_unit_lines():
    text = _desktop_guest("user@60578.service", "zswap-setup@default\\x2dswap.service")
    assert evidence_checks.failed_units(text) == ["user@60578.service", "zswap-setup@default\\x2dswap.service"]
    assert evidence_checks.failed_units(_desktop_guest()) == []
    assert evidence_checks.failed_units(None) == []
    # No bullet, as systemctl prints outside a UTF-8 terminal.
    assert evidence_checks.failed_units("a.mount loaded failed failed A\n") == ["a.mount"]


@pytest.mark.parametrize(
    ("stage_records", "warns"),
    [
        (_lane(installed="C.UTF-8"), True),
        (_lane(), False),
        (_lane(installed="C.UTF-8", **{"locale-chosen": "C.UTF-8"}), False),
        # The niri lanes: the last record is empty, the first one has it.
        (_lane(installed="C.UTF-8", **{"locale-at-end": "", "locale-at-start": _locale("en_US.UTF-8")}), True),
        (_lane(installed="C.UTF-8", **{"locale-at-end": "no answer: timeout"}), False),
        (_lane()[:1], False),
    ],
)
def test_a_locale_that_the_install_lost_is_a_warning(stage_records, warns):
    warnings = evidence_checks.judge("wolffish:kde", stage_records)["warnings"]
    assert bool(warnings) is warns
    if warns:
        assert "en_US.UTF-8" in warnings[0]
        assert "C.UTF-8" in warnings[0]


# `localectl status` as wolffish:niri answered it in run 51600864414 (tunaOS#5983),
# with the section headers of LOCALE_STATE around it.
def _localectl(lang="en_US.UTF-8", keymap="(unset)", layout="(unset)"):
    return (
        "--- localectl\n"
        f"System Locale: LANG={lang}\n"
        f"    VC Keymap: {keymap}\n"
        f"   X11 Layout: {layout}\n"
        "--- app environment\n"
        "--- session manager\n"
        f"LANG={lang}\n"
    )


def _keyboard_lane(live, installed, **live_boot):
    return [
        {"id": "live-boot", "status": "pass", "locale-at-end": live, **live_boot},
        {"id": "desktop-status", "status": "pass", "installed-system": f"root=UUID=1\n{installed}"},
    ]


def test_every_lane_with_both_records_states_the_locale_and_keyboard_of_both_systems():
    judged = evidence_checks.judge("wolffish:niri", _keyboard_lane(_localectl(), _localectl()), known=[])
    assert judged["warnings"] == []
    (notice,) = judged["notices"]
    values = "LANG=en_US.UTF-8, VC Keymap=(unset), X11 Layout=(unset)"
    assert f"live {values}" in notice
    assert f"installed {values}" in notice


@pytest.mark.parametrize("installed", ["(unset)", "n/a", "none", "us"])
def test_a_keymap_that_the_install_lost_is_a_warning(installed):
    lane = _keyboard_lane(_localectl(keymap="de", layout="de"), _localectl(keymap=installed, layout=installed))
    (warning,) = evidence_checks.judge("wolffish:kde", lane, known=[])["warnings"]
    assert "VC Keymap=de" in warning
    assert f"VC Keymap={installed}" in warning
    assert "X11 Layout=de" in warning


@pytest.mark.parametrize("live", ["(unset)", "n/a", "none"])
def test_a_live_session_with_no_keymap_has_none_to_lose(live):
    lane = _keyboard_lane(_localectl(keymap=live, layout=live), _localectl(keymap="us", layout="us"))
    assert evidence_checks.judge("wolffish:kde", lane, known=[])["warnings"] == []


def test_a_keyboard_that_the_test_chose_is_no_loss():
    lane = _keyboard_lane(_localectl(layout="de"), _localectl(layout="fr"), **{"keyboard-chosen": "fr"})
    assert evidence_checks.judge("wolffish:kde", lane, known=[])["warnings"] == []


@pytest.mark.parametrize(
    "lane",
    [
        _keyboard_lane(_localectl(layout="de"), "no answer: timeout"),
        _keyboard_lane("", _localectl()),
        _keyboard_lane(_localectl(layout="de"), _localectl())[:1],
    ],
)
def test_a_missing_localectl_record_is_no_evidence(lane):
    judged = evidence_checks.judge("wolffish:kde", lane, known=[])
    assert judged["warnings"] == []
    assert judged["notices"] == []


def test_a_window_open_with_the_niri_installer_is_a_warning():
    installer = {"title": "Wolffish Installer", "app_id": "org.quickshell", "is_focused": False}
    whats_new = {"title": "What's New", "app_id": "org.quickshell", "is_focused": True}
    alone = evidence_checks.judge("wolffish:niri", _lane(windows=json.dumps([installer])))
    covered = evidence_checks.judge("wolffish:niri", _lane(windows=json.dumps([installer, whats_new])))
    assert alone["warnings"] == []
    assert "What's New" in covered["warnings"][0]
    assert "Wolffish Installer" not in covered["warnings"][0]
    for no_answer in ("", "no answer: timeout", None, "{}"):
        assert evidence_checks.covering_windows(no_answer, "app") == []


def _window(*states):
    return {"name": "Install Wolffish", "role": "frame", "states": ["showing", "visible", *states]}


@pytest.mark.parametrize(
    ("windows", "warns"),
    [
        ([_window()], True),
        ([_window("active")], False),
        # A dialog of the installer has the focus: nothing covers it.
        ([_window(), _window("active")], False),
        # No tree is no evidence, and neither is a record of an older run.
        ([], False),
        (None, False),
    ],
)
def test_an_installer_window_without_the_focus_is_a_warning(windows, warns):
    warnings = evidence_checks.judge("wolffish:kde", _lane(**{"installer-windows": windows}))["warnings"]
    assert bool(warnings) is warns
    if warns:
        assert "Install Wolffish" in warnings[0]


def _tree(*states):
    return [
        {"name": "setup", "role": "application", "states": [], "path": "0"},
        {"name": "Installer", "role": "frame", "states": ["showing", *states], "path": "0.0"},
        {"name": "Next", "role": "push button", "states": ["showing"], "path": "0.0.1"},
    ]


def test_the_record_holds_the_windows_of_the_installer_and_waits_for_the_focus():
    late = iter([[], _tree(), _tree("active")])
    assert run_e2e.installer_windows(lambda _app: next(late), "setup", pause=0) == [
        {"name": "Installer", "role": "frame", "states": ["showing", "active"]}
    ]
    # Never the focus: the last reading that had a window is the record.
    never = iter([_tree(), _tree(), []])
    assert run_e2e.installer_windows(lambda _app: next(never), "setup", tries=3, pause=0) == [
        {"name": "Installer", "role": "frame", "states": ["showing"]}
    ]

    def stalled(_app):
        raise DriverError("the guest did not answer SSH")

    assert run_e2e.installer_windows(stalled, "setup", pause=0) == []


def test_the_atspi_stages_record_the_windows_before_they_press_anything(monkeypatch):
    pressed = []
    guest = types.SimpleNamespace(
        dump=lambda _app: _tree(), press=lambda *_a: pressed.append(1), act=lambda *_a: pressed.append(1)
    )
    monkeypatch.setattr(run_e2e, "GuestAtspi", lambda _args: guest)
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (0, ""))
    monkeypatch.setattr(run_e2e, "daemon_state", lambda _args: "")
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    records = [{"id": "live-boot", "status": "pass"}, {"id": "seed-sprout", "status": "pass"}]

    def walk(*_a, **_k):
        assert records[0]["installer-windows"][0]["name"] == "Installer"
        assert not pressed
        raise DriverError("stop here")

    monkeypatch.setattr(run_e2e, "walk_to_disk", walk)
    args = types.SimpleNamespace(ssh_port=1, ssh_key="k", cell="yellowfin:gnome")
    assert run_e2e.middle_stages_atspi(args, lambda _n: None, None, records, "setup") == 1
    # The check changes no verdict.
    assert records[0]["status"] == "pass"


def test_a_passphrase_prompt_after_the_switch_is_a_warning():
    asked = [{"id": "switch-rollback", "status": "pass", "disk-passphrase-asked": True}]
    assert "passphrase" in evidence_checks.judge("tromso:kde", asked)["warnings"][0]
    assert evidence_checks.judge("tromso:kde", [{"id": "switch-rollback", "status": "pass"}])["warnings"] == []


def test_every_known_failed_unit_names_its_issue_units_and_cells():
    known = evidence_checks.load_known()
    assert known
    for entry in known:
        assert set(entry) == {"issue", "units", "cells"}
        assert isinstance(entry["issue"], int)
        assert entry["units"]
        # Whole-matrix entries would hide a new failure.
        assert all(":" in cell and not cell.startswith("*") for cell in entry["cells"])


def test_the_warnings_reach_the_record_and_the_summary_and_change_no_verdict(tmp_path, monkeypatch, capsys):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setitem(run_e2e.RUN_META, "cell", "grouper:kde")
    lane = _lane(["example.service", "speech-dispatcherd.service"], installed="C.UTF-8")
    assert run_e2e.finish(tmp_path, "usb", lane, 0) == 0
    record = json.loads((tmp_path / "usb-stages.json").read_text())
    assert record["code"] == 0
    assert [s["status"] for s in record["stages"]] == ["pass", "pass"]
    assert len(record["warnings"]) == 2
    assert len(record["known-failures"]) == 1
    text = summary.read_text()
    assert all(w in text for w in [*record["warnings"], *record["known-failures"]])
    assert capsys.readouterr().out.count("::warning ") == 2


class SwitchGuest:
    """An installed guest for stage 7: SSH answers at once, the seat fills later.

    `seat(boot, up)` is what loginctl prints `up` seconds after boot number
    `boot`: 0 is the installed system, 1 the candidate, 2 the baseline.
    """

    CANDIDATE, BASELINE = "sha256:" + "c" * 64, "sha256:" + "b" * 64
    TESTER = "4 1000 tester seat0 2000 user tty2 no -"
    GREETER = "c1 60578 gdm-greeter seat0 1200 greeter tty1 no -"
    WIZARD = "c1 979 gnome-initial-setup seat0 1200 greeter tty1 no -"
    IMAGE_USER = "2 1001 live seat0 1500 user tty1 no -"

    def __init__(self, seat):
        self.now, self.boot, self.booted_at, self.seat = 1000.0, 0, 0.0, seat
        self.pictures = {}

    def sleep(self, seconds):
        self.now += seconds

    def up(self):
        return self.now - self.booted_at

    def ssh_run(self, _port, _key, command, user="liveuser", timeout=120):
        if command == run_e2e.STAMP_LOOKUP:
            return 0, "app_id=org.tunaos.Installer"
        if command == "systemctl reboot":
            self.boot, self.booted_at = self.boot + 1, self.now
        elif command.startswith("cat /proc/sys/kernel/random/boot_id"):
            return 0, f"boot-{self.boot}"
        elif command.startswith("bootc status"):
            digest = self.CANDIDATE if self.boot == 1 else self.BASELINE
            image = {"image": {"image": "ghcr.io/example/image:tag"}, "imageDigest": digest}
            return 0, json.dumps({"spec": {"image": {"image": "ghcr.io/example/image:tag"}},
                                  "status": {"booted": {"image": image}}})
        elif "loginctl list-sessions" in command:
            return 0, self.TESTER if self.boot == 0 else self.seat(self.boot, self.up())
        return 0, ""

    def screendump(self, ppm):
        self.pictures.setdefault(Path(ppm).stem.removeprefix("usb-"), self.up())


def run_stage_7(monkeypatch, tmp_path, seat, cell="example:none", guest_type=SwitchGuest, **overrides):
    """Run every stage on a fake guest: (guest, exit code, the stage 7 record)."""
    guest = guest_type(seat)
    clock = {**vars(time), "monotonic": lambda: guest.now, "sleep": guest.sleep}
    monkeypatch.setattr(run_e2e, "time", types.SimpleNamespace(**clock))
    monkeypatch.setattr(run_e2e, "Qmp", lambda _sock: guest)
    monkeypatch.setattr(run_e2e, "ssh_run", guest.ssh_run)
    monkeypatch.setattr(run_e2e, "to_png", lambda _ppm, png: png)
    # A boot splash is not blank, so no picture is.
    monkeypatch.setattr(run_e2e, "blank", lambda _png: False)
    monkeypatch.setattr(run_e2e, "DISPLAY_RECORDS", {})
    monkeypatch.setattr(run_e2e, "type_disk_passphrase", lambda *_a: False)
    monkeypatch.setattr(run_e2e, "middle_stages_atspi", lambda *_a: 0)
    monkeypatch.setattr(run_e2e, "wait_installed_system", lambda *_a, **_k: (True, "installed"))
    # Stage 7 is under test: stage 5 is the short one, whatever the cell.
    monkeypatch.setattr(run_e2e, "installer_made_account", lambda *_a: True)
    monkeypatch.setattr(run_e2e, "installer_account_login",
                        lambda *_a: {"id": "first-boot-setup", "status": "pass"})
    monkeypatch.setattr(run_e2e, "apply_el10_cmdline_check", lambda _args, result: result)
    monkeypatch.setattr(run_e2e, "watched_bootc_switch",
                        lambda *_a: {"rc": 0, "samples": [], "output": ""})
    args = types.SimpleNamespace(
        work=tmp_path, virgl=False, tpm=False, no_atspi=False, ssh_port=2222, ssh_key="id",
        cell=cell, filesystem="xfs", baseline="", candidate=guest.CANDIDATE,
        medium=tmp_path / "medium.iso")
    vars(args).update(overrides)
    code = run_e2e._run_stages(args, "usb", tmp_path, tmp_path, lambda: None, [], {})
    stages_seen = json.loads((tmp_path / "usb-stages.json").read_text())["stages"]
    assert stages_seen[-1]["id"] == "switch-rollback"
    return guest, code, stages_seen[-1]


def test_stage_7_takes_no_picture_before_the_greeter(monkeypatch, tmp_path):
    """Run 51318804315 (albacore:gnome): SSH answered during the boot splash."""
    late = {1: 100, 2: 200}
    guest, code, record = run_stage_7(
        monkeypatch, tmp_path, lambda boot, up: SwitchGuest.GREETER if up >= late[boot] else "")
    assert code == 0 and record["status"] == "pass"
    assert guest.pictures["7-switch"] >= 100 + run_e2e.GREETER_PAINT
    assert guest.pictures["7-switch-rollback"] >= 200 + run_e2e.GREETER_PAINT
    waits = record["greeter-wait"]
    assert [w["picture"] for w in waits] == ["7-switch", "7-switch-rollback"]
    assert all(w["ready"] and w["greeter"] for w in waits)


@pytest.mark.parametrize("bad_boot,picture", [(1, "7-switch"), (2, "7-switch-rollback")])
@pytest.mark.parametrize("row,user", [("", ""), (SwitchGuest.WIZARD, "gnome-initial-setup")])
def test_stage_7_fails_without_a_login_greeter(monkeypatch, tmp_path, bad_boot, picture, row, user):
    """No greeter in time, or a first-boot wizard on seat0, after either reboot."""
    guest, code, record = run_stage_7(
        monkeypatch, tmp_path, lambda boot, _up: row if boot == bad_boot else SwitchGuest.GREETER)
    assert code == 1 and record["status"] == "fail"
    assert picture not in guest.pictures and "7-failed" in guest.pictures
    wait = record["greeter-wait"][-1]
    assert wait["picture"] == picture and wait["ready"] is False
    assert wait["wizard"] is bool(user) and wait["seat0-user"] == user
    for fact in (f"{picture}:", str(wait["seconds"]), user):
        assert fact in record["error"]


def test_stage_7_failure_keeps_the_switched_boot_diagnostics(monkeypatch, tmp_path):
    seen = []
    inner = SwitchGuest.ssh_run

    def ssh_run(self, port, key, command, user="liveuser", timeout=120):
        seen.append(command)
        if command == run_e2e.SWITCH_GUEST_DIAGNOSTICS:
            return 0, "failed-unit.service"
        if command == run_e2e.DESKTOP_DIAG:
            return 0, "desktop-facts"
        if command == run_e2e.LOGIN_DIAGNOSTICS:
            return 0, "login-facts"
        return inner(self, port, key, command, user, timeout)

    monkeypatch.setattr(SwitchGuest, "ssh_run", ssh_run)
    _, code, record = run_stage_7(monkeypatch, tmp_path, lambda _boot, _up: "")
    assert code == 1 and record["status"] == "fail"
    assert record["blank-diagnosis"] == "desktop-facts"
    assert record["login-diagnostics"] == "login-facts"
    assert record["guest"] == "failed-unit.service"
    for fact in ("bootc status --format=json", "systemctl --failed --no-legend", "journalctl -b"):
        assert fact in run_e2e.SWITCH_GUEST_DIAGNOSTICS


def test_switch_guest_diagnostics_keep_every_section_when_journals_are_large(tmp_path):
    stubs = tmp_path / "bin"
    stubs.mkdir()
    (stubs / "bootc").write_text('#!/bin/sh\necho \'{"status": "deployed"}\'\n')
    (stubs / "systemctl").write_text("#!/bin/sh\necho broken.service\n")
    (stubs / "journalctl").write_text("#!/bin/sh\nyes 'journal line of no interest' | head -n 5000\n")
    for stub in stubs.iterdir():
        stub.chmod(0o755)
    out = subprocess.run(
        ["sh", "-c", run_e2e.SWITCH_GUEST_DIAGNOSTICS], text=True, capture_output=True,
        env={"PATH": f"{stubs}:/usr/bin:/bin"}, check=True).stdout
    for fact in ("--- bootc status", '"status": "deployed"', "--- failed units",
                 "broken.service", "--- boot journal", "--- display manager journal"):
        assert fact in out
    assert out.count("journal line of no interest") > 100 and len(out) < 14000


@pytest.mark.parametrize("fault", [
    subprocess.TimeoutExpired("ssh", 1), subprocess.SubprocessError("x"), OSError("no ssh")])
def test_stage_7_failure_survives_an_unreachable_guest(monkeypatch, tmp_path, fault):
    inner = SwitchGuest.ssh_run

    def ssh_run(self, port, key, command, user="liveuser", timeout=120):
        if self.boot >= 1 and user == "root" and command != "systemctl reboot" and "loginctl" not in command \
                and not command.startswith(("cat /proc", "bootc status")):
            raise fault
        return inner(self, port, key, command, user, timeout)

    monkeypatch.setattr(SwitchGuest, "ssh_run", ssh_run)
    _, code, record = run_stage_7(monkeypatch, tmp_path, lambda _boot, _up: "")
    assert code == 1 and record["status"] == "fail"
    assert record["guest"].startswith("no answer")
    assert "blank-diagnosis" not in record


FAULTS = [subprocess.TimeoutExpired("ssh", 1), subprocess.SubprocessError("x"), OSError("no ssh")]


@pytest.mark.parametrize("fault", FAULTS)
def test_guest_diagnostic_helpers_report_no_answer_instead_of_raising(monkeypatch, fault):
    def ssh_run(*_args, **_kwargs):
        raise fault

    monkeypatch.setattr(run_e2e, "ssh_run", ssh_run)
    args = types.SimpleNamespace(ssh_port=1, ssh_key="k")
    assert run_e2e.desktop_diagnosis(args) == "no answer"
    assert run_e2e.login_diagnostics(args).startswith("no answer")
    assert run_e2e.login_summary(args, {}).startswith("no answer")
    assert run_e2e.account_state(args).endswith("could not be checked")


@pytest.mark.parametrize("fault", FAULTS)
def test_stage_7_failure_survives_diagnostics_that_fail_after_ssh_answers(monkeypatch, tmp_path, fault):
    inner = SwitchGuest.ssh_run

    def ssh_run(self, port, key, command, user="liveuser", timeout=120):
        if command in (run_e2e.DESKTOP_DIAG, run_e2e.LOGIN_DIAGNOSTICS, run_e2e.SWITCH_GUEST_DIAGNOSTICS):
            raise fault
        return inner(self, port, key, command, user, timeout)

    monkeypatch.setattr(SwitchGuest, "ssh_run", ssh_run)
    _, code, record = run_stage_7(monkeypatch, tmp_path, lambda _boot, _up: "")
    assert code == 1 and record["status"] == "fail"
    assert record["blank-diagnosis"] == "no answer"
    assert record["login-diagnostics"].startswith("no answer")
    assert record["guest"].startswith("no answer")


def test_stage_7_accepts_a_session_that_the_image_logged_in(monkeypatch, tmp_path):
    _, code, record = run_stage_7(monkeypatch, tmp_path, lambda _boot, _up: SwitchGuest.IMAGE_USER)
    assert code == 0 and record["status"] == "pass"
    assert [(w["ready"], w["greeter"]) for w in record["greeter-wait"]] == [(True, False)] * 2


@pytest.mark.parametrize("cell,listing,runs", [
    ("yellowfin:gnome", None, True),
    ("yellowfin:kde", None, False),
    ("yellowfin:gnome", "", False),  # no desktop
])
def test_the_visual_receipt_follows_the_first_run_picture(monkeypatch, tmp_path, cell, listing, runs):
    """#4103: yellowfin:gnome only, on a desktop, before stage 7 reboots."""
    if listing is not None:
        monkeypatch.setattr(SwitchGuest, "TESTER", listing)
    calls = []

    def first_run(*_args):
        calls.append("first-run")
        return {}

    def record(*args, **kwargs):
        # args[2] is root(): boot-0 is the first boot, before stage 7 restarts.
        boot_id = args[2]("cat /proc/sys/kernel/random/boot_id")[1]
        # The greeter capture restarts the guest, so it needs both hooks.
        assert callable(kwargs["unlock"]) and callable(kwargs["greeter_wait"])
        calls.append(("receipt", args[0], args[1], kwargs["booted"], boot_id))
        return {"outcome": "not-run"}

    monkeypatch.setattr(run_e2e, "first_run_picture", first_run)
    monkeypatch.setattr(run_e2e.visual_receipt, "record", record)
    monkeypatch.setattr(run_e2e, "missing_shell", lambda *_a: [])
    monkeypatch.setattr(run_e2e, "picture_verdict", lambda *_a: (True, {}))
    run_stage_7(monkeypatch, tmp_path, lambda _boot, _up: SwitchGuest.GREETER, cell=cell)
    stages = json.loads((tmp_path / "usb-stages.json").read_text())["stages"]
    desktop = next(s for s in stages if s["id"] == "desktop-status")
    assert ("visual-receipt" in desktop) is runs
    receipts = [c for c in calls if c[0] == "receipt"]
    if not runs:
        assert receipts == []
        return
    assert receipts == [("receipt", cell, "usb", SwitchGuest.BASELINE, "boot-0")]
    assert calls.index("first-run") < calls.index(receipts[0])


class TpmSwitchGuest(SwitchGuest):
    """The TPM does not open the disk on the boot after `bootc switch`."""

    def __init__(self, seat):
        super().__init__(seat)
        self.locked, self.typed = False, []

    def ssh_run(self, port, key, command, user="liveuser", timeout=120):
        if command.startswith("cat /proc/sys/kernel/random/boot_id") and self.locked:
            return 1, ""
        if command == "systemctl reboot":
            self.locked = self.boot == 0
        return super().ssh_run(port, key, command, user, timeout)

    def type_line(self, text):
        self.typed.append(text)
        self.locked = False


def test_a_disk_prompt_on_the_greeter_restart_leaves_stage_7_its_key(monkeypatch, tmp_path):
    """#4103: the restart of the visual receipt has its own recovery-key state."""
    clock = []

    def record(*_args, **kwargs):
        unlock = kwargs["unlock"]
        assert not unlock()  # inside the grace of the TPM
        clock[0].sleep(run_e2e.TPM_GRACE)
        assert unlock()  # the prompt: the key is typed
        return {"outcome": "not-run"}

    def guest_type(seat):
        clock.append(TpmSwitchGuest(seat))
        return clock[0]

    monkeypatch.setattr(run_e2e.visual_receipt, "record", record)
    monkeypatch.setattr(run_e2e, "disk_prompt_on_screen", lambda *_a: True)
    monkeypatch.setattr(run_e2e, "recovery_key_opens_the_disk", lambda _args: None)
    monkeypatch.setattr(run_e2e, "missing_shell", lambda *_a: [])
    monkeypatch.setattr(run_e2e, "picture_verdict", lambda *_a: (True, {}))
    guest, code, switch = run_stage_7(
        monkeypatch, tmp_path, lambda _boot, _up: SwitchGuest.GREETER, cell="yellowfin:gnome",
        guest_type=guest_type, tpm=True, recovery_key="the-key")
    assert guest.typed == ["the-key", "the-key"]
    assert code == 0 and switch["status"] == "pass"
    assert switch["disk-passphrase-asked"] is True
    stages = json.loads((tmp_path / "usb-stages.json").read_text())["stages"]
    desktop = next(s for s in stages if s["id"] == "desktop-status")
    assert desktop["visual-receipt"]["disk-passphrase-asked"] is True
    warnings = evidence_checks.judge("yellowfin:gnome", stages, known=[])["warnings"]
    assert any(w.startswith("desktop-status:") and "passphrase" in w for w in warnings)


# ohio:tuna, run 50838111534: GDM took the seat after the login (#6047).
GREETER_OVER_DESKTOP = (
    " 45  1000 tester      seat0 3496 user          tty2 no -\n"
    "c44 60579 gdm-greeter seat0 4964 greeter       tty1 no -\n"
)
# albacore:tuna: the first-boot setup's greeter session stays listed behind the desktop.
DESKTOP_OVER_GREETER = (
    "c1 979 gnome-initial-setup seat0 1200 greeter tty1 no -\n"
    "4 1000 tester seat0 2000 user tty2 no -\n"
)


@pytest.mark.parametrize("listing,passes", [(GREETER_OVER_DESKTOP, False), (DESKTOP_OVER_GREETER, True)])
def test_stage_6_fails_when_a_greeter_started_after_the_user_session(monkeypatch, tmp_path, listing, passes):
    monkeypatch.setattr(SwitchGuest, "TESTER", listing)
    _, _, switch = run_stage_7(monkeypatch, tmp_path, lambda _boot, _up: SwitchGuest.GREETER)
    stages = json.loads((tmp_path / "usb-stages.json").read_text())["stages"]
    desktop = next(s for s in stages if s["id"] == "desktop-status")
    assert desktop["status"] == ("pass" if passes else "fail")
    assert switch["status"] == ("pass" if passes else "fail")
    assert ("login screen is on the display" in desktop.get("error", "")) is not passes


def _panel_screen(top_row):
    """A screenshot: 32 rows made by `top_row`, a busy wallpaper below."""
    w, h = run_e2e.SCREEN_W, run_e2e.SCREEN_H
    wallpaper = bytes(c for x in range(w) for c in (x % 251, (x * 7) % 241, 90))
    return top_row(wallpaper) * 32 + wallpaper * (h - 32)


@pytest.mark.parametrize("pixels,want", [
    # yellowfin:cosmic of run 50838111534: a solid bar with a clock on it.
    (_panel_screen(lambda _w: b"\x1b" * (run_e2e.SCREEN_W - 100) * 3 + b"\xff" * 300), True),
    # sailfin:cosmic of the same run: the wallpaper reaches the top edge.
    (_panel_screen(lambda wallpaper: wallpaper), False),
    (b"short", None),
])
def test_a_cosmic_picture_needs_its_panel(monkeypatch, pixels, want):
    monkeypatch.setattr(ocr_fallback, "raw_rgb", lambda _png: pixels)
    assert run_e2e.cosmic_panel("x.png") is want
    for flavor in run_e2e.COSMIC_FLAVORS:
        ok, evidence = run_e2e.picture_verdict(flavor, "x.png")
        # A check that cannot run never fails the cell.
        assert (ok, evidence["cosmic-panel-on-screen"]) == (want is not False, want)


def test_a_cosmic_picture_that_cannot_be_decoded_is_not_judged(monkeypatch):
    def missing(_png):
        raise FileNotFoundError("ffmpeg")

    monkeypatch.setattr(ocr_fallback, "raw_rgb", missing)
    assert run_e2e.cosmic_panel("x.png") is None


def _first_run(monkeypatch, flavor, root=None):
    calls = []
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    monkeypatch.setattr(run_e2e, "blank", lambda _p: False)

    def guest(command, timeout=120):
        calls.append(("guest", command))
        return 0, "plasma-welcome killed (pid 7)\n"

    def shot(name):
        calls.append(("shot", name))
        return "x.png"

    qmp = types.SimpleNamespace(send_keys=lambda *keys: calls.append(("keys", keys)))
    return run_e2e.first_run_picture(flavor, shot, qmp, root or guest), calls


@pytest.mark.parametrize("flavor,escape", [
    ("gnome", True), ("tuna", True), ("niri", True), ("kde", False), ("cosmic", False), ("xfce", False),
])
def test_first_run_windows_are_closed_before_the_desktop_picture(monkeypatch, flavor, escape):
    note, calls = _first_run(monkeypatch, flavor)
    assert [kind for kind, _ in calls] == ["guest", *(["keys"] if escape else []), "shot"]
    assert calls[-1] == ("shot", "6-desktop")
    assert "killed" in note["note"]
    assert f"pkill -e -u {run_e2e.E2E_USER} -f " in calls[0][1]


@pytest.mark.parametrize("process,closed", [
    ("/usr/bin/gnome-tour", True),
    ("/usr/libexec/gnome-initial-setup --existing-user", True),
    ("plasma-welcome", True),
    ("/usr/bin/cosmic-initial-setup", True),
    ("/usr/libexec/gnome-initial-setup-copy-worker", False),
    ("cosmic-panel", False),
    # The shell that runs the pkill holds the pattern itself.
    (f"bash -c pkill -f '{run_e2e.FIRST_RUN_PROCESSES}'", False),
])
def test_only_first_run_processes_are_closed(process, closed):
    assert bool(re.search(run_e2e.FIRST_RUN_PROCESSES, process)) is closed


def test_a_failed_close_is_a_note_and_nothing_more(monkeypatch):
    def broken(_command, timeout=120):
        raise OSError("ssh is gone")

    note, _ = _first_run(monkeypatch, "kde", broken)
    assert "ssh is gone" in note["note"]


def test_the_old_shell_picture_import_path_still_resolves():
    # shell_picture.py moved into guest_checks.py (tunaOS#5052); `import shell_picture`
    # keeps working and hands out the very same objects.
    shell_picture = load("shell_picture")
    old = [
        "SCREEN_W", "MIN_DOCK_LAUNCHERS", "DOCK_BAND_TOP", "PANEL_ROWS", "PANEL_SHARE",
        "_panel", "_icon", "_runs", "dock_icon_count", "top_bar_clock", "cosmic_panel",
    ]
    for name in old:
        assert getattr(shell_picture, name) == getattr(guest_checks, name), name
    assert run_e2e.cosmic_panel is shell_picture.cosmic_panel


def test_stage_7_names_what_stage_6_missed_when_a_user_session_ran(monkeypatch, tmp_path):
    """Run 51954301733 (bonito-rawhide:cosmic): tester was on seat0, and stage 7
    still said "stage 6 found no user session"."""
    monkeypatch.setattr(run_e2e, "picture_verdict", lambda *_a: (False, {"cosmic-panel-on-screen": False}))
    _, _, record = run_stage_7(monkeypatch, tmp_path, lambda _boot, _up: SwitchGuest.GREETER)
    assert record["status"] == "fail"
    assert "no user session" not in record["error"]
    assert "COSMIC panel" in record["error"]


# --- the arm64 lane, --arch arm64 (tunaOS#6221) ------------------------------


def _arm64_cmd(tmp_path, boot, **kwargs):
    kwargs.setdefault("kvm", False)
    return run_e2e.build_qemu_cmd(
        "m.iso", "t.qcow2", tmp_path, 2222, boot, "/code.fd",
        ovmf_vars=tmp_path / "vars.fd", arch="arm64", **kwargs,
    )


def test_arm64_qemu_cmd_boots_the_virt_machine_under_tcg(tmp_path):
    cmd = _arm64_cmd(tmp_path, "usb", tpm_sock="/tmp/tpm.sock")
    flat = " ".join(cmd)
    assert cmd[0] == "qemu-system-aarch64"
    assert cmd[cmd.index("-machine") + 1] == "virt"
    # `max` under TCG offers FEAT_MOPS, which QEMU 8.2.2 emulates wrongly (#2989).
    assert cmd[cmd.index("-cpu") + 1] == "neoverse-n1" and cmd[cmd.index("-accel") + 1] == "tcg"
    assert "virtio-gpu-pci" in cmd and "-vga" not in cmd
    # `virt` has no PS/2 keyboard: without usb-kbd QMP send-key reaches nothing.
    assert cmd.index("qemu-xhci,id=xhci") < cmd.index("usb-kbd")
    assert "tpm-tis-device,tpmdev=tpm0" in cmd and "tpm-crb" not in flat
    assert "usb-storage,drive=usb,serial=MEDIUM,bootindex=0" in cmd
    assert f"if=pflash,format=raw,unit=1,file={tmp_path / 'vars.fd'}" in cmd


def test_arm64_cdrom_is_a_scsi_cd_and_the_installed_disk_boots_first(tmp_path):
    cd = _arm64_cmd(tmp_path, "cdrom")
    assert "-cdrom" not in cd
    assert "virtio-scsi-pci,id=scsi" in cd and "scsi-cd,drive=medium,bootindex=0" in cd
    disk = _arm64_cmd(tmp_path, "disk")
    assert "virtio-blk-pci,drive=target,serial=TARGET,bootindex=0" in disk
    assert "m.iso" not in " ".join(disk)


@pytest.mark.parametrize("flag", ["secure_boot", "virgl"])
def test_arm64_refuses_secure_boot_and_virgl(tmp_path, flag):
    with pytest.raises(ValueError, match="arm64"):
        _arm64_cmd(tmp_path, "usb", **{flag: True})
    with pytest.raises(SystemExit):
        run_e2e.main(["--arch", "arm64", "--dry-run", f"--{flag.replace('_', '-')}"])


def test_the_default_arch_is_amd64_and_its_command_is_unchanged(tmp_path):
    default = run_e2e.build_qemu_cmd("m.iso", "t.qcow2", tmp_path, 2222, "cdrom", "/code.fd", kvm=False)
    amd64 = run_e2e.build_qemu_cmd(
        "m.iso", "t.qcow2", tmp_path, 2222, "cdrom", "/code.fd", kvm=False, arch="amd64"
    )
    assert default == amd64
    assert default[0] == "qemu-system-x86_64" and "-cdrom" in default and "usb-kbd" not in default


@pytest.mark.parametrize(
    "argv,arch,code,stamp",
    [
        ([], "amd64", qemu_cmd.OVMF_FILES[False][0], 300),
        (["--arch", "arm64"], "arm64", "/usr/share/AAVMF/AAVMF_CODE.fd", 1800),
        (["--arch", "arm64", "--stamp-timeout", "60"], "arm64", "/usr/share/AAVMF/AAVMF_CODE.fd", 60),
    ],
)
def test_the_arch_flag_picks_firmware_and_waits(monkeypatch, argv, arch, code, stamp):
    seen = []
    monkeypatch.setattr(run_e2e, "run_cell", lambda args: seen.append(args) or 0)
    assert run_e2e.main([*argv, "--dry-run"]) == 0
    assert (seen[0].arch, seen[0].ovmf_code, seen[0].stamp_timeout) == (arch, code, stamp)


def test_arm64_guest_gets_ttys0_on_the_virt_serial_port():
    arm = " ".join(run_e2e.ssh_access_args("ssh-ed25519 AAAA t", arch="arm64"))
    amd = " ".join(run_e2e.ssh_access_args("ssh-ed25519 AAAA t"))
    decode = lambda flat: __import__("base64").b64decode(
        re.search(r"tmpfiles\.extra=([A-Za-z0-9+/=]+)", flat).group(1)
    ).decode()
    assert "L+ /dev/ttyS0 - - - - /dev/ttyAMA0\n" in decode(arm)
    assert "ttyAMA0" not in decode(amd)


def test_the_arm64_job_runs_the_seven_stages_and_publishes_nothing():
    doc, _ = _installer_workflow()
    job = doc["jobs"]["arm64-medium"]
    steps = {s.get("name"): s for s in job["steps"]}
    e2e = steps["End-to-end with screenshots"]["run"]
    for term in ("--arch arm64", '--cell "$CELL"', "--boot usb", "--no-kvm", "--tpm", "--filesystem ext4"):
        assert term in e2e
    assert steps["Upload evidence"]["with"]["name"] == "image-installer-marlin-gnome-arm64"
    assert steps["Upload evidence"]["if"] == "always()"
    assert steps["Show the evidence of a failed lane"]["if"] == "failure()"
    assert job["steps"][-1]["name"] == "Lane verdicts" and job["steps"][-1]["if"] == "always()"
    for package in ("qemu-system-arm", "qemu-efi-aarch64", "swtpm-tools", "tesseract-ocr"):
        assert package in steps["Prepare arm64 host"]["run"]
    assert job["timeout-minutes"] <= 360
    assert job["permissions"] == {"contents": "read"}


def test_the_events_monitor_is_added_only_when_asked(tmp_path):
    def cmd(**kwargs):
        return " ".join(run_e2e.build_qemu_cmd(
            "m.iso", "t.qcow2", tmp_path, 2222, "cdrom", "/code.fd", **kwargs))

    assert f"unix:{tmp_path}/qmp-events.sock,server=on,wait=off" in cmd(events=True)
    assert "qmp-events.sock" not in cmd()


@pytest.mark.parametrize("cell, wanted", [("yellowfin:gnome", True), ("yellowfin:kde", False)])
def test_only_the_receipt_cell_gets_the_events_monitor(tmp_path, monkeypatch, cell, wanted):
    seen = {}

    def no_qemu(*args, **kwargs):
        seen.update(kwargs)
        raise OSError("no QEMU in this test")

    monkeypatch.setattr(run_e2e, "build_qemu_cmd", no_qemu)
    monkeypatch.setattr(run_e2e, "finish", lambda *a, **k: 1)
    for name in ("target-usb.qcow2", "vars.fd", "id.pub"):
        (tmp_path / name).write_text("x")
    args = types.SimpleNamespace(
        work=str(tmp_path), tpm=False, ovmf_vars=str(tmp_path / "vars.fd"), medium="m.iso",
        ssh_port=2222, ssh_key=str(tmp_path / "id"), ovmf_code="/code.fd", offline=True,
        virgl=False, kvm=False, cell=cell)
    assert run_e2e.run_boot(args, "usb", tmp_path, tmp_path) == 1
    assert seen["events"] is wanted


@pytest.mark.parametrize("tpm", [False, True])
def test_stage_6_hands_the_receipt_a_boot_watch_that_sees_typing(tmp_path, monkeypatch, tpm):
    """Both unlock paths of the greeter restart must change what the watch calls typed()."""
    given = {}
    stubs = {
        "ssh_run": lambda *a, **k: (0, "app_id=installer"),
        "secure_boot_fault": lambda *a, **k: None,
        "blank": lambda *a, **k: False,
        "locale_state": lambda *a, **k: "",
        "flatpak_state": lambda *a, **k: "",
        "add_seed_record": lambda *a, **k: None,
        "middle_stages_atspi": lambda *a, **k: 0,
        "wait_installed_system": lambda *a, **k: (True, ""),
        "installer_made_account": lambda *a, **k: True,
        "installer_account_login": lambda *a, **k: {"id": "first-boot-setup", "status": "pass"},
        "apply_el10_cmdline_check": lambda args, result: result,
        "root_shell": lambda args: lambda command, timeout=120: (0, ""),
        "bootc_digest": lambda out: "sha256:" + "a" * 64,
        "mac_state": lambda *a, **k: {},
        "settled_shot": lambda *a, **k: (None, False),
        "recovery_key_opens_the_disk": lambda *a, **k: None,
        "unlock_verdict": lambda *a, **k: None,
        "login_screen": lambda *a, **k: False,
        "user_session": lambda *a, **k: True,
        "missing_shell": lambda *a, **k: [],
        "picture_verdict": lambda *a, **k: (True, {}),
        "first_run_picture": lambda *a, **k: [],
        "finish": lambda *a, **k: 0,
        "type_disk_passphrase": lambda *a, **k: True,
        "disk_prompt_on_screen": lambda *a, **k: True,
        "TPM_GRACE": 0,
    }
    for name, stub in stubs.items():
        monkeypatch.setattr(run_e2e, name, stub)
    typed = []
    monkeypatch.setattr(run_e2e.Qmp, "screendump", lambda self, ppm, png=True: ppm)
    monkeypatch.setattr(run_e2e.Qmp, "type_line", lambda self, text: typed.append(text))
    monkeypatch.setattr(run_e2e.visual_receipt, "record",
                        lambda *a, **k: given.update(k) or {"outcome": "not-run"})
    args = types.SimpleNamespace(
        work=str(tmp_path), virgl=False, tpm=tpm, recovery_key="key", cell="yellowfin:gnome",
        ssh_port=2222, ssh_key="id", btrfs_migrate=False, no_atspi=False, filesystem="ext4",
        medium="m.iso", baseline="", candidate="")
    run_e2e._run_stages(args, "usb", tmp_path, tmp_path, lambda: None, [], {})
    watch = given["watch"]
    assert watch.events_sock == tmp_path / "qmp-events.sock"
    assert Path(watch.grab(7)).name.startswith("usb-6-visual-splash-007.")
    before = watch.typed()
    given["unlock"]()
    assert watch.typed() != before
    assert typed == (["key"] if tpm else [])


def _rune_node(role, name, description="", states=("showing", "visible", "sensitive")):
    return {"role": role, "name": name, "description": description, "states": list(states), "path": "0.0"}


def test_our_rune_installer_is_read_by_its_headings():
    """Its welcome says the product "is installed on this computer", which
    classify_page reads as the done page."""
    from atspi_match import Page, classify_page, classify_rune

    welcome = [
        _rune_node("heading", "Welcome to Bluefin"),
        _rune_node("label", "A few questions, then Bluefin is installed on this computer."),
    ]
    assert classify_page(welcome) is Page.COMPLETE
    assert classify_rune(welcome) is Page.NEXT
    pages = {
        "Choose a disk": Page.DISK,
        "Erase the whole disk?": Page.INSTALL_CONFIRMATION,
        "Installing Bluefin": Page.PROGRESS,
        "Set a disk passphrase": Page.PASSPHRASE,
        "Save your recovery key": Page.RECOVERY_KEY,
        "Bluefin is installed": Page.COMPLETE,
        "Installation failed": Page.FAILURE,
    }
    for heading, page in pages.items():
        assert classify_rune([_rune_node("heading", heading)]) is page, heading


def test_the_rune_installer_goes_on_when_the_disk_is_chosen(monkeypatch):
    """Its row of the disk has no "checked" state, and "Next" is off without a
    disk (marlin:pantheon, run 53037585594)."""
    from atspi_match import Page

    monkeypatch.setattr(stage_walkers.time, "sleep", lambda _s: None)
    pressed = []

    class Driver:
        poll_interval = 0
        last_nodes = ()

        def poll(self, _app):
            if "Next" in pressed:
                return Page.PROGRESS
            on = ("showing", "sensitive")
            self.last_nodes = [
                _rune_node("application", "bootc-installer-pantheon", states=()),
                _rune_node("heading", "Choose a disk", states=on),
                _rune_node("list item", "Virtual disk, 64 GiB · VirtIO · /dev/vda", states=on),
                _rune_node("button", "Next", states=on if pressed else ("showing",)),
            ]
            return Page.DISK

        def press(self, _app, node):
            pressed.append(node["name"])

    monkeypatch.setattr(stage_walkers, "photograph_progress", lambda *_a: None)
    stage_walkers.walk_native(
        Driver(), "org.tunaos.InstallerPantheon", lambda _n: None, lambda *_a: True, lambda *_k: None, lambda _n: None)
    assert pressed == ["Virtual disk, 64 GiB · VirtIO · /dev/vda", "Next"]


def test_the_side_buttons_of_the_rune_installer_are_seen():
    """It reports Back and Next at the sides of the window as not showing."""
    from stage_walkers import shown_nodes

    side = _rune_node("push button", "Next", states=("visible", "sensitive"))
    scrolled = _rune_node("push button", "Akan", states=("visible", "sensitive"))
    app = _rune_node("application", "bootc-installer-gnome", states=())
    assert shown_nodes([app, side, scrolled]) == [side]
    assert shown_nodes([side, scrolled]) == []


def test_gnome_initial_setup_makes_the_account_after_our_rune_installer():
    import stage_walkers

    rune = stage_walkers.RUNE_APP_PREFIX + ".Rune"
    assert not stage_walkers.installer_made_account(rune, "bonito:gnome")
    assert not stage_walkers.installer_made_account("org.tunaos.InstallerPantheon", "marlin:pantheon")
    assert stage_walkers.installer_made_account("org.tunaos.InstallerXfce", "yellowfin:xfce")
    assert stage_walkers.installer_made_account(rune, "snapper:gnome")


def _ask_args(**more):
    return types.SimpleNamespace(ssh_port=2222, ssh_key="key", installer_account=True, **more)


def test_the_installer_asks_for_the_account_when_the_run_says_so(monkeypatch):
    # tunaOS#6510: the recipe of the image has no `user` step, so the test
    # starts the installer again with one, and waits for its new stamp.
    sent, stamps = [], iter([1, 0])

    def ssh_result(_port, _key, *remote, stdin=None, **_kw):
        sent.append((remote, stdin))
        return subprocess.CompletedProcess(remote, 0, "started again: x\n", "")

    monkeypatch.setattr(run_e2e, "ssh_result", ssh_result)
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (next(stamps), ""))
    monkeypatch.setattr(run_e2e.time, "sleep", lambda _s: None)
    rune = stage_walkers.RUNE_APP_PREFIX + ".Rune"
    assert run_e2e.ask_for_account(_ask_args(), rune) == ""
    assert sent == [(("python3 -",), run_e2e.ASK_FOR_ACCOUNT)]
    assert next(stamps, None) is None


def test_another_installer_is_not_started_again(monkeypatch):
    monkeypatch.setattr(run_e2e, "ssh_result", lambda *_a, **_k: pytest.fail("touched the guest"))
    assert "org.gnome.Setup" in run_e2e.ask_for_account(_ask_args(), "org.gnome.Setup")


def test_an_installer_that_does_not_start_again_is_an_error(monkeypatch):
    monkeypatch.setattr(
        run_e2e, "ssh_result", lambda *_a, **_k: subprocess.CompletedProcess([], 1, "", "no installer on Rune runs")
    )
    rune = stage_walkers.RUNE_APP_PREFIX + ".Rune"
    assert "no installer on Rune runs" in run_e2e.ask_for_account(_ask_args(), rune)


def test_the_guest_script_adds_the_account_step(tmp_path):
    """Run the guest script against a fake /etc, /run and systemctl."""
    recipe = tmp_path / "recipe.json"
    recipe.write_text(json.dumps({"imgref": "x", "steps": {"disk": {"template": "disk"}}}))
    (tmp_path / "tuna-installer-ready").touch()
    entry = tmp_path / "entry.desktop"
    entry.write_text("[Desktop Entry]\nName=Install to disk\nExec=/launcher  -- /installer\n")
    tools = tmp_path / "bin"
    tools.mkdir()
    # A child of the shell that the test leaves to init: it is gone once killed.
    pid = subprocess.run(
        ["sh", "-c", "WAYLAND_DISPLAY=wayland-0 sleep 60 >/dev/null 2>&1 & echo $!"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    for name, body in (("pgrep", f"echo {pid}"), ("systemd-run", f'printf "%s\\n" "$@" >{tmp_path}/call')):
        (tools / name).write_text(f"#!/bin/sh\n{body}\n")
        (tools / name).chmod(0o755)
    script = (
        run_e2e.ASK_FOR_ACCOUNT.replace("/etc/bootc-installer/recipe.json", str(recipe))
        .replace("/etc/xdg/autostart/org.tunaos.installer-live.desktop", str(entry))
        .replace('f"/run/user/{os.getuid()}"', repr(str(tmp_path)))
    )
    env = {**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"}
    done = subprocess.run([sys.executable, "-"], input=script, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    asks = json.loads((tmp_path / "installer-e2e-recipe.json").read_text())
    assert asks["steps"] == {"disk": {"template": "disk"}, "user": {"template": "user"}} and asks["imgref"] == "x"
    assert not (tmp_path / "tuna-installer-ready").exists()
    call = (tmp_path / "call").read_text().splitlines()
    assert "--setenv=WAYLAND_DISPLAY=wayland-0" in call
    assert f"--setenv=BOOTC_CUSTOM_RECIPE={tmp_path}/installer-e2e-recipe.json" in call
    assert call[-4:] == ["--", "/launcher", "--", "/installer"]


def test_the_workflow_wires_installer_account_and_never_publishes_it():
    triggers, job = _workflow()
    for event in ("workflow_dispatch", "workflow_call"):
        entry = triggers[event]["inputs"]["installer_account"]
        assert entry["type"] == "boolean" and entry["default"] is False
    terms = [t.strip() for t in job["env"]["PUBLISH"].strip("${} ").split("&&")]
    assert "!inputs.installer_account" in terms
    e2e = next(s for s in job["steps"] if s.get("name") == "End-to-end with screenshots")
    assert "inputs.installer_account" in e2e["env"]["INSTALLER_ACCOUNT"]
    assert "account=(--installer-account)" in e2e["run"] and '"${account[@]}"' in e2e["run"]


# The unlock prompt of an install with no TPM (tunaOS#5090).
def _installed_keymap(keymap="de", cmdline="rd.vconsole.keymap=de", image_conf="", files="de.map.gz"):
    return (
        "root=UUID=1\n--- locale handoff on the installed system\n"
        f"--- cmdline\n{cmdline}\n"
        f"--- /etc/vconsole.conf\nKEYMAP={keymap}\n"
        "--- initramfs keymap (tunaOS#5090: the disk unlock prompt reads it there)\n"
        "@@ initramfs /usr/lib/modules/6.1/initramfs.img\n"
        f"@@ vconsole.conf\n{image_conf}\n"
        f"@@ keymap files\n{files}\n"
        "--- localectl\n"
    )


def _unlock_keymap(installed, tpm=False, live=None, **live_boot):
    live = _localectl(keymap="de", layout="de") if live is None else live
    result = {"id": "desktop-status", "status": "pass", "installed-system": installed}
    evidence_checks.apply_unlock_keymap(result, {"locale-at-end": live, **live_boot}, tpm)
    return result


@pytest.mark.parametrize(
    "result",
    [
        _unlock_keymap(_installed_keymap()),
        _unlock_keymap(_installed_keymap(cmdline="", image_conf='KEYMAP="de"')),
        # A page that chose an XKB layout, with another name on the console.
        _unlock_keymap(
            _installed_keymap(keymap="uk\nXKBLAYOUT=gb", cmdline="vconsole.keymap=uk", files="uk.map.gz"),
            **{"keyboard-chosen": "gb"},
        ),
        # Nothing to carry: the US layout is what a prompt has with no setting.
        _unlock_keymap(_installed_keymap(keymap="us", cmdline="", files=""), live=_localectl(keymap="us")),
        _unlock_keymap(_installed_keymap(keymap="", cmdline="", files=""), live=_localectl()),
        _unlock_keymap("", live="no answer: timeout"),
        # A TPM opens the disk: no prompt.
        _unlock_keymap("", tpm=True),
    ],
)
def test_the_unlock_prompt_gets_the_chosen_layout(result):
    assert result["status"] == "pass"
    assert "error" not in result


@pytest.mark.parametrize(
    ("installed", "why"),
    [
        (_installed_keymap(keymap="us"), "vconsole.conf"),
        (_installed_keymap(cmdline=""), "initramfs"),
        (_installed_keymap(files=""), "initramfs"),
        (_installed_keymap(cmdline="rd.vconsole.keymap=us", image_conf="KEYMAP=de"), "initramfs"),
        ("no answer: timeout", "vconsole.conf"),
    ],
)
def test_a_layout_that_does_not_reach_the_unlock_prompt_fails(installed, why):
    result = _unlock_keymap(installed)
    assert result["status"] == "fail"
    assert why in result["error"]


def test_the_locale_state_probe_answers_what_the_unlock_check_reads(tmp_path):
    conf, cmdline, image = tmp_path / "vconsole.conf", tmp_path / "cmdline", tmp_path / "initramfs.img"
    conf.write_text('KEYMAP="de"\n')
    cmdline.write_text("quiet rd.vconsole.keymap=de\n")
    image.write_text("")
    # More keymap files than the listing of the record keeps.
    names = [f"a{n}" for n in range(30)] + ["de"]
    listing = "".join(f"-rw-r--r-- 1 root root 9 Jan 1 1970 usr/lib/kbd/keymaps/xkb/{n}.map.gz\\n" for n in names)
    (tmp_path / "lsinitrd").write_text(
        f"#!/bin/sh\nif [ \"$1\" = -f ]; then echo KEYMAP=de; else printf -- '{listing}'; fi\n"
    )
    (tmp_path / "lsinitrd").chmod(0o755)
    probe = (
        run_e2e.LOCALE_STATE.replace("/usr/lib/modules/*/initramfs.img /boot/initramfs-* /boot/initrd.img-*", str(image))
        .replace("/etc/vconsole.conf", str(conf))
        .replace("/proc/cmdline", str(cmdline))
    )
    env = dict(os.environ, PATH=f"{tmp_path}:{os.environ['PATH']}")
    out = subprocess.run(["bash", "-c", probe], env=env, capture_output=True, text=True, check=True).stdout
    # The record names the real path of the file.
    out = out.replace(str(conf), "/etc/vconsole.conf")
    assert "@@ keymap files\nde.map.gz\n" in out
    assert evidence_checks.unlock_keymap_fault(_localectl(keymap="de"), out) is None


# The French keyboard lane (tunaOS#5090).
def _keyboard_args(**more):
    return types.SimpleNamespace(keyboard="fr", ssh_port=1, ssh_key="k", **more)


# What the US positions give under a French layout, for the characters used here.
_FR_READS = {"q": "a", "a": "q", "z": "w", "w": "z", "semicolon": "m", "6": "-"}


def _read_as_french(keys):
    out = ""
    for key in keys:
        if isinstance(key, tuple):
            assert key[0] == "shift"
            out += key[1] if key[1].isdigit() else _FR_READS.get(key[1], key[1]).upper()
        else:
            assert not key.isdigit() or key == "6", "an unshifted digit key is no digit in French"
            out += _FR_READS.get(key, key)
    return out


@pytest.mark.parametrize("text", [guest_checks.E2E_PASSWORD, guest_checks.E2E_USER, "cbde-mqaz-WAQM-0123456789"])
def test_french_keys_give_the_guest_the_exact_text(text):
    assert _read_as_french(run_e2e.layout_keys(text, "fr")) == text
    # Without --keyboard the keys are the ones the harness always sent.
    assert run_e2e.layout_keys(text) == list(text)


def test_a_character_with_no_french_key_is_an_error():
    with pytest.raises(driver_mod.DriverError):
        run_e2e.layout_keys("a{", "fr")


class _Keys:
    def __init__(self):
        self.sent = []

    def send_keys(self, *keys):
        self.sent.extend(keys)

    def type_line(self, text):
        self.sent.append(f"line:{text}")


def test_the_disk_prompt_is_photographed_and_typed_in_french(monkeypatch):
    monkeypatch.setattr(run_e2e, "disk_prompt_on_screen", lambda *_a: True)
    qmp, shots = _Keys(), []

    def shot(name):
        shots.append((name, len(qmp.sent)))

    assert run_e2e.type_disk_passphrase(qmp, "p.ppm", "fr", shot)
    assert _read_as_french(qmp.sent[:-1]) == guest_checks.E2E_PASSWORD and qmp.sent[-1] == "ret"
    # One picture of the empty prompt, one of the typed prompt before Return.
    assert [count for _, count in shots] == [0, len(qmp.sent) - 1]
    plain = _Keys()
    assert run_e2e.type_disk_passphrase(plain, "p.ppm")
    assert plain.sent == [*guest_checks.E2E_PASSWORD, "ret"]


def test_the_recovery_key_is_typed_in_french(monkeypatch):
    monkeypatch.setattr(run_e2e, "disk_prompt_on_screen", lambda *_a: True)
    french, plain = _Keys(), _Keys()
    assert run_e2e.TpmFallback(["cbde-qwam"], 0, "fr").step(french, "p.ppm", 10_000)
    assert _read_as_french(french.sent[:-1]) == "cbde-qwam" and french.sent[-1] == "ret"
    assert run_e2e.TpmFallback(["cbde-qwam"], 0).step(plain, "p.ppm", 10_000)
    assert plain.sent == ["line:cbde-qwam"]


@pytest.mark.parametrize("x11, french", [("fr", True), ("us", False)])
def test_the_greeter_gets_the_layout_of_the_installed_system(monkeypatch, x11, french):
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (0, f"  X11 Layout: {x11}\n"))
    assert run_e2e.greeter_layout(_keyboard_args(), run_e2e.ssh_run, non_x_greeter=True) == ("fr" if french else None)


def _greeter_answers(x_server):
    """ssh_run whose localectl says fr and whose greeter X server says X_SERVER."""

    def ssh(_port, _key, command, **_kw):
        if "setxkbmap" in command:
            return x_server
        return 0, "  X11 Layout: fr\n"

    return ssh


@pytest.mark.parametrize(
    "x_server, french",
    [
        ((0, "rules:      evdev\nlayout:     us\n"), False),
        ((0, "rules:      evdev\nlayout:     fr\n"), True),
        ((1, "setxkbmap: cannot open display"), True),
    ],
)
def test_the_greeter_is_typed_with_what_its_x_server_has(x_server, french):
    # localectl reports the configured layout; the running LightDM X server may still have US
    # (tunaOS#5090, run 53313424906: fr typed, "Your password is incorrect").
    got = run_e2e.greeter_layout(_keyboard_args(), _greeter_answers(x_server), non_x_greeter=x_server[0] != 0)
    assert got == ("fr" if french else None)


def test_a_lightdm_greeter_whose_x_server_is_not_queried_types_nothing():
    failed = _greeter_answers((1, "setxkbmap: cannot open display"))
    with pytest.raises(driver_mod.DriverError, match="did not report its layout"):
        run_e2e.greeter_layout(_keyboard_args(), failed)


def test_an_unknown_greeter_layout_is_recorded_at_stage_5_not_raised(monkeypatch):
    qmp = _Keys()
    monkeypatch.setattr(run_e2e, "ssh_run", _greeter_answers((1, "setxkbmap: cannot open display")))
    run_e2e.log_in_at_greeter(_keyboard_args(), lambda *_a, **_k: None, qmp, None, False)
    assert qmp.sent == []


@pytest.mark.parametrize(
    "probe, non_x",
    [
        ("active\n", True),
        ("inactive\n--- processes\nregreet\n--- lightdm.conf\n", True),
        ("inactive\n--- processes\nlightdm\n--- lightdm.conf\n", False),
    ],
)
def test_only_gdm_and_regreet_are_known_not_to_be_x_greeters(probe, non_x):
    assert run_e2e.greeter_is_not_x(probe) is non_x


@pytest.mark.parametrize("x_server", [(0, "layout:     de\n")])
def test_the_greeter_in_an_unsupported_layout_types_nothing(x_server):
    with pytest.raises(driver_mod.DriverError, match="not typing the password"):
        run_e2e.greeter_layout(_keyboard_args(), _greeter_answers(x_server))


def test_localectl_in_an_unsupported_layout_types_nothing(monkeypatch):
    monkeypatch.setattr(run_e2e, "ssh_run", lambda *_a, **_k: (0, "  X11 Layout: de\n"))
    with pytest.raises(driver_mod.DriverError, match="not typing the password"):
        run_e2e.greeter_layout(_keyboard_args(), run_e2e.ssh_run, non_x_greeter=True)


def _localectl_answer(vc="fr", x11="fr"):
    return lambda *_a, **_k: (0, f"   VC Keymap: {vc}\n  X11 Layout: {x11}\n")


def test_the_live_session_gets_the_layout_and_a_new_installer():
    restarts = []
    assert run_e2e.set_live_keyboard(_keyboard_args(), _localectl_answer(), lambda: restarts.append(1) or "") is None
    assert restarts == [1]


@pytest.mark.parametrize("vc, x11", [("us", "fr"), ("fr", "us"), ("", "")])
def test_a_layout_that_localectl_does_not_report_fails(vc, x11):
    error = run_e2e.set_live_keyboard(_keyboard_args(), _localectl_answer(vc, x11), lambda: pytest.fail("restarted"))
    assert "localectl does not report the keyboard fr" in error


@pytest.mark.parametrize("answer", ["wayland\n", "layout:     fr\n", ""])
def test_the_live_pages_type_nothing_into_an_unknown_layout(answer):
    qmp = _Keys()
    send = run_e2e.live_keys(_keyboard_args(), lambda *_a, **_k: (0, answer), qmp.send_keys)
    send("tab", "ret")
    with pytest.raises(driver_mod.DriverError, match="unknown string"):
        send(*guest_checks.E2E_PASSWORD)
    assert qmp.sent == ["tab", "ret"]


def test_the_live_pages_type_while_the_x_server_has_us():
    qmp = _Keys()
    run_e2e.live_keys(_keyboard_args(), lambda *_a, **_k: (0, "layout:     us\n"), qmp.send_keys)("a", "b")
    assert qmp.sent == ["a", "b"]
    off = types.SimpleNamespace(keyboard=None)
    assert run_e2e.live_keys(off, None, qmp.send_keys) == qmp.send_keys


def test_the_keyboard_restart_keeps_the_recipe_of_the_image():
    assert "BOOTC_CUSTOM_RECIPE" not in run_e2e.RESTART_INSTALLER
    compile(run_e2e.RESTART_INSTALLER, "restart", "exec")


def test_keyboard_is_off_by_default_and_needs_the_installer_pages(monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(run_e2e, "run_cell", lambda args: seen.append(args.keyboard) or 0)
    assert run_e2e.main(["--dry-run"]) == 0
    assert run_e2e.main(["--dry-run", "--keyboard", "fr"]) == 0
    assert seen == [None, "fr"]
    for bad in (["--keyboard", "de"], ["--keyboard", "fr", "--no-atspi"]):
        with pytest.raises(SystemExit):
            run_e2e.main(["--dry-run", *bad])


def test_the_workflow_wires_keyboard_and_never_publishes_it():
    triggers, job = _workflow()
    assert triggers["workflow_dispatch"]["inputs"]["keyboard"]["options"] == ["none", "fr"]
    for event in ("workflow_dispatch", "workflow_call"):
        assert triggers[event]["inputs"]["keyboard"]["default"] == "none"
    terms = [t.strip() for t in job["env"]["PUBLISH"].strip("${} ").split("&&")]
    assert "(inputs.keyboard || 'none') == 'none'" in terms
    e2e = next(s for s in job["steps"] if s.get("name") == "End-to-end with screenshots")
    assert "inputs.keyboard" in e2e["env"]["KEYBOARD"]
    assert 'keyboard=(--keyboard "$KEYBOARD")' in e2e["run"] and '"${keyboard[@]}"' in e2e["run"]


def test_run_e2e_loads_when_the_caller_did_not_load_keyboard_lane():
    """Other test files load run_e2e by path, with a fixed list of siblings."""
    code = (
        "import importlib.util, sys\n"
        "def load(name):\n"
        "    spec = importlib.util.spec_from_file_location(name, f'{sys.argv[1]}/{name}.py')\n"
        "    sys.modules[name] = module = importlib.util.module_from_spec(spec)\n"
        "    spec.loader.exec_module(module)\n"
        "for name in ('atspi_match', 'qmp_input', 'tree_dump', 'stages', 'ocr_fallback', 'driver',\n"
        "             'qmp_client', 'proposed_hostname', 'evidence_checks', 'qemu_cmd',\n"
        "             'guest_checks', 'stage_walkers', 'run_e2e'):\n"
        "    load(name)\n"
    )
    done = subprocess.run([sys.executable, "-I", "-c", code, str(E2E)], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
