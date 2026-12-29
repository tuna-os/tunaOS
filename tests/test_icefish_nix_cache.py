"""Unit tests for the Icefish Nix binary cache hook, prune, workflow config, docs, and VISION."""
from __future__ import annotations

import fnmatch
import http.server
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlparse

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
    links = set(re.findall(r"\]\(([^)#]+)\)", text))
    for rel in ("ci/nix-cache-hook.sh", "ci/nix_cache_prune.py"):
        assert rel in links, f"icefish/README.md missing markdown link to {rel}"
        target = (ICEFISH_README.parent / rel).resolve()
        assert target.is_file(), f"icefish/README.md link target does not exist: {target}"
    jobs = dict(_parse_workflow_jobs_text(WORKFLOW.read_text(encoding="utf-8")))
    assert "cleanup-nix-cache" in jobs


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


def _flake_input_paths() -> list[str]:
    """Derive every repository path reference read by flake.nix."""
    text = FLAKE.read_text(encoding="utf-8")
    paths: set[str] = set()
    for match in re.finditer(r"\./([A-Za-z0-9_./*-]+)", text):
        rel = match.group(1).rstrip("/")
        # `root = ./.` and `root = ./icefish` are fileset roots, not whole-tree inputs.
        if rel in (".", "icefish"):
            continue
        paths.add(rel)
    return sorted(paths)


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
    # Every path read by flake.nix (icefish/, build_scripts/, system_files/,
    # installer-medium/, tunaos.toml) plus flake.lock and flake.nix must be
    # covered by hashFiles(...).
    hash_match = re.search(r"hashFiles\(([^)]+)\)", key)
    assert hash_match is not None, f"{job_name}: key has no hashFiles(...): {key}"
    key_patterns = re.findall(r"'([^']+)'", hash_match.group(1))
    for required_file in ("flake.lock", "flake.nix"):
        assert required_file in key_patterns, (
            f"{job_name}: key hashFiles misses {required_file}: {key_patterns}"
        )
    flake_inputs = _flake_input_paths()
    assert "tunaos.toml" in flake_inputs
    assert "icefish/keys" in flake_inputs
    assert any(p.startswith("system_files/") for p in flake_inputs)
    assert any(p.startswith("build_scripts/") for p in flake_inputs)
    for rel_path in flake_inputs:
        target = ROOT / rel_path
        sample = f"{rel_path}/sentinel" if target.is_dir() else rel_path
        assert any(fnmatch.fnmatchcase(sample, pat) for pat in key_patterns), (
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
    assert init_step.get("continue-on-error") is True
    assert "${{" not in init_step["run"]
    assert "::warning::" in init_step["run"]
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
    assert prune.get("continue-on-error") is True
    assert "::warning::" in str(prune.get("run", ""))
    assert "success()" in prune["if"]
    assert "github.ref == 'refs/heads/main'" in prune["if"]
    assert f"steps.{restore_id}.outputs.cache-hit != 'true'" in prune["if"]

    save = steps[save_idx]
    assert save.get("continue-on-error") is True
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


def _parse_workflow_jobs_text(text: str) -> list[tuple[str, str]]:
    """Parse 2-space job keys and their raw text blocks under `jobs:` without PyYAML."""
    lines = text.splitlines()
    in_jobs = False
    current_name: str | None = None
    current_lines: list[str] = []
    parsed: list[tuple[str, str]] = []

    for line in lines:
        if not in_jobs:
            if re.match(r"^jobs:\s*(?:#.*)?$", line):
                in_jobs = True
            continue
        if re.match(r"^[^\s#]", line):
            break
        match = re.match(r"^  ([A-Za-z0-9_-]+):\s*(?:#.*)?$", line)
        if match:
            if current_name is not None:
                parsed.append((current_name, "\n".join(current_lines)))
            current_name = match.group(1)
            current_lines = [line]
        elif current_name is not None:
            current_lines.append(line)

    if current_name is not None:
        parsed.append((current_name, "\n".join(current_lines)))
    return parsed


def test_build_icefish_job_keys_are_unique_and_publish_stays_in_build():
    parsed = _parse_workflow_jobs_text(WORKFLOW.read_text(encoding="utf-8"))
    job_names = [name for name, _ in parsed]
    assert job_names, "expected at least one job under jobs:"

    duplicates = sorted({name for name in job_names if job_names.count(name) > 1})
    assert duplicates == [], f"duplicate job keys under jobs:: {duplicates}"

    assert job_names.count("cleanup-nix-cache") == 1
    assert job_names.index("niri-gpu") < job_names.index("cleanup-nix-cache")
    assert job_names.index("build") < job_names.index("update-signature")

    jobs_by_name = dict(parsed)
    build_block = jobs_by_name["build"]
    cleanup_block = jobs_by_name["cleanup-nix-cache"]
    for token in ("sigstore/cosign-installer", "Publish", "COSIGN_PRIVATE_KEY", "COSIGN_PASSWORD"):
        assert token in build_block, f"expected {token!r} inside build job before update-signature"
        assert token not in cleanup_block, f"unexpected {token!r} inside cleanup-nix-cache job"
    assert build_block.index("sigstore/cosign-installer") < build_block.index("Publish")


def _split_job_steps_text(job_block: str) -> list[str]:
    """Split a raw job block into individual 6-space-indented step blocks without PyYAML."""
    steps: list[str] = []
    current: list[str] = []
    in_steps = False
    for line in job_block.splitlines():
        if not in_steps:
            if re.match(r"^    steps:\s*(?:#.*)?$", line):
                in_steps = True
            continue
        if re.match(r"^    [^\s#-]", line):
            break
        if re.match(r"^      - ", line):
            if current:
                steps.append("\n".join(current))
            current = [line]
        elif current:
            current.append(line)
    if current:
        steps.append("\n".join(current))
    return steps


def test_nix_cache_housekeeping_steps_are_non_blocking_and_warn_on_failure():
    jobs = dict(_parse_workflow_jobs_text(WORKFLOW.read_text(encoding="utf-8")))
    for job_name in CACHED_JOBS:
        steps = _split_job_steps_text(jobs[job_name])
        init_steps = [s for s in steps if "nix_cache_prune.py snapshot" in s]
        prune_steps = [s for s in steps if "nix_cache_prune.py prune" in s]
        save_steps = [s for s in steps if "actions/cache/save@" in s]
        assert len(init_steps) == 1, f"{job_name}: expected one snapshot step"
        assert len(prune_steps) == 1, f"{job_name}: expected one prune step"
        assert len(save_steps) == 1, f"{job_name}: expected one save step"
        for label, step_block in (
            ("snapshot", init_steps[0]),
            ("prune", prune_steps[0]),
        ):
            assert re.search(r"^\s+continue-on-error:\s*true\s*$", step_block, re.MULTILINE), (
                f"{job_name} {label} step must set continue-on-error: true"
            )
            assert "::warning::" in step_block, (
                f"{job_name} {label} step must emit a ::warning:: annotation on failure"
            )
        assert re.search(r"^\s+continue-on-error:\s*true\s*$", save_steps[0], re.MULTILINE), (
            f"{job_name} save step must set continue-on-error: true"
        )

    cleanup_steps = _split_job_steps_text(jobs["cleanup-nix-cache"])
    gc_steps = [s for s in cleanup_steps if "nix_cache_prune.py gc-remote" in s]
    assert len(gc_steps) == 1, "cleanup-nix-cache: expected one gc-remote step"
    assert re.search(r"^\s+continue-on-error:\s*true\s*$", gc_steps[0], re.MULTILINE), (
        "cleanup-nix-cache gc-remote step must set continue-on-error: true"
    )
    assert "::warning::" in gc_steps[0], (
        "cleanup-nix-cache gc-remote step must emit a ::warning:: annotation on failure"
    )


def test_old_cache_generations_are_deleted_by_cleanup_job_within_actions_cache_limit():
    doc = load_workflow()
    jobs = doc["jobs"]
    actual_cached_jobs = {
        name
        for name, job in jobs.items()
        if any("actions/cache" in str(step.get("uses", "")) for step in (job.get("steps") or []))
    }
    assert actual_cached_jobs == set(CACHED_JOBS)

    # Only the push/main-only cleanup job holds actions: write; PR-reachable jobs stay read-only.
    assert "cleanup-nix-cache" in jobs
    cleanup = jobs["cleanup-nix-cache"]
    assert set(cleanup["needs"]) == set(CACHED_JOBS)
    cond = str(cleanup["if"])
    assert "!cancelled()" in cond
    assert "github.event_name != 'pull_request'" in cond
    assert "github.ref == 'refs/heads/main'" in cond
    assert "||" not in cond
    assert cleanup["permissions"] == {"contents": "read", "actions": "write"}
    for job_name, job in jobs.items():
        if job_name != "cleanup-nix-cache":
            assert (job.get("permissions") or {}).get("actions") != "write", (
                f"{job_name} should not hold actions: write"
            )
    gc_step = next(
        step for step in cleanup["steps"]
        if "nix_cache_prune.py gc-remote" in str(step.get("run", ""))
    )
    assert gc_step.get("continue-on-error") is True
    assert "::warning::" in str(gc_step.get("run", ""))
    assert gc_step["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert gc_step["env"]["GITHUB_REPOSITORY"] == "${{ github.repository }}"

    flavors = json.loads(subprocess.check_output([sys.executable, str(FLAVORS_SCRIPT)], text=True))
    package_legs = len(jobs["packages"]["strategy"]["matrix"]["package"])
    build_legs = len(flavors)
    update_signature_legs = 1
    total_legs = package_legs + build_legs + update_signature_legs

    mod = load_prune_module()
    assert mod.DEFAULT_KEEP_GENERATIONS == 1
    # Steady state retains at most DEFAULT_KEEP_GENERATIONS (1) entry per leg.
    assert (
        total_legs * mod.DEFAULT_MAX_BYTES * mod.DEFAULT_KEEP_GENERATIONS
        <= ACTIONS_CACHE_LIMIT_BYTES
    )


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


# Image outputs of this flake (`<brand>-<name>-oci`) and of the pinned
# nixos-bootc module (`nixos-bootc-image-*`, `nixos.tar`), then file suffixes.
@pytest.mark.parametrize("name", [
    "aaaa-icefish-gnome-oci",
    "aaaa-icefish-base-loop-debug-oci",
    "aaaa-frostfish-base-oci",
    "aaaa-nixos-bootc-image-26.05.20261201.abcdef-x86_64-linux",
    "aaaa-nixos.tar",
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
    # Names that merely contain "-image", "-oci", "-bootcImage" or ".tar".
    "bbbb-imagemagick-7.1",
    "bbbb-python3.12-imageio-2.37",
    "bbbb-perl5.40-Image-ExifTool-13.0",
    "bbbb-container-image-proxy-0.7",
    "bbbb-ocimarker-1.0",
    "bbbb-oci-cli-3.0",
    "bbbb-nixos-bootc-boot",
    "bbbb-nixos-bootc-digest-26.05-x86_64-linux",
    "bbbb-unit-multi-user.target",
    "bbbb-unit-bootc-root-setup.target",
    "bbbb-foo.tarsum-1.0",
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


def test_prune_default_keep_generations_is_1():
    mod = load_prune_module()
    assert mod.DEFAULT_KEEP_GENERATIONS == 1


def _start_fake_cache_api(caches: list[dict], *, delete_status_by_id: dict[int, int] | None = None):
    deleted_ids: list[int] = []
    requests: list[tuple[str, str]] = []
    delete_status_by_id = delete_status_by_id or {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            requests.append(("GET", self.path))
            parsed = urlparse(self.path)
            if parsed.path != "/repos/tuna-os/tunaos/actions/caches":
                self.send_response(404)
                self.end_headers()
                return
            qs = parse_qs(parsed.query)
            ref = qs.get("ref", [None])[0]
            key_prefix = qs.get("key", [""])[0]
            per_page = int(qs.get("per_page", ["100"])[0])
            page = int(qs.get("page", ["1"])[0])
            filtered = [
                c for c in caches
                if (ref is None or c.get("ref") == ref)
                and str(c.get("key", "")).startswith(key_prefix)
            ]
            start = (page - 1) * per_page
            batch = filtered[start:start + per_page]
            body = json.dumps({"total_count": len(filtered), "actions_caches": batch}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_DELETE(self):
            requests.append(("DELETE", self.path))
            prefix = "/repos/tuna-os/tunaos/actions/caches/"
            if not self.path.startswith(prefix):
                self.send_response(404)
                self.end_headers()
                return
            cache_id = int(self.path[len(prefix):])
            status = delete_status_by_id.get(cache_id, 204)
            if status == 204:
                deleted_ids.append(cache_id)
            self.send_response(status)
            self.end_headers()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, deleted_ids, requests


def test_gc_remote_keeps_newest_per_leg_paginates_and_ignores_other_keys_and_refs():
    h1 = "a" * 64
    h2 = "b" * 64
    h3 = "c" * 64
    # Build >100 entries to exercise pagination across multiple pages.
    caches = [
        {"id": 1, "ref": "refs/heads/main", "key": f"icefish-nix-Linux-X64-build-gnome-{h1}",
         "created_at": "2026-12-28T01:00:00Z"},
        {"id": 2, "ref": "refs/heads/main", "key": f"icefish-nix-Linux-X64-build-gnome-{h3}",
         "created_at": "2026-12-29T01:00:00Z"},
        {"id": 3, "ref": "refs/heads/main", "key": f"icefish-nix-Linux-X64-build-gnome-{h2}",
         "created_at": "2026-12-28T12:00:00Z"},
        {"id": 4, "ref": "refs/heads/main", "key": f"icefish-nix-Linux-X64-packages-remora-{h1}",
         "created_at": "2026-12-28T01:00:00Z"},
        {"id": 5, "ref": "refs/heads/main", "key": f"icefish-nix-Linux-X64-packages-remora-{h2}",
         "created_at": "2026-12-29T01:00:00Z"},
        # Unrelated workflow cache and non-main ref must never be deleted.
        {"id": 900, "ref": "refs/heads/main", "key": f"lint-tools-v2-Linux-X64-{h1}",
         "created_at": "2026-12-01T00:00:00Z"},
        {"id": 901, "ref": "refs/pull/123/merge", "key": f"icefish-nix-Linux-X64-build-gnome-{h1}",
         "created_at": "2026-12-01T00:00:00Z"},
    ]
    for idx in range(105):
        caches.append({
            "id": 100 + idx,
            "ref": "refs/heads/main",
            "key": f"icefish-nix-Linux-X64-build-base-{idx:064x}",
            "created_at": f"2026-12-20T00:{idx // 60:02d}:{idx % 60:02d}Z",
        })

    server, deleted_ids, requests = _start_fake_cache_api(caches)
    try:
        env = {
            **os.environ,
            "GH_TOKEN": "test-token",
            "GITHUB_REPOSITORY": "tuna-os/tunaos",
            "GITHUB_API_URL": f"http://127.0.0.1:{server.server_port}",
        }
        proc = subprocess.run(
            [sys.executable, str(PRUNE_SCRIPT), "gc-remote"],
            env=env, capture_output=True, text=True, check=False,
        )
    finally:
        server.shutdown()
        server.server_close()

    assert proc.returncode == 0, proc.stderr
    # Kept: gnome id=2 (newest), remora id=5 (newest), base id=204 (idx=104 newest), plus 900/901.
    expected_deleted = {1, 3, 4} | set(range(100, 204))
    assert set(deleted_ids) == expected_deleted
    assert 900 not in deleted_ids
    assert 901 not in deleted_ids
    get_requests = [p for m, p in requests if m == "GET"]
    assert len(get_requests) >= 2


def test_gc_remote_ignores_404_on_delete_and_fails_on_api_error():
    h1 = "a" * 64
    h2 = "b" * 64
    caches = [
        {"id": 10, "ref": "refs/heads/main", "key": f"icefish-nix-Linux-X64-update-signature-{h1}",
         "created_at": "2026-12-28T01:00:00Z"},
        {"id": 11, "ref": "refs/heads/main", "key": f"icefish-nix-Linux-X64-update-signature-{h2}",
         "created_at": "2026-12-29T01:00:00Z"},
    ]

    # 404 on DELETE (already LRU-evicted) succeeds cleanly.
    server_404, _, _ = _start_fake_cache_api(caches, delete_status_by_id={10: 404})
    try:
        env = {
            **os.environ,
            "GH_TOKEN": "test-token",
            "GITHUB_REPOSITORY": "tuna-os/tunaos",
            "GITHUB_API_URL": f"http://127.0.0.1:{server_404.server_port}",
        }
        proc_ok = subprocess.run(
            [sys.executable, str(PRUNE_SCRIPT), "gc-remote"],
            env=env, capture_output=True, text=True, check=False,
        )
    finally:
        server_404.shutdown()
        server_404.server_close()
    assert proc_ok.returncode == 0, proc_ok.stderr

    # 403 on DELETE returns non-zero.
    server_403, _, _ = _start_fake_cache_api(caches, delete_status_by_id={10: 403})
    try:
        env = {
            **os.environ,
            "GH_TOKEN": "test-token",
            "GITHUB_REPOSITORY": "tuna-os/tunaos",
            "GITHUB_API_URL": f"http://127.0.0.1:{server_403.server_port}",
        }
        proc_err = subprocess.run(
            [sys.executable, str(PRUNE_SCRIPT), "gc-remote"],
            env=env, capture_output=True, text=True, check=False,
        )
    finally:
        server_403.shutdown()
        server_403.server_close()
    assert proc_err.returncode != 0
