"""The third-party tool lanes of the hybrid medium, offline (tunaOS#5908).

Falsification: accept a written disk with no GPT or no ESP, name the Ventoy
image so that both lanes boot the same mode, pass a boot where a PARTUUID of
the medium is missing, or let one failed lane hide the others, and this module
fails. It also fails when a lane stops calling the check: the GPT check after a
write, the Ventoy files on the disk, the USB boot, or the OCR verdict.
"""

import contextlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
E2E = ROOT / "scripts/installer-e2e"
ESP = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
LINUX = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"


def load():
    sys.path.insert(0, str(E2E))
    spec = importlib.util.spec_from_file_location("third_party", E2E / "third_party.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


third_party = load()


def table(label="gpt", types=(ESP, LINUX)):
    partitions = [
        {"node": f"x{i}", "type": kind, "uuid": f"AAAAAAAA-0000-0000-0000-00000000000{i}"}
        for i, kind in enumerate(types, 1)
    ]
    return json.dumps({"partitiontable": {"label": label, "partitions": partitions}})


def test_a_gpt_with_an_esp_is_accepted():
    assert third_party.table_problem(table()) is None


@pytest.mark.parametrize(
    ("text", "word"),
    [
        (table(label="dos"), "gpt"),
        (table(types=(LINUX,)), "EFI System"),
        ("", "sfdisk"),
        ('{"other": 1}', "sfdisk"),
    ],
)
def test_a_broken_table_is_refused(text, word):
    assert word in third_party.table_problem(text)


def test_partuuids_are_the_lower_case_names_udev_uses():
    assert third_party.partuuids(table()) == [
        "aaaaaaaa-0000-0000-0000-000000000001",
        "aaaaaaaa-0000-0000-0000-000000000002",
    ]


def test_the_probe_prints_exactly_the_missing_partuuids(tmp_path):
    import subprocess

    (tmp_path / "here").touch()
    probe = third_party.partuuid_probe(["here", "gone"], by_partuuid=str(tmp_path))
    out = subprocess.run(["sh", "-c", probe], capture_output=True, text=True, check=True)
    assert out.stdout.split() == ["gone"]


def test_a_probe_of_no_partuuid_is_refused():
    with pytest.raises(ValueError):
        third_party.partuuid_probe([])


def test_each_ventoy_lane_selects_its_mode_by_file_name():
    iso = third_party.ventoy_image_name("ventoy-iso")
    grub2 = third_party.ventoy_image_name("ventoy-grub2")
    # Ventoy starts GRUB2 mode for a name that ends in _vtgrub2 before the
    # extension (ventoy_check_mode_by_name), with no key press.
    assert grub2.endswith("_vtgrub2.iso")
    assert "_vt" not in iso and iso.endswith(".iso")
    control = {k: v for item in third_party.ventoy_config(grub2)["control"] for k, v in item.items()}
    assert control["VTOY_DEFAULT_IMAGE"] == f"/{grub2}"
    assert int(control["VTOY_MENU_TIMEOUT"]) > 0
    # The second menu would wait for a person.
    assert control["VTOY_SECONDARY_BOOT_MENU"] == "0"


def test_the_writers_write_the_medium_to_the_given_device(tmp_path):
    bmaptool = third_party.writer_command("bmaptool", "m.iso", "/dev/loop7", "m.bmap", "caligula")
    assert bmaptool == ["bmaptool", "copy", "--bmap", "m.bmap", "m.iso", "/dev/loop7"]
    caligula = third_party.writer_command("caligula", "m.iso", "/dev/loop7", "m.bmap", "/t/caligula")
    assert caligula[:3] == ["/t/caligula", "burn", "m.iso"]
    assert caligula[caligula.index("-o") + 1] == "/dev/loop7"
    assert caligula[caligula.index("--interactive") + 1] == "never"
    with pytest.raises(ValueError):
        third_party.writer_command("etcher", "m.iso", "/dev/loop7", "m.bmap", "caligula")


def test_a_download_with_the_wrong_checksum_is_removed(tmp_path):
    source = tmp_path / "source"
    source.write_bytes(b"not the release")
    dest = tmp_path / "dest"
    with pytest.raises(RuntimeError, match="sha256"):
        third_party.fetch(source.as_uri(), "0" * 64, dest)
    assert not dest.exists()


def args(tmp_path, **extra):
    medium = tmp_path / "medium.iso"
    medium.write_bytes(b"\0" * 4096)
    values = ["--medium", str(medium), "--work", str(tmp_path / "work")]
    for key, value in extra.items():
        values += [f"--{key}", value]
    return values


def test_one_failed_lane_does_not_hide_the_others(tmp_path, monkeypatch):
    ran = []

    def lane(opts, name, uuids):
        # Each lane gets the PARTUUIDs of the medium, not of its own disk.
        assert uuids == third_party.partuuids(table())
        ran.append(name)
        if name == "ventoy-grub2":
            raise third_party.DriverError("guest sshd never answered")
        return {"status": "pass"}

    monkeypatch.setattr(third_party, "run_lane", lane)
    monkeypatch.setattr(third_party, "medium_table", lambda medium: table())
    assert third_party.main(args(tmp_path)) == 1
    assert ran == list(third_party.LANES)
    results = json.loads((tmp_path / "work/evidence/third-party.json").read_text())
    assert results["lanes"]["ventoy-grub2"] == {"status": "fail", "error": "guest sshd never answered"}
    assert results["lanes"]["caligula"]["status"] == "pass"


def test_all_writer_lanes_passing_exits_zero(tmp_path, monkeypatch):
    monkeypatch.setattr(third_party, "run_lane", lambda *a: {"status": "pass"})
    monkeypatch.setattr(third_party, "medium_table", lambda medium: table())
    assert third_party.main([*args(tmp_path), "--lane", "bmaptool", "--lane", "caligula"]) == 0


def test_a_medium_with_no_gpt_stops_before_any_lane(tmp_path, monkeypatch):
    monkeypatch.setattr(third_party, "run_lane", lambda *a: pytest.fail("a lane ran"))
    monkeypatch.setattr(third_party, "medium_table", lambda medium: table(label="dos"))
    assert third_party.main(args(tmp_path)) == 1


class Guest:
    """The guest answers of one boot: SSH, the stamp, the screen, the PARTUUIDs."""

    def __init__(self, stamp=0, missing="", blank=False, window=True):
        self.stamp, self.missing, self.blank, self.window = stamp, missing, blank, window

    def ssh_run(self, port, key, command, **kwargs):
        if "tuna-installer-ready" in command:
            return self.stamp, "app_id=x\n"
        return 0, self.missing


@pytest.mark.parametrize(
    ("guest", "status", "word"),
    [
        (Guest(), "pass", ""),
        (Guest(stamp=1), "fail", "installer page"),
        (Guest(blank=True), "fail", "screen"),
        (Guest(missing="dead-beef\n"), "fail", "dead-beef"),
        # A desktop with no installer window (bmaptool, run 51691625326).
        (Guest(window=False), "fail", "no installer window"),
    ],
)
def test_the_verdict_of_a_boot(guest, status, word):
    record = third_party.check_guest(
        guest.ssh_run, 2222, "key", ["dead-beef"], lambda: "shot.png",
        lambda png: guest.blank, lambda png: guest.window, stamp_timeout=0, pause=0,
    )
    assert record["status"] == status
    assert word in record.get("error", "")


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("welcome\nsearch languages\n", True),
        # The title is a carousel over 8 languages, 8 s each; the placeholder
        # stays. The cursor in the focused box turns its S into an f (tesseract
        # 5.5.5 on the caligula picture of run 51691625326).
        ("willkommen\nq fearch languages\n", True),
        ("bienvenue\nq search languages\n", True),
        ("welcome\n", True),
        ("fri dec 25 1:00 am\n", False),
        ("", False),
    ],
)
def test_the_installer_page_is_read_off_the_screen(monkeypatch, text, shown):
    monkeypatch.setattr(third_party.ocr_fallback, "ocr_text", lambda png: text)
    assert third_party.installer_page("shot.png") is shown


class Host:
    """Stands in for sudo: records each command and what it was fed."""

    def __init__(self, table=""):
        self.table, self.calls = table, []

    def __call__(self, *command, **kwargs):
        import subprocess

        words = [str(word) for word in command]
        self.calls.append((words, kwargs.get("input")))
        return subprocess.CompletedProcess(words, 0, stdout=self.table if words[0] in ("sfdisk", "blkid") else "")


def options(tmp_path):
    import argparse

    (tmp_path / "id.pub").write_text("ssh-ed25519 AAAA test\n")
    (tmp_path / "medium.iso").write_bytes(b"\0" * 4096)
    return argparse.Namespace(
        medium=str(tmp_path / "medium.iso"), work=str(tmp_path), ssh_port=2222,
        ssh_key=str(tmp_path / "id"), kvm=False, stamp_timeout=0,
    )


@pytest.mark.parametrize(("lane", "pin"), [("bmaptool", None), ("caligula", "CALIGULA")])
@pytest.mark.parametrize(("label", "accepted"), [("gpt", True), ("dos", False)])
def test_a_writer_lane_writes_then_checks_the_disk(tmp_path, monkeypatch, lane, pin, label, accepted):
    host = Host(table(label=label))
    fetched = []

    def fetch(url, sha256, dest):
        fetched.append((url, sha256))
        dest.touch()
        return dest

    monkeypatch.setattr(third_party, "sudo", host)
    monkeypatch.setattr(third_party, "fetch", fetch)
    monkeypatch.setattr(third_party.subprocess, "run", lambda *a, **k: None)
    if accepted:
        third_party.make_written_disk(options(tmp_path), lane, "/dev/loop7")
    else:
        with pytest.raises(third_party.DriverError, match="after the write"):
            third_party.make_written_disk(options(tmp_path), lane, "/dev/loop7")
    commands = [words for words, _ in host.calls]
    written = next(i for i, words in enumerate(commands) if "/dev/loop7" in words and lane in words[0])
    assert commands.index(["sfdisk", "--json", "/dev/loop7"]) > written
    expected = [(third_party.CALIGULA_URL, third_party.CALIGULA_SHA256)] if pin else []
    assert fetched == expected


@pytest.mark.parametrize("lane", ["ventoy-iso", "ventoy-grub2"])
def test_a_ventoy_lane_puts_the_iso_and_its_config_on_the_disk(tmp_path, monkeypatch, lane):
    host = Host("exfat\n")
    (tmp_path / f"ventoy-{third_party.VENTOY_VERSION}").mkdir()
    monkeypatch.setattr(third_party, "sudo", host)
    opts = options(tmp_path)
    third_party.make_ventoy_disk(opts, lane, "/dev/loop7")
    image = third_party.ventoy_image_name(lane)
    commands = [words for words, _ in host.calls]
    assert [c for c in commands if c[0] == "sh"] == [["sh", "Ventoy2Disk.sh", "-i", "/dev/loop7"]]
    assert ["cp", opts.medium, str(tmp_path / "ventoy-mnt" / image)] in commands
    config = next(fed for words, fed in host.calls if words[0] == "tee")
    assert json.loads(config) == third_party.ventoy_config(image)
    assert commands[-1][0] == "umount"


def test_ventoy_without_a_file_system_is_installed_again_and_never_mounted(tmp_path, monkeypatch):
    """Ventoy2Disk.sh exits 0 when it skipped the format (run 53086464831)."""
    host = Host("")
    (tmp_path / f"ventoy-{third_party.VENTOY_VERSION}").mkdir()
    monkeypatch.setattr(third_party, "sudo", host)
    with pytest.raises(third_party.DriverError, match="exFAT"):
        third_party.make_ventoy_disk(options(tmp_path), "ventoy-iso", "/dev/loop7")
    commands = [words for words, _ in host.calls]
    assert [c[2] for c in commands if c[0] == "sh"] == ["-i", "-I", "-I"]
    assert not any(c[0] == "mount" for c in commands)


@pytest.mark.parametrize("lane", third_party.LANES)
def test_each_lane_makes_its_disk_then_boots_it(tmp_path, monkeypatch, lane):

    done = []
    monkeypatch.setattr(third_party, "loop_device", lambda disk: contextlib.nullcontext("/dev/loop7"))
    monkeypatch.setattr(third_party, "make_ventoy_disk", lambda o, name, dev: done.append(("ventoy", name)))
    monkeypatch.setattr(third_party, "make_written_disk", lambda o, name, dev: done.append(("write", name)))

    def boot(opts, name, disk, uuids):
        done.append(("boot", name, uuids, disk.stat().st_size))
        return {"status": "pass"}

    monkeypatch.setattr(third_party, "boot_disk", boot)
    third_party.run_lane(options(tmp_path), lane, ["dead-beef"])
    how = "ventoy" if lane.startswith("ventoy-") else "write"
    assert done == [(how, lane), ("boot", lane, ["dead-beef"], 4096 + third_party.DISK_SPARE)]
    assert not (tmp_path / f"disk-{lane}.raw").exists()


def test_make_disk_keeps_the_disk_and_boots_nothing(tmp_path, monkeypatch):
    medium, disk = tmp_path / "medium.iso", tmp_path / "ventoy.raw"
    medium.write_bytes(bytes(4096))
    made = []
    monkeypatch.setattr(third_party, "medium_table", lambda _m: "{}")
    monkeypatch.setattr(third_party, "table_problem", lambda _t: None)
    monkeypatch.setattr(third_party, "loop_device", lambda _d: contextlib.nullcontext("/dev/loop7"))
    monkeypatch.setattr(third_party, "make_ventoy_disk", lambda _o, lane, device: made.append((lane, device)))
    monkeypatch.setattr(third_party, "run_lane", lambda *a: pytest.fail("a lane ran"))
    command = ["--medium", str(medium), "--work", str(tmp_path / "w"), "--make-disk", str(disk)]
    assert third_party.main([*command, "--lane", "ventoy-iso"]) == 0
    assert made == [("ventoy-iso", "/dev/loop7")] and disk.stat().st_size == 4096 + third_party.DISK_SPARE
    with pytest.raises(SystemExit):
        third_party.main(command)


def test_the_boot_is_usb_and_judged_by_the_installer_page(tmp_path, monkeypatch):
    seen = {}

    def qemu(disk, target, work, port, boot, code, **kwargs):
        seen["boot"] = boot
        return ["qemu"]

    def check(ssh_run, port, key, uuids, shot, blank, page, stamp_timeout):
        seen.update(uuids=uuids, blank=blank, page=page)
        return {"status": "pass"}

    variables = tmp_path / "vars.fd"
    variables.touch()
    monkeypatch.setattr(third_party.run_e2e, "OVMF_FILES", {False: ("code.fd", str(variables))})
    monkeypatch.setattr(third_party.run_e2e, "build_qemu_cmd", qemu)
    monkeypatch.setattr(third_party.run_e2e, "wait_ssh", lambda *a, **k: None)
    monkeypatch.setattr(third_party.run_e2e, "stop", lambda vm: None)
    monkeypatch.setattr(third_party.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(third_party.subprocess, "Popen", lambda command: object())
    monkeypatch.setattr(third_party, "check_guest", check)
    third_party.boot_disk(options(tmp_path), "bmaptool", tmp_path / "disk.raw", ["dead-beef"])
    assert seen == {
        "boot": "usb", "uuids": ["dead-beef"],
        "blank": third_party.run_e2e.blank, "page": third_party.installer_page,
    }


# tesseract on ventoy-iso-boot-failed.png of run 51750266554: it splits "by-uuid".
EMERGENCY = (
    "warning: /dev/disk/by-uu id/d6b1f753-05b2-42b4-aca9-20b32926fdb0 does not exist\n"
    'generating "/run/initramfs/rdsosreport.txt"\n'
    "entering emergency mode. exit the shell to continue.\n"
)
# serial-ventoy-grub2.log of run 51750266554.
NO_BOOTFILE = "BdsDxe: starting Boot0001\r\nNo bootfile found for UEFI!\r\nMaybe the image does not support x64 UEFI\r\n"
SIZE_MESSAGE = 'the size of the iso file "16795058688" is invalid. file corrupted ?\n'
TIMEOUT = "guest sshd never answered; ssh: Connection timed out during banner exchange"


def boot_that_fails(tmp_path, monkeypatch, lane, screen="", serial="", exited=None):
    """boot_disk on a guest that never answers SSH."""

    class Vm:
        def poll(self):
            return exited

    def wait(*args, **kwargs):
        raise third_party.DriverError(TIMEOUT)

    variables = tmp_path / "vars.fd"
    variables.touch()
    (tmp_path / f"serial-{lane}.log").write_bytes(serial.encode() + b"\xff")
    monkeypatch.setattr(third_party.run_e2e, "OVMF_FILES", {False: ("code.fd", str(variables))})
    monkeypatch.setattr(third_party.run_e2e, "build_qemu_cmd", lambda *a, **k: ["qemu"])
    monkeypatch.setattr(third_party.run_e2e, "wait_ssh", wait)
    monkeypatch.setattr(third_party.run_e2e, "stop", lambda vm: None)
    monkeypatch.setattr(third_party.run_e2e, "Qmp", lambda sock: type("Q", (), {"screendump": lambda s, p: None})())
    monkeypatch.setattr(third_party.run_e2e, "to_png", lambda ppm, png: png)
    monkeypatch.setattr(third_party.ocr_fallback, "ocr_text", lambda png: screen)
    monkeypatch.setattr(third_party.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(third_party.subprocess, "Popen", lambda command: Vm())
    return third_party.boot_disk(options(tmp_path), lane, tmp_path / "disk.raw", ["dead-beef"])


def known(monkeypatch, where="serial", text="No bootfile found for UEFI!"):
    """The mechanism with an entry of its own; the module has none."""
    entry = {"where": where, "text": (text,), "reason": "a recorded reason"}
    monkeypatch.setitem(third_party.KNOWN_FAILURES, "ventoy-grub2", entry)


def test_no_lane_has_a_known_failure():
    assert third_party.KNOWN_FAILURES == {}


def test_no_bootfile_in_grub2_mode_is_a_plain_failure(tmp_path, monkeypatch):
    with pytest.raises(third_party.DriverError):
        boot_that_fails(tmp_path, monkeypatch, "ventoy-grub2", serial=NO_BOOTFILE)


@pytest.mark.parametrize(
    ("where", "seen"),
    [("serial", {"serial": NO_BOOTFILE}), ("screen", {"screen": NO_BOOTFILE})],
)
def test_the_signature_of_a_known_failure_is_reported_as_one(tmp_path, monkeypatch, where, seen):
    known(monkeypatch, where=where)
    record = boot_that_fails(tmp_path, monkeypatch, "ventoy-grub2", **seen)
    assert record == {"status": "known-failure", "reason": "a recorded reason", "error": TIMEOUT}


@pytest.mark.parametrize(
    ("lane", "seen"),
    [
        # The size message that pad-sector.sh cured must come back as a failure.
        ("ventoy-iso", {"screen": SIZE_MESSAGE}),
        ("ventoy-grub2", {"screen": SIZE_MESSAGE}),
        # A different symptom: a black screen, or an emergency shell for another reason.
        # medium-exfat.sh finds the ISO now: the old emergency shell is a failure.
        ("ventoy-iso", {"screen": EMERGENCY}),
        ("ventoy-iso", {}),
        ("ventoy-iso", {"screen": "entering emergency mode\n"}),
        # Each signature belongs to one lane.
        ("ventoy-iso", {"serial": NO_BOOTFILE}),
        ("ventoy-grub2", {"screen": EMERGENCY}),
        ("bmaptool", {"screen": EMERGENCY, "serial": NO_BOOTFILE}),
        ("caligula", {"screen": EMERGENCY, "serial": NO_BOOTFILE}),
        # A dead QEMU is a setup error, whatever it printed before.
        ("ventoy-grub2", {"serial": NO_BOOTFILE, "exited": 1}),
    ],
)
def test_any_other_boot_failure_still_fails(tmp_path, monkeypatch, lane, seen):
    known(monkeypatch)
    with pytest.raises(third_party.DriverError):
        boot_that_fails(tmp_path, monkeypatch, lane, **seen)


@pytest.mark.parametrize(
    ("statuses", "code", "iso"),
    [
        ({"ventoy-grub2": "known-failure"}, 0, "pass"),
        # A known failure that passes is news: the job says so.
        ({}, 1, "pass"),
        # ISO mode has no tolerated failure.
        ({"ventoy-iso": "fail", "ventoy-grub2": "known-failure"}, 1, "fail"),
    ],
)
def test_only_the_known_failures_leave_the_job_green(tmp_path, monkeypatch, capsys, statuses, code, iso):
    known(monkeypatch)
    monkeypatch.setattr(third_party, "run_lane", lambda o, name, u: {"status": statuses.get(name, "pass")})
    monkeypatch.setattr(third_party, "medium_table", lambda medium: table())
    assert third_party.main(args(tmp_path)) == code
    results = json.loads((tmp_path / "work/evidence/third-party.json").read_text())
    assert results["lanes"]["ventoy-iso"]["status"] == iso
    assert f"ventoy-iso: {iso}" in capsys.readouterr().out


def test_dry_run_touches_nothing(tmp_path, capsys):
    assert third_party.main([*args(tmp_path), "--dry-run"]) == 0
    out = capsys.readouterr().out
    for lane in third_party.LANES:
        assert lane in out
    assert not (tmp_path / "work").exists()


def test_the_nightly_job_builds_the_medium_and_runs_the_lanes():
    yaml = pytest.importorskip("yaml")
    doc = yaml.safe_load((ROOT / ".github/workflows/hybrid-third-party.yml").read_text())
    # PyYAML reads the key `on` as True.
    assert doc[True]["schedule"]
    job = doc["jobs"]["third-party"]
    runs = "\n".join(step.get("run", "") for step in job["steps"])
    assert "installer-medium/build-medium.sh" in runs
    assert "scripts/installer-e2e/third_party.py" in runs
    assert "publish" not in runs
    # The verdict reads the installer page off the screen.
    assert "tesseract-ocr" in runs
    # A change to the medium's layout runs the lanes before the merge.
    paths = doc[True]["pull_request"]["paths"]
    assert "installer-medium/repart/build-hybrid.sh" in paths
    assert "installer-medium/repart/pad-sector.sh" in paths
    assert "installer-medium/repart/verify-hybrid.sh" in paths


def test_a_change_to_the_live_initrd_runs_the_lanes_before_the_merge():
    yaml = pytest.importorskip("yaml")
    doc = yaml.safe_load((ROOT / ".github/workflows/hybrid-third-party.yml").read_text())
    paths = doc[True]["pull_request"]["paths"]
    assert "installer-medium/live/usr/lib/dracut/modules.d/90medium-sr0/**" in paths
    assert "installer-medium/add-live-entry.sh" in paths
    assert "installer-medium/Containerfile.live" in paths
    assert "installer-medium/repart/iso-grub-stub.py" in paths
    assert "installer-medium/live-entry.py" in paths
