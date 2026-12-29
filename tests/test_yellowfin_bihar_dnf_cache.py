"""Tests for the yellowfin bihar per-slot DNF package cache wiring (#5878).

Covers both paths required by #5878:
- When CI_DNF_CACHEDIR is unset (hosted builds), the build command, chunkah
  arguments, and dnf invocation path are unchanged.
- When CI_DNF_CACHEDIR is set for yellowfin, scripts/build-image-inner.sh
  bind-mounts it outside /var at /run/ci-dnf-cache for the primary build,
  prunes that mountpoint in chunkah, does not pass the mount to
  Containerfile.final, and build_scripts/lib.sh + build_scripts/ci-dnf-bin/dnf
  configure dnf with --setopt=cachedir=... and --setopt=keepcache=1 (except on
  `dnf clean all` and metadata/version queries).
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INNER = ROOT / "scripts" / "build-image-inner.sh"
REUSABLE_WORKFLOW = ROOT / ".github" / "workflows" / "reusable-build-image.yml"
LIB_SH = ROOT / "build_scripts" / "lib.sh"
DNF_WRAPPER = ROOT / "build_scripts" / "ci-dnf-bin" / "dnf"


def _copy_build_context(tmp_path: Path) -> Path:
    context = tmp_path / "context"
    tracked = subprocess.check_output(["git", "-C", str(ROOT), "ls-files", "-z"], text=True).split("\0")
    for relative in filter(None, tracked):
        if relative.split("/", 1)[0] in {
            "docs",
            "tests",
            "_upstream-snapshots",
            "system_files",
            "live-iso",
            ".spektacular",
        }:
            continue
        source = ROOT / relative
        if source.is_dir():
            continue
        (context / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, context / relative, follow_symlinks=False)
    subprocess.run(["git", "init", "-q", str(context)], check=True)
    subprocess.run(["git", "-C", str(context), "add", "--all"], check=True)
    return context


def _install_tool_stubs(binaries: Path, log: Path) -> None:
    builder_stub = r"""#!/bin/bash
printf "CALL %s" "$(basename "$0")" >>"$BUILDER_LOG"
for arg in "$@"; do
  printf "\t%s" "$arg" >>"$BUILDER_LOG"
done
printf "\n" >>"$BUILDER_LOG"
case "$1" in
create) echo stub-container ;;
cp) echo 'Error: "/etc/hostname" could not be found on container: no such file or directory' >&2; exit 1 ;;
load) echo "Loaded image: sha256:deadbeef" ;;
run)
  # chunkah_attempt passes a shell script after sh -c; record the rendered
  # script body too so tests can verify --prune arguments.
  for arg in "$@"; do
    if [[ "$arg" == *"chunkah build"* ]]; then
      printf "CHUNKAH_SCRIPT\t%s\n" "$(printf '%s' "$arg" | base64 | tr -d '\n')" >>"$BUILDER_LOG"
    fi
  done
  # Simulate chunkah writing out.ociarchive as a valid tar with oci-layout.
  out_dir=""
  for arg in "$@"; do
    case "$arg" in
    *:/run/out:Z) out_dir="${arg%%:/run/out:Z}" ;;
    esac
  done
  if [[ -n "$out_dir" ]]; then
    mkdir -p "$out_dir/oci_tmp"
    printf '{"imageLayoutVersion":"1.0.0"}\n' >"$out_dir/oci_tmp/oci-layout"
    tar -cf "$out_dir/out.ociarchive" -C "$out_dir/oci_tmp" oci-layout
    rm -rf "$out_dir/oci_tmp"
  fi
  ;;
esac
"""
    for name in ("podman", "buildah"):
        tool = binaries / name
        tool.write_text(builder_stub, encoding="utf-8")
        tool.chmod(0o755)

    # Stub curl for the ghcr-repo-shim /healthz check so the test doesn't
    # spawn a background HTTP listener.
    curl_stub = binaries / "curl"
    curl_stub.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
    curl_stub.chmod(0o755)

    # If yq is absent in a minimal test environment, provide a deterministic
    # stub for the metadata lookups build-image-inner.sh performs.
    if shutil.which("yq") is None:
        yq_stub = binaries / "yq"
        yq_stub.write_text(
            """#!/usr/bin/env python3
import sys

expr = sys.argv[-2] if len(sys.argv) >= 3 else ""
if "publish.registry" in expr or "publish.namespace" in expr:
    print("")
elif ".registries." in expr:
    print("ghcr.io")
elif ".registry" in expr:
    print("ghcr")
elif ".path" in expr:
    print("example/stub")
elif ".tag" in expr:
    print("latest")
elif ".digest" in expr:
    print("sha256:" + "0" * 64)
elif ".image" in expr:
    print("ghcr.io/example/stub")
elif ".downloads." in expr:
    print("1.0.0")
elif ".akmods" in expr:
    print("ublue-os")
elif ".publish_name" in expr or ".id" in expr:
    print("yellowfin")
else:
    print("")
""",
            encoding="utf-8",
        )
        yq_stub.chmod(0o755)


def _run_inner(
    context: Path,
    binaries: Path,
    log: Path,
    *,
    variant: str = "yellowfin",
    containerfile: str = "Containerfile.el10",
    is_ci: str = "1",
    skip_rechunk: str = "1",
    ci_dnf_cachedir: str | None = None,
) -> subprocess.CompletedProcess[str]:
    log.write_text("", encoding="utf-8")
    env = {
        **os.environ,
        "BUILDER_LOG": str(log),
        "PATH": f"{binaries}{os.pathsep}{os.environ['PATH']}",
        "IMAGE_TAG": f"localhost/acme/{variant}:gnome",
        "VARIANT": variant,
        "PUBLIC_IMAGE_NAME": variant,
        "CONTAINERFILE": containerfile,
        "BASE_IMAGE": "localhost/base:1",
        "PLATFORM": "linux/amd64",
        "DESKTOP_FLAVOR": "gnome",
        "TUNAOS_IMAGE_FLAVOR": "gnome",
        "ENABLE_HWE": "0",
        "ENABLE_NVIDIA": "0",
        "ENABLE_ASAHI": "0",
        "ENABLE_SSHD": "0",
        "IMAGE_REGISTRY": "localhost",
        "REPO_ORGANIZATION": "acme",
        "USE_CACHE": "0",
        "IS_CI": is_ci,
        "SKIP_RECHUNK": skip_rechunk,
        "SKIP_SUBMODULES": "1",
        "TUNAOS_REPO_SHIM_HOST": "127.0.0.1",
        "CHUNKAH_IMAGE": "localhost/chunkah:test",
    }
    env.pop("TUNAOS_BUILD_CONFIG", None)
    env.pop("COREOS_STABLE_VERSION", None)
    if ci_dnf_cachedir is None:
        env.pop("CI_DNF_CACHEDIR", None)
    else:
        env["CI_DNF_CACHEDIR"] = ci_dnf_cachedir

    return subprocess.run(
        ["bash", "scripts/build-image-inner.sh"],
        cwd=context,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def _recorded_calls(log: Path) -> list[list[str]]:
    calls = []
    for line in log.read_text(encoding="utf-8").splitlines():
        if line.startswith("CALL "):
            parts = line.split("\t")
            tool = parts[0].removeprefix("CALL ")
            calls.append([tool, *parts[1:]])
    return calls


def _recorded_chunkah_scripts(log: Path) -> list[str]:
    scripts = []
    for line in log.read_text(encoding="utf-8").splitlines():
        if line.startswith("CHUNKAH_SCRIPT\t"):
            encoded = line.removeprefix("CHUNKAH_SCRIPT\t")
            scripts.append(base64.b64decode(encoded).decode("utf-8"))
    return scripts


def _extract_podman_env(podman_run_args: list[str]) -> dict[str, str]:
    extracted: dict[str, str] = {}
    i = 0
    while i < len(podman_run_args):
        arg = podman_run_args[i]
        if arg == "-e" and i + 1 < len(podman_run_args):
            spec = podman_run_args[i + 1]
            key, _, val = spec.partition("=")
            if _:
                extracted[key] = val
            i += 2
            continue
        if arg.startswith("-e") and "=" in arg[2:]:
            key, _, val = arg[2:].partition("=")
            extracted[key] = val
        i += 1
    return extracted


def _run_chunkah_script(
    tmp_path: Path,
    script: str,
    podman_run_args: list[str],
    *,
    has_rpmdb: bool,
) -> list[list[str]]:
    """Execute the recorded `sh -c` chunkah script against a stub `chunkah` binary."""
    label = "rpmdb" if has_rpmdb else "norpmdb"
    scratch = tmp_path / f"chunkah-exec-{label}"
    if scratch.exists():
        shutil.rmtree(scratch)
    chunkah_dir = scratch / "chunkah"
    tmp_rootfs = scratch / "tmp-rootfs"
    run_out = scratch / "run-out"
    stub_bin = scratch / "bin"
    chunkah_dir.mkdir(parents=True)
    run_out.mkdir(parents=True)
    stub_bin.mkdir(parents=True)
    if has_rpmdb:
        rpmdb = chunkah_dir / "usr" / "lib" / "sysimage" / "rpm"
        rpmdb.mkdir(parents=True)
        (rpmdb / "rpmdb.sqlite").write_text("rpmdb\n", encoding="utf-8")

    argv_log = scratch / "chunkah-argv.jsonl"
    stub_chunkah = stub_bin / "chunkah"
    stub_chunkah.write_text(
        """#!/usr/bin/env python3
import json
import os
import sys

with open(os.environ["CHUNKAH_ARGV_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
""",
        encoding="utf-8",
    )
    stub_chunkah.chmod(0o755)

    # Rewrite only the container mount paths so /var/lib/rpm, /sysroot/, and
    # /run/ci-dnf-cache remain exact in chunkah's argv.
    rewritten = (
        script.replace("/chunkah", str(chunkah_dir))
        .replace("/tmp/rootfs", str(tmp_rootfs))
        .replace("/run/out", str(run_out))
    )
    env = {
        "PATH": f"{stub_bin}{os.pathsep}{os.environ['PATH']}",
        "CHUNKAH_ARGV_LOG": str(argv_log),
        **_extract_podman_env(podman_run_args),
    }
    proc = subprocess.run(
        ["sh", "-c", rewritten],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return [json.loads(line) for line in argv_log.read_text(encoding="utf-8").splitlines()]


def _has_arg_pair(argv: list[str], flag: str, value: str) -> bool:
    return any(argv[i] == flag and argv[i + 1] == value for i in range(len(argv) - 1))


def test_unset_ci_dnf_cachedir_leaves_build_command_unchanged(tmp_path):
    context = _copy_build_context(tmp_path)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    log = tmp_path / "builder.log"
    _install_tool_stubs(binaries, log)

    result = _run_inner(context, binaries, log, variant="yellowfin", is_ci="1", skip_rechunk="0")
    assert result.returncode == 0, result.stderr

    calls = _recorded_calls(log)
    build_calls = [c for c in calls if c[0] == "buildah" and c[1] == "build"]
    assert len(build_calls) == 2
    for build in build_calls:
        assert "--volume" not in build
        assert not any("ci-dnf-cache" in arg for arg in build)
    chunkah_runs = [c for c in calls if c[0] == "podman" and c[1] == "run"]
    assert len(chunkah_runs) == 1
    assert not any("CHUNKAH_EXTRA_PRUNE" in arg or "ci-dnf-cache" in arg for arg in chunkah_runs[0])

    scripts = _recorded_chunkah_scripts(log)
    assert len(scripts) == 1
    for has_rpmdb in (True, False):
        chunkah_calls = _run_chunkah_script(tmp_path, scripts[0], chunkah_runs[0], has_rpmdb=has_rpmdb)
        assert len(chunkah_calls) == 1
        assert _has_arg_pair(chunkah_calls[0], "--prune", "/sysroot/")
        assert not any("ci-dnf-cache" in arg for arg in chunkah_calls[0])


def test_set_ci_dnf_cachedir_mounts_cache_outside_var_for_yellowfin(tmp_path):
    context = _copy_build_context(tmp_path)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    log = tmp_path / "builder.log"
    _install_tool_stubs(binaries, log)
    cache_dir = tmp_path / "cache" / "slot-0" / "dnf"
    cache_dir.mkdir(parents=True)

    result = _run_inner(
        context,
        binaries,
        log,
        variant="yellowfin",
        is_ci="1",
        skip_rechunk="0",
        ci_dnf_cachedir=str(cache_dir),
    )
    assert result.returncode == 0, result.stderr

    calls = _recorded_calls(log)
    build_calls = [c for c in calls if c[0] == "buildah" and c[1] == "build"]
    assert len(build_calls) == 2
    primary_build, final_build = build_calls

    assert "--volume" in primary_build
    vol_idx = primary_build.index("--volume")
    mount_spec = primary_build[vol_idx + 1]
    assert mount_spec == f"{cache_dir}:/run/ci-dnf-cache"
    target = mount_spec.split(":", 1)[1]
    assert not target.startswith("/var")

    # Containerfile.final must not receive the build-time dnf cache mount.
    assert "--volume" not in final_build

    # chunkah must prune the ephemeral mountpoint so the final image does not carry it,
    # on both the rpmdb and non-rpmdb branches of the recorded sh -c script.
    chunkah_runs = [c for c in calls if c[0] == "podman" and c[1] == "run"]
    assert len(chunkah_runs) == 1
    assert "CHUNKAH_EXTRA_PRUNE=--prune /run/ci-dnf-cache" in chunkah_runs[0]

    scripts = _recorded_chunkah_scripts(log)
    assert len(scripts) == 1
    for has_rpmdb in (True, False):
        chunkah_calls = _run_chunkah_script(tmp_path, scripts[0], chunkah_runs[0], has_rpmdb=has_rpmdb)
        assert len(chunkah_calls) == 1
        argv = chunkah_calls[0]
        assert argv[:2] == ["build", "--rootfs"]
        assert _has_arg_pair(argv, "--prune", "/sysroot/")
        assert _has_arg_pair(argv, "--prune", "/run/ci-dnf-cache")
        if not has_rpmdb:
            assert _has_arg_pair(argv, "--prune", "/var/lib/rpm")


def _build_scripts_hash(calls: list[list[str]]) -> str:
    primary_build = next(c for c in calls if c[0] == "buildah" and c[1] == "build")
    values = [
        arg.split("=", 1)[1]
        for arg in primary_build
        if arg.startswith("BUILD_SCRIPTS_HASH=")
    ]
    assert len(values) == 1, primary_build
    return values[0]


def test_build_scripts_hash_covers_the_dnf_wrapper(tmp_path):
    """The wrapper has no .sh suffix; an edit to it must still change the layer-cache key."""
    hashes = []
    for name, extra in (("before", None), ("same", None), ("after", "\n# changed wrapper behaviour\n")):
        root = tmp_path / name
        root.mkdir()
        context = _copy_build_context(root)
        if extra is not None:
            wrapper = context / "build_scripts" / "ci-dnf-bin" / "dnf"
            wrapper.write_text(wrapper.read_text(encoding="utf-8") + extra, encoding="utf-8")
        binaries = root / "bin"
        binaries.mkdir()
        log = root / "builder.log"
        _install_tool_stubs(binaries, log)
        result = _run_inner(context, binaries, log, variant="yellowfin", is_ci="1", skip_rechunk="1")
        assert result.returncode == 0, result.stderr
        hashes.append(_build_scripts_hash(_recorded_calls(log)))

    before, same, after = hashes
    assert before == same, "BUILD_SCRIPTS_HASH must be deterministic for identical build_scripts"
    assert after != before, "editing build_scripts/ci-dnf-bin/dnf must change BUILD_SCRIPTS_HASH"


def test_non_yellowfin_variant_ignores_ci_dnf_cachedir(tmp_path):
    context = _copy_build_context(tmp_path)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    log = tmp_path / "builder.log"
    _install_tool_stubs(binaries, log)
    cache_dir = tmp_path / "cache" / "slot-0" / "dnf"
    cache_dir.mkdir(parents=True)

    result = _run_inner(
        context,
        binaries,
        log,
        variant="albacore",
        is_ci="1",
        skip_rechunk="1",
        ci_dnf_cachedir=str(cache_dir),
    )
    assert result.returncode == 0, result.stderr

    calls = _recorded_calls(log)
    build_calls = [c for c in calls if c[0] == "buildah" and c[1] == "build"]
    assert len(build_calls) == 1
    assert "--volume" not in build_calls[0]


@pytest.mark.parametrize("bad_path", ["/var", "/var/cache/dnf", "relative/cache/dnf", "/"])
def test_invalid_ci_dnf_cachedir_is_rejected(tmp_path, bad_path):
    context = _copy_build_context(tmp_path)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    log = tmp_path / "builder.log"
    _install_tool_stubs(binaries, log)

    result = _run_inner(
        context,
        binaries,
        log,
        variant="yellowfin",
        is_ci="1",
        skip_rechunk="1",
        ci_dnf_cachedir=bad_path,
    )
    assert result.returncode != 0
    assert _recorded_calls(log) == []


def _lib_fixture(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    """Return (build_scripts, real_bin, dnf_log, real_dnf) for an isolated lib.sh."""
    real_bin = tmp_path / "real-bin"
    real_bin.mkdir()
    dnf_log = tmp_path / "dnf.log"
    real_dnf = real_bin / "dnf"
    real_dnf.write_text(
        """#!/usr/bin/env bash
printf '%s\\n' "$*" >>"$REAL_DNF_LOG"
""",
        encoding="utf-8",
    )
    real_dnf.chmod(0o755)

    # Set up isolated lib.sh + lib/ fixture so tunaos_detect_platform never reads host /etc.
    build_scripts = tmp_path / "build_scripts"
    shutil.copytree(ROOT / "build_scripts" / "lib", build_scripts / "lib")
    shutil.copytree(ROOT / "build_scripts" / "ci-dnf-bin", build_scripts / "ci-dnf-bin")
    (build_scripts / "lib.sh").write_text(LIB_SH.read_text(encoding="utf-8"), encoding="utf-8")

    os_release = tmp_path / "os-release"
    os_release.write_text("ID=almalinux\nVERSION_ID=10.0\n", encoding="utf-8")
    image_info = tmp_path / "image-info.json"
    image_info.write_text('{"base-image":"quay.io/almalinuxorg/almalinux-bootc:10-kitten"}\n', encoding="utf-8")
    platform_text = (build_scripts / "lib" / "platform.sh").read_text(encoding="utf-8")
    platform_text = platform_text.replace("/tmp/tunaos-build-env", str(tmp_path / "env-cache"))
    for p in ("/etc/os-release", "/usr/lib/os-release"):
        platform_text = platform_text.replace(p, str(os_release))
    platform_text = platform_text.replace("/usr/share/ublue-os/image-info.json", str(image_info))
    (build_scripts / "lib" / "platform.sh").write_text(platform_text, encoding="utf-8")
    return build_scripts, real_bin, dnf_log, real_dnf


def test_empty_ci_dnf_cachedir_leaves_build_command_unchanged(tmp_path):
    """A runner that exports CI_DNF_CACHEDIR= (empty) is a hosted build, not an error."""
    context = _copy_build_context(tmp_path)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    log = tmp_path / "builder.log"
    _install_tool_stubs(binaries, log)

    result = _run_inner(context, binaries, log, variant="yellowfin", is_ci="1", skip_rechunk="1", ci_dnf_cachedir="")
    assert result.returncode == 0, result.stderr

    build_calls = [c for c in _recorded_calls(log) if c[0] == "buildah" and c[1] == "build"]
    assert len(build_calls) == 1
    assert "--volume" not in build_calls[0]
    assert not any("ci-dnf-cache" in arg for arg in build_calls[0])


def test_missing_ci_dnf_cachedir_is_created_and_mounted(tmp_path):
    context = _copy_build_context(tmp_path)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    log = tmp_path / "builder.log"
    _install_tool_stubs(binaries, log)
    cache_dir = tmp_path / "not-yet" / "slot-3" / "dnf"
    assert not cache_dir.exists()

    result = _run_inner(
        context, binaries, log, variant="yellowfin", is_ci="1", skip_rechunk="1", ci_dnf_cachedir=str(cache_dir)
    )
    assert result.returncode == 0, result.stderr
    assert cache_dir.is_dir()

    build_calls = [c for c in _recorded_calls(log) if c[0] == "buildah" and c[1] == "build"]
    assert len(build_calls) == 1
    vol_idx = build_calls[0].index("--volume")
    assert build_calls[0][vol_idx + 1] == f"{cache_dir}:/run/ci-dnf-cache"


def _resolving_bad_paths(tmp_path: Path) -> dict[str, str]:
    """Absolute paths that look harmless as a string but resolve to /var or /."""
    var_link = tmp_path / "var-link"
    var_link.symlink_to("/var")
    root_link = tmp_path / "root-link"
    root_link.symlink_to("/")
    up = "../" * (len(tmp_path.parts) + 2)
    return {
        "symlink-to-var": f"{var_link}/cache/dnf",
        "symlink-to-root": f"{root_link}",
        "dotdot-into-var": f"{tmp_path}/{up}var/cache/dnf",
        "dotdot-to-root": f"{tmp_path}/{up}",
    }


@pytest.mark.parametrize("kind", ["symlink-to-var", "symlink-to-root", "dotdot-into-var", "dotdot-to-root"])
def test_ci_dnf_cachedir_that_resolves_into_var_or_root_is_rejected(tmp_path, kind):
    context = _copy_build_context(tmp_path)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    log = tmp_path / "builder.log"
    _install_tool_stubs(binaries, log)
    bad_path = _resolving_bad_paths(tmp_path)[kind]
    assert bad_path.startswith("/")
    assert not bad_path.startswith("/var")

    result = _run_inner(
        context, binaries, log, variant="yellowfin", is_ci="1", skip_rechunk="1", ci_dnf_cachedir=bad_path
    )
    assert result.returncode != 0
    assert _recorded_calls(log) == []


def test_dnf_wrapper_applies_cachedir_and_keepcache_when_mounted(tmp_path):
    assert DNF_WRAPPER.is_file(), f"missing {DNF_WRAPPER}"
    assert os.access(DNF_WRAPPER, os.X_OK), f"{DNF_WRAPPER} must be executable"

    build_scripts, real_bin, dnf_log, _ = _lib_fixture(tmp_path)

    mounted_cache = tmp_path / "mounted-cache"
    mounted_cache.mkdir()
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(
        f"42 1 0:100 / / rw,relatime - ext4 /dev/sda1 rw\n"
        f"43 42 0:101 /slot-0/dnf {mounted_cache} rw,nosuid,nodev - ext4 /dev/nvme0n1 rw\n"
        f"44 42 0:102 /other {mounted_cache}-sibling rw,relatime - tmpfs tmpfs rw\n",
        encoding="utf-8",
    )

    def run_with_lib(cache_path: Path | str, commands: str) -> list[str]:
        dnf_log.write_text("", encoding="utf-8")
        env = {
            "PATH": f"{real_bin}:/usr/bin:/bin",
            "REAL_DNF_LOG": str(dnf_log),
            "TUNAOS_CI_DNF_CACHEDIR": str(cache_path),
            "TUNAOS_CI_DNF_MOUNTINFO": str(mountinfo),
            "BASE_IMAGE": "quay.io/almalinuxorg/almalinux-bootc:10-kitten",
        }
        proc = subprocess.run(
            ["bash", "-c", f"set -euo pipefail\nsource '{build_scripts}/lib.sh'\n{commands}"],
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        return dnf_log.read_text(encoding="utf-8").splitlines()

    # Mounted cache present: install, dnf_retry, clean metadata get cachedir + keepcache;
    # clean all and --version do NOT touch the mounted cache.
    lines_cached = run_with_lib(
        mounted_cache,
        "\n".join(
            [
                "dnf -y install foo",
                "dnf_retry -y install bar",
                "dnf clean metadata",
                "pkg_clean",
                "dnf --version",
                "dnf -h",
                "dnf --help",
                "dnf install --help",
            ]
        ),
    )
    assert lines_cached == [
        f"--setopt=cachedir={mounted_cache} --setopt=keepcache=1 -y install foo",
        f"--setopt=cachedir={mounted_cache} --setopt=keepcache=1 -y install bar",
        f"--setopt=cachedir={mounted_cache} --setopt=keepcache=1 clean metadata",
        "clean all",
        "--version",
        "-h",
        "--help",
        "install --help",
    ]

    # `clean` with an option that takes a separate value before the subcommand
    # (`-y --enablerepo foo clean all`, the form lib/packages.sh uses) is still
    # `clean all` and must never reach the shared per-slot cache. Neither must
    # `clean packages`, which deletes the same cached RPMs. Other clean targets
    # and non-clean commands that merely mention `all` keep the cache.
    lines_clean = run_with_lib(
        mounted_cache,
        "\n".join(
            [
                "dnf -y --enablerepo foo clean all",
                "dnf --enablerepo foo -y clean packages",
                "dnf clean packages",
                "dnf -y --enablerepo foo clean metadata",
                "dnf -y --enablerepo foo install all",
            ]
        ),
    )
    assert lines_clean == [
        "-y --enablerepo foo clean all",
        "--enablerepo foo -y clean packages",
        "clean packages",
        f"--setopt=cachedir={mounted_cache} --setopt=keepcache=1 -y --enablerepo foo clean metadata",
        f"--setopt=cachedir={mounted_cache} --setopt=keepcache=1 -y --enablerepo foo install all",
    ]

    # Mounted cache absent (hosted build): PATH and dnf args are unchanged.
    absent_cache = tmp_path / "no-such-cache"
    lines_uncached = run_with_lib(
        absent_cache,
        "\n".join(
            [
                "dnf -y install foo",
                "dnf_retry -y install bar",
                "pkg_clean",
            ]
        ),
    )
    assert lines_uncached == [
        "-y install foo",
        "-y install bar",
        "clean all",
    ]

    # Subdirectory scripts (e.g. build_scripts/desktop/install-desktop.sh) must
    # still resolve ci-dnf-bin relative to lib.sh, not $0.
    desktop_dir = build_scripts / "desktop"
    desktop_dir.mkdir()
    sub_script = desktop_dir / "install-desktop.sh"
    sub_script.write_text(
        f"#!/usr/bin/env bash\nset -euo pipefail\nsource '{build_scripts}/lib.sh'\ndnf -y install gnome-shell\n",
        encoding="utf-8",
    )
    sub_script.chmod(0o755)
    dnf_log.write_text("", encoding="utf-8")
    proc = subprocess.run(
        ["bash", str(sub_script)],
        env={
            "PATH": f"{real_bin}:/usr/bin:/bin",
            "REAL_DNF_LOG": str(dnf_log),
            "TUNAOS_CI_DNF_CACHEDIR": str(mounted_cache),
            "TUNAOS_CI_DNF_MOUNTINFO": str(mountinfo),
            "BASE_IMAGE": "quay.io/almalinuxorg/almalinux-bootc:10-kitten",
        },
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert dnf_log.read_text(encoding="utf-8").splitlines() == [
        f"--setopt=cachedir={mounted_cache} --setopt=keepcache=1 -y install gnome-shell"
    ]


def test_reusable_build_image_preserves_ci_dnf_cachedir_across_sudo():
    text = REUSABLE_WORKFLOW.read_text(encoding="utf-8")
    match = re.search(r"sudo\s+--preserve-env=([^\s\\]+).*?\n.*?\n.*?\"\$just\" build", text)
    assert match, "expected sudo --preserve-env=... just build invocation in reusable-build-image.yml"
    preserved = match.group(1).split(",")
    assert "CI_DNF_CACHEDIR" in preserved


def _lib_path_after(build_scripts: Path, env_extra: dict[str, str], commands: str) -> list[str]:
    proc = subprocess.run(
        ["bash", "-c", f"set -euo pipefail\nsource '{build_scripts}/lib.sh'\n{commands}\nprintf '\\nPATH_IS=%s\\n' \"$PATH\""],
        env={"PATH": "/usr/bin:/bin", "BASE_IMAGE": "quay.io/almalinuxorg/almalinux-bootc:10-kitten", **env_extra},
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    line = next(ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith("PATH_IS="))
    return line.removeprefix("PATH_IS=").split(":")


def test_lib_sh_adds_the_wrapper_dir_to_path_once_and_only_when_usable(tmp_path):
    build_scripts, _, _, _ = _lib_fixture(tmp_path)
    wrapper_dir = str((build_scripts / "ci-dnf-bin").resolve())
    cache = tmp_path / "mounted-cache"
    cache.mkdir()
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(
        f"42 1 0:100 / / rw,relatime - ext4 /dev/sda1 rw\n"
        f"43 42 0:101 /slot-0/dnf {cache} rw,nosuid,nodev - ext4 /dev/nvme0n1 rw\n"
        f"44 42 0:102 /other {cache}-sibling rw,relatime - tmpfs tmpfs rw\n",
        encoding="utf-8",
    )

    # Cache mounted: the wrapper dir comes first, and sourcing lib.sh again
    # (every build script sources it) does not stack a second entry.
    path = _lib_path_after(
        build_scripts,
        {"TUNAOS_CI_DNF_CACHEDIR": str(cache), "TUNAOS_CI_DNF_MOUNTINFO": str(mountinfo)},
        f"source '{build_scripts}/lib.sh'\n"
        "if compgen -v _ci_dnf_ >/dev/null; then echo 'LEAKED_CI_DNF_VAR' >&2; exit 1; fi",
    )
    assert path[0] == wrapper_dir
    assert path.count(wrapper_dir) == 1

    # Trailing slash on TUNAOS_CI_DNF_CACHEDIR still matches mountinfo entry.
    path = _lib_path_after(
        build_scripts,
        {"TUNAOS_CI_DNF_CACHEDIR": f"{cache}/", "TUNAOS_CI_DNF_MOUNTINFO": str(mountinfo)},
        "true",
    )
    assert path[0] == wrapper_dir

    # Cache absent (hosted build): PATH is untouched.
    path = _lib_path_after(
        build_scripts,
        {"TUNAOS_CI_DNF_CACHEDIR": str(tmp_path / "absent"), "TUNAOS_CI_DNF_MOUNTINFO": str(mountinfo)},
        "true",
    )
    assert wrapper_dir not in path

    # Directory exists (e.g. leftover /run/ci-dnf-cache in SKIP_RECHUNK=1 image)
    # but is NOT a mountpoint: PATH is untouched.
    unmounted_cache = tmp_path / "unmounted-cache"
    unmounted_cache.mkdir()
    path = _lib_path_after(
        build_scripts,
        {"TUNAOS_CI_DNF_CACHEDIR": str(unmounted_cache), "TUNAOS_CI_DNF_MOUNTINFO": str(mountinfo)},
        "true",
    )
    assert wrapper_dir not in path

    # Cache mounted but the wrapper is not executable: no PATH entry that would
    # make every `dnf` call fail with "Permission denied".
    (build_scripts / "ci-dnf-bin" / "dnf").chmod(0o644)
    path = _lib_path_after(
        build_scripts,
        {"TUNAOS_CI_DNF_CACHEDIR": str(cache), "TUNAOS_CI_DNF_MOUNTINFO": str(mountinfo)},
        "true",
    )
    assert wrapper_dir not in path


def test_existing_unmounted_directory_leaves_lib_path_and_dnf_args_unchanged(tmp_path):
    """An empty directory without an active mount (e.g. SKIP_RECHUNK=1) must not activate the wrapper."""
    build_scripts, real_bin, dnf_log, _ = _lib_fixture(tmp_path)
    wrapper_dir = str((build_scripts / "ci-dnf-bin").resolve())
    unmounted_cache = tmp_path / "unmounted-cache"
    unmounted_cache.mkdir()
    sibling_mount = tmp_path / "unmounted-cache-sibling"
    sibling_mount.mkdir()
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(
        f"42 1 0:100 / / rw,relatime - ext4 /dev/sda1 rw\n"
        f"43 42 0:101 /other {sibling_mount} rw,relatime - tmpfs tmpfs rw\n",
        encoding="utf-8",
    )

    env = {
        "PATH": f"{real_bin}:/usr/bin:/bin",
        "REAL_DNF_LOG": str(dnf_log),
        "TUNAOS_CI_DNF_CACHEDIR": str(unmounted_cache),
        "TUNAOS_CI_DNF_MOUNTINFO": str(mountinfo),
        "BASE_IMAGE": "quay.io/almalinuxorg/almalinux-bootc:10-kitten",
    }
    proc = subprocess.run(
        [
            "bash",
            "-c",
            "\n".join(
                [
                    "set -euo pipefail",
                    f"source '{build_scripts}/lib.sh'",
                    'printf "PATH_IS=%s\\n" "$PATH"',
                    "dnf -y install foo",
                    "dnf_retry -y install bar",
                    "pkg_clean",
                ]
            ),
        ],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    path_line = next(ln for ln in proc.stdout.splitlines() if ln.startswith("PATH_IS="))
    assert wrapper_dir not in path_line.removeprefix("PATH_IS=").split(":")
    assert dnf_log.read_text(encoding="utf-8").splitlines() == [
        "-y install foo",
        "-y install bar",
        "clean all",
    ]


def test_dnf_wrapper_direct_invocation_passes_through_when_unmounted(tmp_path):
    """Calling build_scripts/ci-dnf-bin/dnf directly without a mount passes args through unchanged."""
    build_scripts, real_bin, dnf_log, _ = _lib_fixture(tmp_path)
    wrapper = build_scripts / "ci-dnf-bin" / "dnf"
    unmounted_cache = tmp_path / "unmounted-cache"
    unmounted_cache.mkdir()
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(
        f"42 1 0:100 / / rw,relatime - ext4 /dev/sda1 rw\n"
        f"43 42 0:101 /other {unmounted_cache}-sibling rw,relatime - tmpfs tmpfs rw\n",
        encoding="utf-8",
    )

    env = {
        "PATH": f"{real_bin}:/usr/bin:/bin",
        "REAL_DNF_LOG": str(dnf_log),
        "TUNAOS_CI_DNF_CACHEDIR": str(unmounted_cache),
        "TUNAOS_CI_DNF_MOUNTINFO": str(mountinfo),
    }
    for argv in (["-y", "install", "foo"], ["clean", "metadata"]):
        proc = subprocess.run(
            [str(wrapper), *argv],
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr

    assert dnf_log.read_text(encoding="utf-8").splitlines() == [
        "-y install foo",
        "clean metadata",
    ]


def _run_wrapper_without_dnf_on_path(tmp_path: Path) -> subprocess.CompletedProcess[str]:
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "dirname").symlink_to(shutil.which("dirname"))
    return subprocess.run(
        [shutil.which("bash"), str(DNF_WRAPPER), "--version"],
        env={"PATH": str(tools), "TUNAOS_CI_DNF_CACHEDIR": str(tmp_path / "absent")},
        text=True,
        capture_output=True,
        check=False,
    )


def test_dnf_wrapper_without_dnf_on_path(tmp_path):
    result = _run_wrapper_without_dnf_on_path(tmp_path)
    if os.access("/usr/bin/dnf", os.X_OK):
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip()
    else:
        assert result.returncode == 127
        assert result.stderr.strip()
