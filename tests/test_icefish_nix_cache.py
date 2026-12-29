"""Unit tests for the Icefish Nix binary cache hook, workflow config, and VISION positioning."""
from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/build-icefish.yml"
ACTIONS_LOCK = ROOT / ".github/workflows/actions.lock"
HOOK = ROOT / "icefish/ci/nix-cache-hook.sh"
VISION = ROOT / "docs/VISION.md"

CACHED_JOBS = ("eval", "packages", "build", "update-signature")
MIB_512 = 512 * 1024 * 1024


def load_workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def step_index(steps: list[dict], predicate) -> int:
    for idx, step in enumerate(steps):
        if predicate(step):
            return idx
    raise AssertionError("expected step not found")


# ── docs/VISION.md ───────────────────────────────────────────────────────────


def test_vision_documents_icefish_sealed_appliance_positioning():
    text = VISION.read_text(encoding="utf-8")
    inspiration = text[text.index("## Inspiration"):]
    lines = [line for line in inspiration.splitlines() if line.startswith("- ")]
    nixos_idx = next(i for i, line in enumerate(lines) if "NixOS" in line)
    icefish_line = lines[nixos_idx + 1]
    lower = icefish_line.lower()
    assert "icefish" in lower
    assert "sealed appliance" in lower
    assert "bootc" in lower
    assert "nixos-rebuild" in icefish_line
    assert "daemon" in lower
    assert "bootc upgrade" in icefish_line
    assert "experimental" in lower
    assert "ghcr" in lower
    assert "stable" in lower
    assert "#5245" in icefish_line


# ── actions.lock ─────────────────────────────────────────────────────────────


def test_actions_lock_pins_cache_alphabetically_for_build_icefish():
    lock = yaml.safe_load(ACTIONS_LOCK.read_text(encoding="utf-8"))
    entries = lock["workflows"][".github/workflows/build-icefish.yml"]
    assert "actions/cache@v6.1.0" in entries
    assert entries == sorted(entries)
    assert "actions/cache@v6.1.0" in lock["dependencies"]


# ── build-icefish.yml cache configuration ────────────────────────────────────


@pytest.mark.parametrize("job_name", CACHED_JOBS)
def test_cached_jobs_restore_init_configure_and_save_nix_cache(job_name):
    doc = load_workflow()
    steps = doc["jobs"][job_name]["steps"]

    restore_idx = step_index(
        steps, lambda s: str(s.get("uses", "")).startswith("actions/cache/restore@v6.1.0")
    )
    init_idx = step_index(
        steps, lambda s: "nix-cache-info" in str(s.get("run", ""))
    )
    nix_idx = step_index(
        steps, lambda s: str(s.get("uses", "")).startswith("cachix/install-nix-action@v32.1.0")
    )
    save_idx = step_index(
        steps, lambda s: str(s.get("uses", "")).startswith("actions/cache/save@v6.1.0")
    )

    assert restore_idx < init_idx < nix_idx < save_idx

    restore = steps[restore_idx]
    restore_id = restore["id"]
    assert restore["with"]["path"] == "${{ runner.temp }}/nix-cache"
    key = restore["with"]["key"]
    assert job_name in key
    for token in ("flake.lock", "icefish/pkgs", "icefish/patches", "github.run_id"):
        assert token in key, f"{job_name}: key misses {token}: {key}"
    restore_keys = restore["with"]["restore-keys"]
    assert f"icefish-nix-${{{{ runner.os }}}}-${{{{ runner.arch }}}}-{job_name}-" in restore_keys

    init_step = steps[init_idx]
    assert "${{" not in init_step["run"]
    for required in ("StoreDir: /nix/store", "WantMassQuery: 1", "Priority: 30"):
        assert required in init_step["run"]

    nix_cfg = steps[nix_idx]["with"]["extra_nix_config"]
    assert "extra-substituters = file://${{ runner.temp }}/nix-cache?trusted=true" in nix_cfg
    assert "post-build-hook = ${{ github.workspace }}/icefish/ci/nix-cache-hook.sh" in nix_cfg
    if job_name in ("build", "update-signature"):
        assert "system-features = nixos-test benchmark big-parallel kvm" in nix_cfg
        assert "max-jobs = auto" in nix_cfg

    save = steps[save_idx]
    assert save["if"] == "success()"
    assert save["with"]["path"] == "${{ runner.temp }}/nix-cache"
    assert save["with"]["key"] == f"${{{{ steps.{restore_id}.outputs.cache-primary-key }}}}"


def test_build_and_update_signature_save_before_upload_and_publish():
    jobs = load_workflow()["jobs"]
    build_steps = jobs["build"]["steps"]
    save_idx = step_index(build_steps, lambda s: "actions/cache/save@" in str(s.get("uses", "")))
    upload_idx = step_index(build_steps, lambda s: "actions/upload-artifact@" in str(s.get("uses", "")))
    publish_idx = step_index(build_steps, lambda s: s.get("name") == "Publish")
    assert save_idx < upload_idx < publish_idx

    upd_steps = jobs["update-signature"]["steps"]
    upd_save_idx = step_index(upd_steps, lambda s: "actions/cache/save@" in str(s.get("uses", "")))
    upd_upload_idx = step_index(upd_steps, lambda s: "actions/upload-artifact@" in str(s.get("uses", "")))
    assert upd_save_idx < upd_upload_idx


def test_no_run_step_in_build_icefish_uses_template_syntax():
    doc = load_workflow()
    for job_name, job in doc["jobs"].items():
        for step in job.get("steps") or []:
            run = str(step.get("run", ""))
            assert "${{" not in run, f"{job_name} step {step.get('name')!r} uses template syntax in run:"


# ── icefish/ci/nix-cache-hook.sh ─────────────────────────────────────────────


def run_hook(
    tmp_path: Path,
    out_paths: list[Path],
    *,
    cache_dir: Path | None = None,
    nix_exit: int = 0,
    install_nix: bool = True,
    nix_in_profile: bool = False,
    runner_temp: Path | None = None,
    nix_conf_files: list[Path] | None = None,
) -> tuple[subprocess.CompletedProcess, list[list[str]]]:
    log = tmp_path / "nix-calls.log"
    stub_body = (
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$*" >> "{log}"\n'
        f'mkdir -p "{cache_dir}/nar" 2>/dev/null || true\n'
        f'touch "{cache_dir}/sample.narinfo" 2>/dev/null || true\n'
        f'chmod 0600 "{cache_dir}/sample.narinfo" 2>/dev/null || true\n'
        f"exit {nix_exit}\n"
    )

    home_dir = tmp_path / "home"
    home_dir.mkdir(exist_ok=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)

    if install_nix:
        if nix_in_profile:
            nix_dir = home_dir / ".nix-profile/bin"
            nix_dir.mkdir(parents=True)
        else:
            nix_dir = bin_dir
        nix_bin = nix_dir / "nix"
        nix_bin.write_text(stub_body, encoding="utf-8")
        nix_bin.chmod(0o755)

    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "HOME": str(home_dir),
        "OUT_PATHS": " ".join(str(p) for p in out_paths),
    }
    if cache_dir is not None and runner_temp is None and nix_conf_files is None:
        env["NIX_CACHE_DIR"] = str(cache_dir)
    if runner_temp is not None:
        env["RUNNER_TEMP"] = str(runner_temp)
    if nix_conf_files is not None:
        env["NIX_CONF_FILES"] = " ".join(str(p) for p in nix_conf_files)

    proc = subprocess.run([str(HOOK)], env=env, capture_output=True, text=True, check=False)
    calls = [line.split() for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return proc, calls


def test_hook_is_executable():
    assert HOOK.is_file()
    assert os.access(HOOK, os.X_OK)


def test_hook_adds_nix_profile_to_path_and_copies_with_zstd_and_chmod(tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    pkg = tmp_path / "abcdef-fishermand-0.1.0"
    pkg.mkdir()
    (pkg / "bin").mkdir()
    (pkg / "bin/fishermand").write_text("binary", encoding="utf-8")

    proc, calls = run_hook(tmp_path, [pkg], cache_dir=cache_dir, nix_in_profile=True)
    assert proc.returncode == 0, proc.stderr
    assert calls == [["copy", "--to", f"file://{cache_dir}?compression=zstd", str(pkg)]]

    mode = stat.S_IMODE((cache_dir / "sample.narinfo").stat().st_mode)
    assert mode & stat.S_IROTH, f"expected world-readable narinfo, got {oct(mode)}"
    nar_mode = stat.S_IMODE((cache_dir / "nar").stat().st_mode)
    assert nar_mode & stat.S_IXOTH, f"expected world-traversable dir, got {oct(nar_mode)}"


def test_hook_resolves_cache_dir_from_nix_conf_when_daemon_unsets_runner_temp(tmp_path):
    cache_dir = tmp_path / "daemon-cache"
    cache_dir.mkdir()
    conf = tmp_path / "nix.conf"
    conf.write_text(
        "build-users-group = nixbld\n"
        f"extra-substituters = https://cache.nixos.org file://{cache_dir}?trusted=true\n",
        encoding="utf-8",
    )
    pkg = tmp_path / "abcdef-uupd-1.0"
    pkg.write_text("ok", encoding="utf-8")

    proc, calls = run_hook(tmp_path, [pkg], cache_dir=cache_dir, nix_conf_files=[conf])
    assert proc.returncode == 0, proc.stderr
    assert calls == [["copy", "--to", f"file://{cache_dir}?compression=zstd", str(pkg)]]


@pytest.mark.parametrize("name", [
    "aaaa-icefish-gnome-oci",
    "aaaa-bootc-image",
    "aaaa-nixos-disk-image-x86_64",
    "aaaa-archive.tar",
    "aaaa-archive.tar.gz",
    "aaaa-archive.tar.zst",
    "aaaa-archive.tgz",
    "aaaa-live.iso",
    "aaaa-disk.qcow2",
    "aaaa-disk.raw",
    "aaaa-disk.img",
])
def test_hook_skips_image_and_tar_artifacts(tmp_path, name):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    skipped = tmp_path / name
    skipped.write_text("artifact", encoding="utf-8")
    kept = tmp_path / "bbbb-remora-0.1.0"
    kept.write_text("pkg", encoding="utf-8")

    proc, calls = run_hook(tmp_path, [skipped, kept], cache_dir=cache_dir)
    assert proc.returncode == 0
    assert calls == [["copy", "--to", f"file://{cache_dir}?compression=zstd", str(kept)]]


def test_hook_skips_files_strictly_over_512_mib_only(tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()

    exact = tmp_path / "exact-512mib"
    with exact.open("wb") as f:
        f.truncate(MIB_512)

    over_file = tmp_path / "over-512mib-file"
    with over_file.open("wb") as f:
        f.truncate(MIB_512 + 1)

    over_dir = tmp_path / "over-512mib-dir"
    over_dir.mkdir()
    with (over_dir / "big.blob").open("wb") as f:
        f.truncate(MIB_512 + 1)

    proc, calls = run_hook(tmp_path, [exact, over_file, over_dir], cache_dir=cache_dir)
    assert proc.returncode == 0
    assert calls == [["copy", "--to", f"file://{cache_dir}?compression=zstd", str(exact)]]


def test_hook_skips_nix_copy_when_nothing_remains(tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    img = tmp_path / "aaaa-icefish-base-oci"
    img.mkdir()

    proc, calls = run_hook(tmp_path, [img], cache_dir=cache_dir)
    assert proc.returncode == 0
    assert calls == []


@pytest.mark.parametrize("scenario", ["nix_fails", "missing_nix", "missing_cache_dir", "empty_out"])
def test_hook_exits_0_on_cache_errors(tmp_path, scenario):
    cache_dir = tmp_path / "cache"
    if scenario != "missing_cache_dir":
        cache_dir.mkdir()
    pkg = tmp_path / "pkg"
    pkg.write_text("ok", encoding="utf-8")

    proc, _ = run_hook(
        tmp_path,
        [] if scenario == "empty_out" else [pkg],
        cache_dir=cache_dir,
        nix_exit=1 if scenario == "nix_fails" else 0,
        install_nix=(scenario != "missing_nix"),
    )
    assert proc.returncode == 0
