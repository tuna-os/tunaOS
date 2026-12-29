"""Unit tests for the Icefish Nix binary cache hook, prune, workflow config, docs, and VISION."""
from __future__ import annotations

import fnmatch
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/build-icefish.yml"
ACTIONS_LOCK = ROOT / ".github/workflows/actions.lock"
HOOK = ROOT / "icefish/ci/nix-cache-hook.sh"
PRUNE_SCRIPT = ROOT / "icefish/ci/nix_cache_prune.py"
VISION = ROOT / "docs/VISION.md"
ICEFISH_README = ROOT / "icefish/README.md"
FLAKE = ROOT / "flake.nix"
FLAVORS_SCRIPT = ROOT / "scripts/icefish-flavors.py"

CACHED_JOBS = ("packages", "build", "update-signature")
ACTIONS_CACHE_LIMIT_BYTES = 10 * 1024 * 1024 * 1024


def load_prune_module():
    spec = importlib.util.spec_from_file_location("nix_cache_prune", PRUNE_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["nix_cache_prune"] = mod
    spec.loader.exec_module(mod)
    return mod


def load_yaml_module():
    return pytest.importorskip("yaml")


def load_workflow() -> dict:
    yaml = load_yaml_module()
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def step_index(steps: list[dict], predicate) -> int:
    for idx, step in enumerate(steps):
        if predicate(step):
            return idx
    raise AssertionError("expected step not found")


# ── docs/VISION.md & icefish/README.md ───────────────────────────────────────


def test_vision_lists_icefish_under_inspiration_with_valid_link():
    text = VISION.read_text(encoding="utf-8")
    inspiration = text[text.index("## Inspiration"):]
    bullets = [line for line in inspiration.splitlines() if line.startswith("- ")]
    icefish_bullets = [line for line in bullets if "Icefish" in line]
    assert len(icefish_bullets) == 1
    match = re.search(r"\[Icefish\]\(([^)]+)\)", icefish_bullets[0])
    assert match is not None, (
        f"Icefish Inspiration bullet has no markdown link: {icefish_bullets[0]}"
    )
    target = (VISION.parent / match.group(1)).resolve()
    assert target.is_file(), f"Icefish Inspiration link target does not exist: {target}"


def test_icefish_readme_documents_ci_binary_cache_and_hook_links():
    text = ICEFISH_README.read_text(encoding="utf-8")
    assert re.search(r"^##\s+.*cache", text, re.IGNORECASE | re.MULTILINE)
    assert "nix-cache-hook.sh" in text
    assert "nix_cache_prune.py" in text
    assert (ROOT / "icefish/ci/nix-cache-hook.sh").is_file()
    assert (ROOT / "icefish/ci/nix_cache_prune.py").is_file()


# ── actions.lock ─────────────────────────────────────────────────────────────


def test_actions_lock_pins_cache_alphabetically_for_build_icefish():
    yaml = load_yaml_module()
    lock = yaml.safe_load(ACTIONS_LOCK.read_text(encoding="utf-8"))
    entries = lock["workflows"][".github/workflows/build-icefish.yml"]
    assert "actions/cache@v6.1.0" in entries
    assert entries == sorted(entries)
    assert "actions/cache@v6.1.0" in lock["dependencies"]


# ── build-icefish.yml cache configuration ────────────────────────────────────


def test_eval_job_does_not_restore_or_save_nix_cache():
    doc = load_workflow()
    steps = doc["jobs"]["eval"]["steps"]
    for step in steps:
        assert "actions/cache" not in str(step.get("uses", ""))
        assert "nix-cache-hook.sh" not in str(step.get("with", {}).get("extra_nix_config", ""))


@pytest.mark.parametrize("job_name", CACHED_JOBS)
def test_cached_jobs_restore_init_configure_prune_and_save_nix_cache(job_name):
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
    prune_idx = step_index(
        steps,
        lambda s: s.get("id") == "nix_cache_prune"
        and "nix_cache_prune.py prune" in str(s.get("run", "")),
    )
    save_idx = step_index(
        steps, lambda s: str(s.get("uses", "")).startswith("actions/cache/save@v6.1.0")
    )

    assert restore_idx < init_idx < nix_idx < prune_idx < save_idx

    restore = steps[restore_idx]
    restore_id = restore["id"]
    assert restore["with"]["path"] == "${{ runner.temp }}/nix-cache"
    key = restore["with"]["key"]
    assert "\n" not in key
    assert not re.search(r"\s", re.sub(r"\$\{\{[^}]+\}\}", "", key)), (
        f"{job_name}: unexpected whitespace outside expressions in key: {key!r}"
    )
    assert job_name in key
    for token in (
        "flake.lock",
        "flake.nix",
        "icefish/pkgs",
        "icefish/patches",
        "icefish/modules",
        "icefish/tests",
        "installer-medium",
    ):
        assert token in key, f"{job_name}: key misses {token}: {key}"
    # Every build_scripts path read by flake.nix must be covered by hashFiles(...).
    hash_match = re.search(r"hashFiles\(([^)]+)\)", key)
    assert hash_match is not None, f"{job_name}: key has no hashFiles(...): {key}"
    key_patterns = re.findall(r"'([^']+)'", hash_match.group(1))
    flake_build_scripts = sorted(
        set(re.findall(r"\./(build_scripts/[^\s;\"']+)", FLAKE.read_text(encoding="utf-8")))
    )
    assert flake_build_scripts
    for rel_path in flake_build_scripts:
        assert any(fnmatch.fnmatchcase(rel_path, pat) for pat in key_patterns), (
            f"{job_name}: key hashFiles misses flake.nix input {rel_path}: {key_patterns}"
        )
    # Unbounded per-run keys exhaust the 10 GB repository cache limit.
    assert "github.run_id" not in key
    assert "github.run_attempt" not in key

    restore_keys = [
        line.strip()
        for line in str(restore["with"]["restore-keys"]).splitlines()
        if line.strip()
    ]
    prefix = f"icefish-nix-${{{{ runner.os }}}}-${{{{ runner.arch }}}}-{job_name}-"
    assert restore_keys == [prefix] or (
        len(restore_keys) == 1
        and restore_keys[0].startswith(prefix)
        and restore_keys[0].endswith("-")
    )
    # Cross-job fallback lets one job restore another job's cache.
    assert "icefish-nix-${{ runner.os }}-${{ runner.arch }}-" not in restore_keys

    init_step = steps[init_idx]
    assert "${{" not in init_step["run"]
    for required in (
        "StoreDir: /nix/store",
        "WantMassQuery: 1",
        "Priority: 30",
        "nix_cache_prune.py snapshot",
    ):
        assert required in init_step["run"]

    nix_cfg = steps[nix_idx]["with"]["extra_nix_config"]
    assert "extra-substituters = file://${{ runner.temp }}/nix-cache?trusted=true" in nix_cfg
    assert "post-build-hook = ${{ github.workspace }}/icefish/ci/nix-cache-hook.sh" in nix_cfg
    if job_name in ("build", "update-signature"):
        assert "system-features = nixos-test benchmark big-parallel kvm" in nix_cfg
        assert "max-jobs = auto" in nix_cfg

    prune = steps[prune_idx]
    prune_id = prune["id"]
    assert "success()" in prune["if"]
    assert "github.ref == 'refs/heads/main'" in prune["if"]
    assert f"steps.{restore_id}.outputs.cache-hit != 'true'" in prune["if"]

    save = steps[save_idx]
    assert "success()" in save["if"]
    assert "github.ref == 'refs/heads/main'" in save["if"]
    assert f"steps.{restore_id}.outputs.cache-hit != 'true'" in save["if"]
    assert f"steps.{prune_id}.outputs.save == 'true'" in save["if"]
    assert save["with"]["path"] == "${{ runner.temp }}/nix-cache"
    assert save["with"]["key"] == f"${{{{ steps.{restore_id}.outputs.cache-primary-key }}}}"


def test_build_and_update_signature_save_before_upload_and_publish():
    jobs = load_workflow()["jobs"]
    build_steps = jobs["build"]["steps"]
    save_idx = step_index(build_steps, lambda s: "actions/cache/save@" in str(s.get("uses", "")))
    upload_idx = step_index(
        build_steps, lambda s: "actions/upload-artifact@" in str(s.get("uses", ""))
    )
    publish_idx = step_index(build_steps, lambda s: s.get("name") == "Publish")
    assert save_idx < upload_idx < publish_idx

    upd_steps = jobs["update-signature"]["steps"]
    upd_save_idx = step_index(upd_steps, lambda s: "actions/cache/save@" in str(s.get("uses", "")))
    upd_upload_idx = step_index(
        upd_steps, lambda s: "actions/upload-artifact@" in str(s.get("uses", ""))
    )
    assert upd_save_idx < upd_upload_idx


def test_no_run_step_in_build_icefish_uses_template_syntax():
    doc = load_workflow()
    for job_name, job in doc["jobs"].items():
        for step in job.get("steps") or []:
            run = str(step.get("run", ""))
            assert "${{" not in run, (
                f"{job_name} step {step.get('name')!r} uses template syntax in run:"
            )


def test_build_icefish_lines_respect_150_char_yamllint_limit():
    long_lines = [
        (lineno, len(line), line)
        for lineno, line in enumerate(WORKFLOW.read_text(encoding="utf-8").splitlines(), 1)
        if len(line) > 150 and "secrets.COSIGN_" not in line
    ]
    assert long_lines == [], f"lines exceeding 150 chars: {long_lines}"


def test_cached_legs_aggregate_budget_within_actions_cache_limit():
    doc = load_workflow()
    jobs = doc["jobs"]
    actual_cached_jobs = {
        name
        for name, job in jobs.items()
        if any("actions/cache" in str(step.get("uses", "")) for step in (job.get("steps") or []))
    }
    assert actual_cached_jobs == set(CACHED_JOBS)

    flavors = json.loads(subprocess.check_output([sys.executable, str(FLAVORS_SCRIPT)], text=True))
    package_legs = len(jobs["packages"]["strategy"]["matrix"]["package"])
    build_legs = len(flavors)
    update_signature_legs = 1
    total_legs = package_legs + build_legs + update_signature_legs

    # Previous key generations are retained by GitHub Actions (7 days unused / 10 GiB LRU);
    # keep at least 4 full generations within the 10 GiB repository cache limit.
    max_bytes = load_prune_module().DEFAULT_MAX_BYTES
    assert total_legs * max_bytes * 4 <= ACTIONS_CACHE_LIMIT_BYTES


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
    calls = (
        [line.split() for line in log.read_text(encoding="utf-8").splitlines()]
        if log.exists()
        else []
    )
    return proc, calls


def test_hook_is_executable():
    assert HOOK.is_file()
    assert os.access(HOOK, os.X_OK)


def test_prune_script_is_executable():
    assert PRUNE_SCRIPT.is_file()
    assert os.access(PRUNE_SCRIPT, os.X_OK)


def test_hook_adds_nix_profile_to_path_and_copies_with_zstd_and_chmod(tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    pkg = tmp_path / "abcdef-fishermand-0.1.0"
    pkg.mkdir()
    (pkg / "bin").mkdir()
    (pkg / "bin/fishermand").write_text("binary", encoding="utf-8")

    proc, calls = run_hook(tmp_path, [pkg], cache_dir=cache_dir, nix_in_profile=True)
    assert proc.returncode == 0, proc.stderr
    assert calls == [
        ["copy", "--no-recursive", "--to", f"file://{cache_dir}?compression=zstd", str(pkg)]
    ]

    mode = stat.S_IMODE((cache_dir / "sample.narinfo").stat().st_mode)
    assert mode & stat.S_IROTH, f"expected world-readable narinfo, got {oct(mode)}"
    nar_mode = stat.S_IMODE((cache_dir / "nar").stat().st_mode)
    assert nar_mode & stat.S_IXOTH, f"expected world-traversable dir, got {oct(nar_mode)}"


def test_hook_uses_no_recursive_so_closures_do_not_bypass_filters(tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    driver = tmp_path / "abcdef-nixos-test-driver"
    driver.write_text("wrapper", encoding="utf-8")

    proc, calls = run_hook(tmp_path, [driver], cache_dir=cache_dir)
    assert proc.returncode == 0, proc.stderr
    assert len(calls) == 1
    assert "--no-recursive" in calls[0]
    assert calls[0].index("--no-recursive") < calls[0].index("--to")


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
    assert calls == [
        ["copy", "--no-recursive", "--to", f"file://{cache_dir}?compression=zstd", str(pkg)]
    ]


@pytest.mark.parametrize("name", [
    "aaaa-icefish-gnome-oci",
    "aaaa-icefish-oci-layers",
    "aaaa-foo-oci-config",
    "aaaa-bootc-image",
    "aaaa-bootcImage",
    "aaaa-icefish-image-layers",
    "aaaa-foo-image-root",
    "aaaa-image.raw",
    "aaaa-nixos-disk-image-x86_64",
    "aaaa-archive.tar",
    "aaaa-archive.tar.gz",
    "aaaa-archive.tar.zst",
    "aaaa-archive.tarball",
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
    assert calls == [
        ["copy", "--no-recursive", "--to", f"file://{cache_dir}?compression=zstd", str(kept)]
    ]


@pytest.mark.parametrize("name", [
    "bbbb-remora-0.1.0",
    "bbbb-fishermand-0.1.0",
    "bbbb-gnome-setup-1.0",
    "bbbb-medium-payload-gnome-1.0",
    "bbbb-tuna-desktop-1.0",
])
def test_hook_does_not_skip_normal_packages(tmp_path, name):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    pkg = tmp_path / name
    pkg.write_text("pkg", encoding="utf-8")

    proc, calls = run_hook(tmp_path, [pkg], cache_dir=cache_dir)
    assert proc.returncode == 0
    assert calls == [
        ["copy", "--no-recursive", "--to", f"file://{cache_dir}?compression=zstd", str(pkg)]
    ]


def test_hook_skips_files_strictly_over_prune_default_max_bytes(tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    max_bytes = load_prune_module().DEFAULT_MAX_BYTES

    exact = tmp_path / "exact-max-bytes"
    with exact.open("wb") as f:
        f.truncate(max_bytes)

    over_file = tmp_path / "over-max-bytes-file"
    with over_file.open("wb") as f:
        f.truncate(max_bytes + 1)

    over_dir = tmp_path / "over-max-bytes-dir"
    over_dir.mkdir()
    with (over_dir / "big.blob").open("wb") as f:
        f.truncate(max_bytes + 1)

    proc, calls = run_hook(tmp_path, [exact, over_file, over_dir], cache_dir=cache_dir)
    assert proc.returncode == 0
    assert calls == [
        ["copy", "--no-recursive", "--to", f"file://{cache_dir}?compression=zstd", str(exact)]
    ]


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


# ── icefish/ci/nix_cache_prune.py ────────────────────────────────────────────


def _write_nar_entry(
    cache_dir: Path, name: str, nar_name: str, payload: bytes, mtime: float
) -> tuple[Path, Path]:
    nar_dir = cache_dir / "nar"
    nar_dir.mkdir(parents=True, exist_ok=True)
    nar_path = nar_dir / nar_name
    nar_path.write_bytes(payload)
    narinfo_path = cache_dir / f"{name}.narinfo"
    narinfo_path.write_text(
        f"StorePath: /nix/store/{name}\nURL: nar/{nar_name}\nCompression: zstd\n",
        encoding="utf-8",
    )
    os.utime(narinfo_path, (mtime, mtime))
    return narinfo_path, nar_path


def _run_prune_cli(
    subcmd: str,
    cache_dir: Path,
    before_file: Path,
    output_file: Path,
    max_bytes: int | None = None,
):
    cmd = [
        sys.executable,
        str(PRUNE_SCRIPT),
        subcmd,
        "--cache-dir",
        str(cache_dir),
        "--before",
        str(before_file),
    ]
    if subcmd == "prune":
        cmd.extend(["--github-output", str(output_file)])
        if max_bytes is not None:
            cmd.extend(["--max-bytes", str(max_bytes)])
    return subprocess.run(cmd, capture_output=True, text=True, check=True)


def test_prune_default_max_bytes_is_128_mib():
    mod = load_prune_module()
    assert mod.DEFAULT_MAX_BYTES == 128 * 1024 * 1024


def test_prune_skips_save_when_no_new_narinfo_added(tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    (cache_dir / "nix-cache-info").write_text("StoreDir: /nix/store\n", encoding="utf-8")
    narinfo, nar = _write_nar_entry(cache_dir, "old1", "old1.nar.zst", b"x" * 100, 1000.0)
    before = tmp_path / "before.txt"
    gh_out = tmp_path / "github_output.txt"

    _run_prune_cli("snapshot", cache_dir, before, gh_out)
    _run_prune_cli("prune", cache_dir, before, gh_out, max_bytes=1024)

    assert "save=false" in gh_out.read_text(encoding="utf-8").splitlines()
    assert narinfo.exists() and nar.exists()


def test_prune_skips_save_when_cache_dir_missing_or_empty(tmp_path):
    missing = tmp_path / "missing"
    before = tmp_path / "before.txt"
    gh_out = tmp_path / "github_output.txt"

    _run_prune_cli("prune", missing, before, gh_out, max_bytes=1024)
    assert "save=false" in gh_out.read_text(encoding="utf-8").splitlines()


def test_prune_evicts_oldest_entries_keeps_new_and_shared_nars_and_removes_orphans(tmp_path):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    cache_info = cache_dir / "nix-cache-info"
    cache_info.write_text("StoreDir: /nix/store\n", encoding="utf-8")

    old1_info, old1_nar = _write_nar_entry(cache_dir, "old1", "old1.nar.zst", b"a" * 300, 100.0)
    old2_info, shared_nar = _write_nar_entry(cache_dir, "old2", "shared.nar.zst", b"b" * 300, 200.0)
    orphan = cache_dir / "nar" / "orphan.nar.zst"
    orphan.write_bytes(b"z" * 400)

    before = tmp_path / "before.txt"
    gh_out = tmp_path / "github_output.txt"
    _run_prune_cli("snapshot", cache_dir, before, gh_out)

    # New run adds a path whose narinfo shares shared.nar.zst and another brand new path.
    new1_info, _ = _write_nar_entry(cache_dir, "new1", "shared.nar.zst", b"b" * 300, 150.0)
    new2_info, new2_nar = _write_nar_entry(cache_dir, "new2", "new2.nar.zst", b"c" * 300, 300.0)

    # Budget allows ~700 bytes (covers nix-cache-info + shared_nar + new2_nar + narinfos,
    # forcing old1 and old2 to be evicted and orphan removed).
    _run_prune_cli("prune", cache_dir, before, gh_out, max_bytes=800)

    assert "save=true" in gh_out.read_text(encoding="utf-8").splitlines()
    assert cache_info.exists()
    assert not orphan.exists()
    assert not old1_info.exists() and not old1_nar.exists()
    assert not old2_info.exists()
    # shared.nar.zst is still referenced by new1_info so it must remain.
    assert new1_info.exists() and shared_nar.exists()
    assert new2_info.exists() and new2_nar.exists()
    total_size = sum(p.stat().st_size for p in cache_dir.rglob("*") if p.is_file())
    assert total_size <= 800
