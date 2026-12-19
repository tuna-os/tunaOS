"""Regression tests for #4103 exact-image GNOME visual validation journey."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import jsonschema
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "installer-e2e"))

import run_e2e  # noqa: E402
import visual_journey  # noqa: E402


def _load_install_checkpoints():
    spec = importlib.util.spec_from_file_location(
        "install_checkpoints", REPO_ROOT / "scripts" / "install-checkpoints.py"
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


install_checkpoints = _load_install_checkpoints()


def _sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _sha256_file_hex(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class _FakeQmp:
    def __init__(self):
        self.sent_keys: list[tuple[str, ...]] = []
        self.screendumps: list[Path] = []

    def send_keys(self, *keys):
        self.sent_keys.append(keys)

    def screendump(self, path):
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        # Minimal binary PPM (P6) 2x2
        p.write_bytes(b"P6\n2 2\n255\n\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b\x0c")
        self.screendumps.append(p)
        return p


class _FakeClock:
    def __init__(self, start: float = 100.0, step: float = 0.05):
        self.now = start
        self.step = step

    def __call__(self) -> float:
        self.now += self.step
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class _FakeProc:
    def __init__(self, alive: bool = False):
        self.pid = 999999
        self._alive = alive

    def poll(self):
        return None if self._alive else 0


def _make_published(monkeypatch=None):
    config_bytes = b'{"architecture":"amd64","os":"linux"}'
    config_digest = _sha256_bytes(config_bytes)
    manifest_bytes = json.dumps({
        "schemaVersion": 2,
        "mediaType": "application/vnd.oci.image.manifest.v1+json",
        "config": {"digest": config_digest, "size": len(config_bytes)},
        "layers": [],
    }).encode("utf-8")
    platform_digest = _sha256_bytes(manifest_bytes)
    index_bytes = json.dumps({
        "schemaVersion": 2,
        "mediaType": "application/vnd.oci.image.index.v1+json",
        "manifests": [
            {
                "digest": platform_digest,
                "size": len(manifest_bytes),
                "platform": {"os": "linux", "architecture": "amd64"},
            }
        ],
    }).encode("utf-8")
    index_digest = _sha256_bytes(index_bytes)
    repo = "ghcr.io/tuna-os/yellowfin"
    blobs = {
        f"{repo}@{index_digest}": index_bytes,
        f"{repo}@{platform_digest}": manifest_bytes,
    }
    resolved = visual_journey.resolve_published_digests(
        repo,
        index_digest,
        platform_digest=platform_digest,
        config_digest=config_digest,
        inspect_raw=lambda ref: blobs[ref],
    )
    return resolved, blobs


def _default_ssh_handler(assets: dict, *, overrides: dict | None = None):
    overrides = overrides or {}
    boot_id = {"val": "11111111-1111-4111-8111-111111111111"}
    plymouth_desc_sha = assets["plymouth_descriptor_sha256"]
    theme = assets["theme"]
    script_sha = _sha256_file_hex(REPO_ROOT / f"system_files/usr/share/plymouth/themes/{theme}/{theme}.script")
    splash_rel = assets["splash"].removeprefix("system_files/")
    splash_sha = _sha256_file_hex(REPO_ROOT / assets["splash"])
    wallpaper_sha = _sha256_file_hex(REPO_ROOT / assets["wallpaper"])
    mark_sha = _sha256_file_hex(REPO_ROOT / assets["mark"])
    about_sha = _sha256_file_hex(REPO_ROOT / assets["about"])
    plugin_sha = "ab" * 32
    greeter_mode = {"active": True}

    def ssh_run(cmd: str, user: str = "root", timeout: int = 30):
        if "cat /etc/os-release" in cmd:
            return 0, overrides.get(
                "os_release",
                'NAME="Yellowfin"\nVARIANT_ID=yellowfin\nVERSION_ID="10"\nLOGO="tunaos"\n',
            )
        if "cat /usr/share/tunaos/identity.env" in cmd:
            return 0, overrides.get("identity_env", "TUNAOS_VARIANT=yellowfin\nTUNAOS_FLAVOR=gnome\n")
        if "cat /proc/sys/kernel/random/boot_id" in cmd:
            return 0, boot_id["val"]
        if "systemctl reboot" in cmd:
            boot_id["val"] = "22222222-2222-4222-8222-222222222222"
            greeter_mode["active"] = True
            return 0, ""
        if "bootc status --format=json" in cmd:
            digest = overrides.get("booted_digest", "sha256:" + "cd" * 32)
            return 0, json.dumps({"status": {"booted": {"image": {"imageDigest": digest}}}})
        if "id -u tester" in cmd:
            return 0, "1000"
        if "pgrep -u 1000 -x gnome-shell" in cmd or "pgrep -u '1000' -x gnome-shell" in cmd:
            return 0, "2001"
        if "pgrep -o -u 1000 -x gnome-shell" in cmd or "pgrep -o -u '1000' -x gnome-shell" in cmd:
            return 0, "WAYLAND_DISPLAY=wayland-0\nXDG_RUNTIME_DIR=/run/user/1000\n"
        if "gsettings get org.gnome.desktop.background picture-uri" in cmd:
            if "picture-uri-dark" in cmd and "picture-uri-dark" in overrides:
                return 0, overrides["picture-uri-dark"]
            return 0, overrides.get("picture-uri", "'file:///usr/share/backgrounds/tunaos/tunaos-default.jpg'")
        if "/etc/dconf/db/local.d/locks" in cmd:
            return 0, overrides.get("dconf_locks", "")
        if "sha256sum /usr/share/backgrounds/tunaos/tunaos-default.jpg" in cmd:
            return 0, f"{overrides.get('wallpaper_sha', wallpaper_sha)}  /usr/share/backgrounds/tunaos/tunaos-default.jpg"
        if "gnome-control-center --list" in cmd:
            return 0, "system\nnetwork\n"
        if "pgrep -u 1000 -f '(^|/)gnome-control-center" in cmd or "pgrep -u '1000' -f '(^|/)gnome-control-center" in cmd:
            return 0, ""
        if "systemd-run --user --unit=tunaos-visual-about" in cmd:
            return 0, ""
        if "systemctl --user is-active tunaos-visual-about.service" in cmd:
            return 0, "active"
        if "systemctl --user show tunaos-visual-about.service -p MainPID" in cmd:
            return 0, "4321"
        if "readlink /proc/4321/exe" in cmd:
            return 0, overrides.get("about_exe", "/usr/bin/gnome-control-center")
        if "sha256sum /proc/4321/exe" in cmd:
            return 0, f"{'12' * 32}  /proc/4321/exe"
        if "sha256sum /usr/share/icons/hicolor/scalable/apps/tunaos.svg" in cmd:
            return 0, f"{overrides.get('about_icon_sha', about_sha)}  /usr/share/icons/hicolor/scalable/apps/tunaos.svg"
        if "sha256sum /usr/share/pixmaps/tunaos.svg" in cmd:
            return 0, f"{about_sha}  /usr/share/pixmaps/tunaos.svg"
        if "systemctl --user stop tunaos-visual-about.service" in cmd:
            return 0, ""
        if "Class=greeter" in cmd or "Class -p Name -p Type -p State -p User -p Active" in cmd:
            if overrides.get("greeter_timeout_once") and "j" in overrides:
                overrides["j"].clock.now = overrides["j"].deadline + 1.0
            if greeter_mode["active"]:
                return 0, overrides.get(
                    "greeter_state",
                    "Class=greeter\nName=gdm\nType=wayland\nState=active\nUser=42\nActive=yes\n",
                )
            return 0, ""
        if "id -u \"$name\"" in cmd:
            return 0, "42"
        if "getent passwd tester" in cmd or "getent passwd 'tester'" in cmd:
            return 0, overrides.get("gecos", "Tester User")
        if "DCONF_PROFILE=gdm" in cmd:
            return 0, "'/usr/share/pixmaps/tunaos-lettermark.svg'"
        if "sha256sum /usr/share/pixmaps/tunaos-lettermark.svg" in cmd:
            return 0, f"{overrides.get('mark_sha', mark_sha)}  /usr/share/pixmaps/tunaos-lettermark.svg"
        if "getent passwd" in cmd and "tester" not in cmd:
            return 0, "root:x:0:0:root:/root:/bin/bash\ntester:x:1000:1000:Tester:/var/home/tester:/bin/bash\n"
        if "LockedHint" in cmd:
            if overrides.get("auth_fail"):
                return 0, ""
            return 0, "Class=user\nActive=yes\nDesktop=gnome\nState=active\nLockedHint=no\nName=tester\nUser=1000\n"
        if "plymouth-set-default-theme" in cmd:
            return 0, overrides.get("plymouth_theme", theme)
        if cmd.strip() == "uname -r":
            return 0, "6.12.0-test.x86_64"
        if "BOOT_IMAGE" in cmd:
            return 0, "/boot/ostree/tunaos-abc/initramfs-6.12.0-test.x86_64.img"
        if cmd.startswith("sha256sum /boot/ostree"):
            return 0, f"{'55' * 32}  /boot/ostree/tunaos-abc/initramfs-6.12.0-test.x86_64.img"
        if cmd.startswith("lsinitrd /boot/ostree"):
            if overrides.get("missing_plugin"):
                return 0, f"usr/share/plymouth/themes/{theme}/{theme}.plymouth\n"
            return 0, "usr/lib64/plymouth/script.so\n"
        if f"{theme}.plymouth" in cmd:
            return 0, f"{overrides.get('plymouth_desc_sha', plymouth_desc_sha)}  -"
        if f"{theme}.script" in cmd:
            return 0, f"{script_sha}  -"
        if splash_rel in cmd:
            return 0, f"{splash_sha}  -"
        if "script.so" in cmd:
            if cmd.startswith("bash"):
                return 0, f"{plugin_sha}  -"
            return 0, f"{plugin_sha}  /usr/lib64/plymouth/script.so"
        return 0, ""

    return ssh_run


def _patch_capture_ready(monkeypatch):
    def fake_ensure(self, captured: Path, png_path: Path) -> Path:
        png_path.write_bytes(b"\x89PNG\r\n\x1a\nfakepng")
        return png_path

    monkeypatch.setattr(visual_journey.VisualJourney, "_ensure_png", fake_ensure)
    monkeypatch.setattr(
        visual_journey.VisualJourney,
        "_frame_matches_readiness",
        lambda self, png, kw, art: True,
    )
    monkeypatch.setattr(visual_journey, "_pil_image", lambda: object())
    monkeypatch.setattr(visual_journey.shutil, "which", lambda name: f"/usr/bin/{name}")


def _new_journey(tmp_path: Path, *, ssh_run, password: str = run_e2e.E2E_PASSWORD):
    work = tmp_path / "work"
    shots = work / "screenshots"
    evidence = work / "evidence"
    medium = tmp_path / "medium.iso"
    work.mkdir(parents=True)
    shots.mkdir()
    evidence.mkdir()
    medium.write_bytes(b"iso-bytes")
    published, _ = _make_published()
    clock = _FakeClock()
    qmp = _FakeQmp()
    stopped = {"count": 0}

    def stop_recorders():
        stopped["count"] += 1
        return {"stopped": stopped["count"]}

    journey = visual_journey.VisualJourney(
        work=work,
        boot="cdrom",
        variant="yellowfin",
        flavor="gnome",
        shots=shots,
        evidence=evidence,
        medium=medium,
        ssh_run=ssh_run,
        qmp=qmp,
        stop_recorders=stop_recorders,
        published=published,
        user=run_e2e.E2E_USER,
        password=password,
        deadline_seconds=900.0,
        clock=clock,
        sleep=clock.sleep,
    )
    return journey, work, shots, evidence, qmp, clock, stopped


def test_run_e2e_visual_journey_dry_run_and_validation(capsys, tmp_path):
    rc = run_e2e.main([
        "--cell", "yellowfin:gnome",
        "--work", str(tmp_path / "w1"),
        "--visual-journey",
        "--dry-run",
    ])
    assert rc == 0
    out = capsys.readouterr().out
    assert "visual-journey:" in out

    # Non-GNOME flavor must fail cleanly
    rc_kde = run_e2e.main([
        "--cell", "albacore:kde",
        "--work", str(tmp_path / "w2"),
        "--visual-journey",
        "--dry-run",
    ])
    assert rc_kde != 0

    # Screen recording with visual_journey violates secret-entry boundary
    rc_rec = run_e2e.main([
        "--cell", "yellowfin:gnome",
        "--work", str(tmp_path / "w3"),
        "--visual-journey",
        "--record-fps", "10",
        "--dry-run",
    ])
    assert rc_rec != 0


def test_resolve_canonical_assets_yellowfin_and_published_digests():
    assets = visual_journey.resolve_canonical_assets("yellowfin", repo_root=REPO_ROOT)
    assert assets["theme"] == "tropical-fish"
    assert assets["splash_frame_count"] == 1
    assert assets["display_name"] == "Yellowfin"
    assert assets["wallpaper"].endswith("yellowfin.jpg")
    assert assets["mark"].endswith("lettermarks/yellowfin.svg")
    rendered_plymouth = visual_journey.render_plymouth_bytes(
        REPO_ROOT / assets["plymouth_descriptor"],
        visual_journey._load_module(
            "tc", REPO_ROOT / "scripts/lib/tunaos_config.py"
        ).load(REPO_ROOT / "tunaos.toml"),
    )
    assert b"@TUNAOS_PROJECT_NAME@" not in rendered_plymouth

    resolved, blobs = _make_published()
    with pytest.raises(ValueError, match="platform digest mismatch"):
        visual_journey.resolve_published_digests(
            resolved["repository"],
            resolved["index_digest"],
            platform_digest="sha256:" + "00" * 32,
            inspect_raw=lambda ref: blobs[ref],
        )
    with pytest.raises(ValueError, match="config digest mismatch"):
        visual_journey.resolve_published_digests(
            resolved["repository"],
            resolved["index_digest"],
            config_digest="sha256:" + "ff" * 32,
            inspect_raw=lambda ref: blobs[ref],
        )


def test_secret_guard_withholds_capture_and_never_leaks_secret(monkeypatch, tmp_path):
    assets = visual_journey.resolve_canonical_assets("yellowfin", repo_root=REPO_ROOT)
    journey_holder = {}
    base_ssh = _default_ssh_handler(assets, overrides={"auth_fail": True})

    def slow_auth_ssh(cmd: str, user: str = "root", timeout: int = 30):
        # Advance clock only once we enter the post-guard LockedHint wait
        if "LockedHint" in cmd and "j" in journey_holder:
            journey_holder["j"].clock.now = journey_holder["j"].deadline + 1.0
        return base_ssh(cmd, user=user, timeout=timeout)

    journey, work, shots, evidence, qmp, _, stopped = _new_journey(
        tmp_path, ssh_run=slow_auth_ssh
    )
    journey_holder["j"] = journey
    _patch_capture_ready(monkeypatch)
    assert journey.pause_observers() is True
    assert stopped["count"] == 1
    assert journey.receipt["observers"] == "stopped-before-secret-entry; not-resumed"

    journey.arm_secret_guard()
    assert visual_journey.is_secret_guard_armed(work)
    with pytest.raises(RuntimeError, match="secret-entry capture guard active"):
        journey.capture("leaked")
    journey.disarm_secret_guard()

    # Run greeter + failing auth so timeout occurs while guard is armed
    journey.verify_greeter_and_auth(restart_probe=None, boot_timeout=30.0)
    # Guard MUST stay armed after auth failure/timeout
    assert visual_journey.is_secret_guard_armed(work)
    auth_rec = next(a for a in journey.receipt["assertions"] if a["id"] == "authenticated-gnome-session")
    assert auth_rec["outcome"] in ("failed", "blocked")
    assert run_e2e.E2E_PASSWORD not in json.dumps(journey.receipt)


def test_positive_visual_journey_and_qualification_report_schema(monkeypatch, tmp_path):
    assets = visual_journey.resolve_canonical_assets("yellowfin", repo_root=REPO_ROOT)
    journey, work, shots, evidence, qmp, _, stopped = _new_journey(
        tmp_path, ssh_run=_default_ssh_handler(assets)
    )
    _patch_capture_ready(monkeypatch)

    journey.pause_observers()
    journey.verify_installed_identity()
    journey.verify_first_session_and_about()
    journey.verify_greeter_and_auth(restart_probe=None, boot_timeout=30.0)
    journey.verify_splash()

    # Simulate passing install-checkpoints.py output cleanly
    ckpt_json = evidence / "cdrom-install-checkpoints-gnome.json"
    ckpt_summary = {
        "schema_version": 1,
        "flavor": "gnome",
        "proof_class": "exact-installed-media",
        "outcome": "passed",
        "checkpoints": [
            {"id": cid, "outcome": "passed"} for cid in visual_journey.CHECKPOINT_ASSERTIONS
        ],
    }
    ckpt_json.write_text(json.dumps(ckpt_summary), encoding="utf-8")

    rc = journey.finalize_after_teardown(run_checkpoints=False)
    assert rc == 0

    report = json.loads((evidence / "qualification-report.json").read_text())
    schema = json.loads((REPO_ROOT / "schemas/qualification-report-v1.schema.json").read_text())
    jsonschema.Draft202012Validator(schema).validate(report)
    assert report["releasePass"] is True
    assert not visual_journey.is_secret_guard_armed(work)
    assert (evidence / "visual-journey.json").is_file()
    assert (evidence / "qualification-report.json").is_file()


def test_negative_controls_and_cleanup_preservation(monkeypatch, tmp_path):
    # 1. Wrong wallpaper URI + wrong About executable + missing Plymouth plugin + wrong GDM state + unpainted splash
    assets = visual_journey.resolve_canonical_assets("yellowfin", repo_root=REPO_ROOT)
    ssh_bad = _default_ssh_handler(
        assets,
        overrides={
            "picture-uri": "'file:///usr/share/backgrounds/gnome/adwaita-l.jpg'",
            "about_exe": "/usr/bin/gnome-text-editor",
            "about_icon_sha": "00" * 32,
            "missing_plugin": True,
            "greeter_state": "Class=user\nName=tester\nType=wayland\nState=active\nUser=1000\nActive=yes\n",
        },
    )
    journey, work, shots, evidence, qmp, _, _ = _new_journey(tmp_path / "c1", ssh_run=ssh_bad)
    _patch_capture_ready(monkeypatch)
    monkeypatch.setattr(
        visual_journey.VisualJourney,
        "_frame_matches_readiness",
        lambda self, png, kw, art: art != "splash",
    )
    # Test splash failure first while deadline is valid, then greeter/wallpaper/about
    journey.verify_installed_identity()
    journey.verify_splash()
    journey.verify_first_session_and_about()
    # Force await_predicate in _greeter_ready to fail deterministically once greeter state is wrong
    monkeypatch.setattr(
        visual_journey.VisualJourney,
        "await_predicate",
        lambda self, pred, interval=1.0: (_ for _ in ()).throw(ValueError("not greeter"))
        if not pred() else None,
    )
    journey.verify_greeter_and_auth(restart_probe=None, boot_timeout=20.0)
    rc = journey.finalize_after_teardown(run_checkpoints=False)
    assert rc == 1
    by_id = {a["id"]: a for a in journey.receipt["assertions"]}
    assert by_id["fresh-session-wallpaper-consumer"]["outcome"] == "failed"
    assert by_id["actual-about-ui"]["outcome"] == "failed"
    assert by_id["pre-auth-greeter-state"]["outcome"] == "failed"
    assert by_id["actual-early-boot-frame"]["outcome"] == "blocked"
    assert by_id["early-boot-splash-consumer"]["outcome"] == "not-run"
    assert journey.receipt["first_failure"]["id"] == "actual-early-boot-frame"

    # 2. Owned-process cleanup failure still preserves first_failure and blocks qualification report
    journey2, _, _, evidence2, _, _, _ = _new_journey(tmp_path / "c2", ssh_run=_default_ssh_handler(assets))
    _patch_capture_ready(monkeypatch)
    journey2.receipt["owned_processes"] = {"qemu": {"pid": 1, "start_ticks": "0"}}
    monkeypatch.setattr(visual_journey, "_proc_alive", lambda pid, ticks: True)
    journey2.deadline = journey2.clock() + 2.0
    journey2.record_assertion("synthetic-first-fail", lambda: (_ for _ in ()).throw(ValueError("first")))
    rc2 = journey2.finalize_after_teardown(run_checkpoints=False)
    assert rc2 == 1
    assert journey2.receipt["first_failure"]["id"] == "synthetic-first-fail"
    report2 = json.loads((evidence2 / "qualification-report.json").read_text())
    schema = json.loads((REPO_ROOT / "schemas/qualification-report-v1.schema.json").read_text())
    jsonschema.Draft202012Validator(schema).validate(report2)
    assert report2["releasePass"] is False


def test_bounded_capture_retries_preserve_first_failure(monkeypatch, tmp_path):
    assets = visual_journey.resolve_canonical_assets("yellowfin", repo_root=REPO_ROOT)
    journey, _, _, _, _, _, _ = _new_journey(tmp_path, ssh_run=_default_ssh_handler(assets))
    _patch_capture_ready(monkeypatch)
    monkeypatch.setattr(
        visual_journey.VisualJourney,
        "_frame_matches_readiness",
        lambda self, png, kw, art: False,
    )
    with pytest.raises(RuntimeError, match="final painted capture unavailable"):
        journey.capture("visual-about", keywords=("about",), attempts=3, pause=0.1)
    assert journey.receipt["first_capture_failure"]["attempt"] == 1
    assert len(journey.receipt["operations"]) == 3


def test_install_checkpoints_receipt_and_summary_enforcement(monkeypatch, tmp_path):
    assets = visual_journey.resolve_canonical_assets("yellowfin", repo_root=REPO_ROOT)
    journey, _, _, _, _, _, _ = _new_journey(tmp_path, ssh_run=_default_ssh_handler(assets))
    journey.receipt["owned_qemu"] = {"pid": 1, "start_ticks": "0"}
    journey.receipt["owned_processes"] = {"qemu": {"pid": 1, "start_ticks": "0"}}
    journey.receipt["boot_id"] = "1111"
    journey.receipt["os_release"] = {"NAME": "Yellowfin", "VERSION_ID": "10", "LOGO": "tunaos"}
    journey.receipt["user_fullname"] = "Tester User"
    journey.receipt["qemu_sha256"] = "aa" * 32
    # Summary with failed owned-process-cleanup MUST fail
    journey.receipt["assertions"] = [
        {"id": "owned-process-cleanup", "outcome": "failed", "reason": "qemu still running"}
    ]
    journey.collect_evidence()
    out_json = tmp_path / "summary-cleanup-fail.json"
    monkeypatch.setattr(install_checkpoints, "HAVE_OCR", False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "install-checkpoints.py",
            str(journey.visual_dir),
            "--variant", "yellowfin",
            "--flavor", "gnome",
            "--phase", "visual",
            "--visual-journey",
            "--json", str(out_json),
        ],
    )
    rc = install_checkpoints.main()
    assert rc != 0
    summary = json.loads(out_json.read_text())
    assert summary["outcome"] == "failed"

    # Tampered harness_sources hash must fail enforcement
    journey.receipt["harness_sources"] = dict(journey.receipt["harness_sources"])
    journey.receipt["harness_sources"]["scripts/install-checkpoints.py"] = "00" * 32
    journey.collect_evidence()
    out_tamper = tmp_path / "summary-tamper.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "install-checkpoints.py",
            str(journey.visual_dir),
            "--variant", "yellowfin",
            "--flavor", "gnome",
            "--phase", "visual",
            "--visual-journey",
            "--json", str(out_tamper),
        ],
    )
    rc_tamper = install_checkpoints.main()
    assert rc_tamper != 0
    tamper_summary = json.loads(out_tamper.read_text())
    assert any(
        not a["ok"] and "harness source scripts/install-checkpoints.py digest matches" in a["desc"]
        for a in tamper_summary["assertions"]
    )


def test_image_installer_workflow_visual_journey_contract():
    wf = yaml.safe_load((REPO_ROOT / ".github/workflows/image-installer.yml").read_text())
    on_block = wf[True] if True in wf else wf["on"]
    for trigger in ("workflow_call", "workflow_dispatch"):
        inputs = on_block[trigger]["inputs"]
        assert "visual_journey" in inputs
        assert "visual_index_digest" in inputs
        assert "visual_platform_digest" in inputs
    e2e_steps = {s.get("name"): s for s in wf["jobs"]["e2e"]["steps"]}
    prep_run = e2e_steps["Prepare host"]["run"]
    for pkg in ("python3-pil", "librsvg2-bin", "imagemagick", "python3-jsonschema"):
        assert pkg in prep_run
    upload_paths = e2e_steps["Upload evidence"]["with"]["path"]
    assert "e2e/evidence/" in upload_paths


def test_owned_qemu_exit_and_monotonic_deadline_fail_closed(monkeypatch, tmp_path):
    assets = visual_journey.resolve_canonical_assets("yellowfin", repo_root=REPO_ROOT)
    journey, _, _, _, _, clock, _ = _new_journey(tmp_path, ssh_run=_default_ssh_handler(assets))
    journey._owned_vm = {"pid": 4242, "start_ticks": "999"}
    monkeypatch.setattr(visual_journey, "_proc_alive", lambda pid, ticks: False)
    with pytest.raises(RuntimeError, match="owned QEMU process exited"):
        journey.alive()

    monkeypatch.setattr(visual_journey, "_proc_alive", lambda pid, ticks: True)
    clock.now = journey.deadline + 0.5
    with pytest.raises(TimeoutError, match="monotonic deadline expired"):
        journey.alive()


def test_drive_initial_setup_arms_secret_guard_on_password(monkeypatch, tmp_path):
    assets = visual_journey.resolve_canonical_assets("yellowfin", repo_root=REPO_ROOT)
    journey, work, _, _, _, _, _ = _new_journey(tmp_path, ssh_run=_default_ssh_handler(assets))
    events = []
    shots_taken = []

    pages = [
        [
            {"path": "p/1", "role": "label", "name": "Password", "text": "", "states": ["showing", "sensitive"]},
            {"path": "p/2", "role": "password text", "name": "Password", "text": "", "states": ["showing", "sensitive"]},
            {"path": "p/3", "role": "push button", "name": "Next", "text": "", "states": ["showing", "sensitive"]},
        ],
        [
            {"path": "p/2", "role": "password text", "name": "Password", "text": "***", "states": ["showing", "sensitive"]},
            {"path": "p/3", "role": "push button", "name": "Next", "text": "", "states": ["showing", "sensitive"]},
        ],
        [
            {"path": "p/4", "role": "push button", "name": "Start Using Yellowfin", "text": "", "states": ["showing", "sensitive"]},
        ],
    ]
    step = {"i": 0}

    def fake_run(cmd, **kwargs):
        if "dump" in cmd:
            tree = pages[min(step["i"], len(pages) - 1)]
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(tree), stderr="")
        if "settext" in cmd:
            events.append(("settext", visual_journey.is_secret_guard_armed(work)))
        elif "press" in cmd:
            events.append(("press", cmd[-1]))
            step["i"] += 1
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(run_e2e, "initial_setup_command", lambda a, verb, *words: [verb, *words])
    monkeypatch.setattr(run_e2e.subprocess, "run", fake_run)
    monkeypatch.setattr(run_e2e.time, "sleep", lambda s: None)

    def shot(label):
        shots_taken.append((label, visual_journey.is_secret_guard_armed(work)))

    args = type("Args", (), {"ssh_port": 2222, "ssh_key": "k"})()
    done, _, login = run_e2e.drive_initial_setup(
        args,
        shot,
        lambda *k: None,
        secret_guard=(journey.arm_secret_guard, journey.disarm_secret_guard),
    )
    assert done is True
    assert login is False
    # Password settext occurred WHILE secret guard was armed
    assert ("settext", True) in events
    # Every shot taken occurred with secret guard DISARMED
    assert all(armed is False for _, armed in shots_taken)

