"""The third-party tool lanes of the hybrid medium, offline (tunaOS#5908).

Falsification: accept a written disk with no GPT or no ESP, name the Ventoy
image so that both lanes boot the same mode, pass a boot where a PARTUUID of
the medium is missing, or let one failed lane hide the others, and this module
fails.
"""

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


def test_all_lanes_passing_exits_zero(tmp_path, monkeypatch):
    monkeypatch.setattr(third_party, "run_lane", lambda *a: {"status": "pass"})
    monkeypatch.setattr(third_party, "medium_table", lambda medium: table())
    assert third_party.main(args(tmp_path)) == 0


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
    [("welcome\nsearch languages\n", True), ("fri dec 25 1:00 am\n", False), ("", False)],
)
def test_the_installer_page_is_read_off_the_screen(monkeypatch, text, shown):
    monkeypatch.setattr(third_party.ocr_fallback, "ocr_text", lambda png: text)
    assert third_party.installer_page("shot.png") is shown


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
