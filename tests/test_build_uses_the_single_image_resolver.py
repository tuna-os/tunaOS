"""The build engine takes its pinned input refs from scripts/resolve-image.sh.

resolve-image.sh is documented as the one image resolver (ADR 0007,
docs/PIPELINE.md, AGENTS.md), but scripts/build-image-inner.sh used to resolve
common, brew, utah-packages, gnome50-el10-packages and the akmods base with its
own copy of the same code (tunaOS#4750). The tests that exercised the resolver
then exercised code no build ran, and the copies had already drifted: the
resolver cut a `localhost:5000/common` override down to `localhost`.

These tests hold the single path: the engine contains no second default for
these inputs, every build argument it passes equals what the resolver prints,
and a registry host:port survives the resolver's tag stripping.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESOLVE = ROOT / "scripts" / "resolve-image.sh"
INNER = ROOT / "scripts" / "build-image-inner.sh"

# build argument -> resolve-image.sh role
ROLES = {
    "COMMON_IMAGE_REF": "common",
    "BREW_IMAGE_REF": "brew",
    "UTAH_PACKAGES_IMAGE_REF": "utah-packages",
    "GNOME50_EL10_PACKAGES_IMAGE_REF": "gnome50-el10-packages",
    "GNOME50_EL10_PACKAGES_AARCH64_IMAGE_REF": "gnome50-el10-packages-aarch64",
}
# Build argument -> resolver role, where the variant or ENABLE_HWE picks the
# role: bonito and the HWE overlays are handed the Fedora 44 copy, EL10 the el10
# one (the same choice as AKMODS_NVIDIA_IMAGE_REF). 20-nvidia.sh uses the fc44
# copy on a Fedora base only.
NVIDIA_DRIVER_SELINUX_ROLES = {
    "el10": "nvidia-driver-selinux-el10",
    "fc44": "nvidia-driver-selinux-fc44",
}
OVERRIDES = {
    "COMMON_IMAGE": "common",
    "BREW_IMAGE": "brew",
    "UTAH_PACKAGES_IMAGE": "utah-packages",
    "GNOME50_EL10_PACKAGES_IMAGE": "gnome50-el10-packages",
    "NVIDIA_DRIVER_SELINUX_IMAGE": "nvidia-driver-selinux-el10",
}


def resolve(role, cwd=ROOT, **env):
    out = subprocess.run(
        ["bash", str(cwd / "scripts/resolve-image.sh"), "yellowfin", role],
        check=False,
        capture_output=True,
        text=True,
        cwd=cwd,
        env={**os.environ, **env},
    )
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def test_the_build_engine_keeps_no_copy_of_the_resolver():
    text = INNER.read_text(encoding="utf-8")
    for role in ROLES.values():
        assert f"resolve_image_ref {role})" in text, role
    for role in NVIDIA_DRIVER_SELINUX_ROLES.values():
        assert f"resolve_image_ref {role})" in text, role
    for variable in OVERRIDES:
        assert f"${{{variable}:-" not in text, f"{variable} default belongs in resolve-image.sh"
    assert ".digest' image-versions.yaml" not in text
    assert "AKMODS_ORG" not in text


# Both nvidia-driver-selinux roles read NVIDIA_DRIVER_SELINUX_IMAGE.
OVERRIDE_CASES = sorted(OVERRIDES.items()) + [
    ("NVIDIA_DRIVER_SELINUX_IMAGE", "nvidia-driver-selinux-fc44")
]


@pytest.mark.parametrize("variable,role", OVERRIDE_CASES)
def test_a_registry_port_survives_tag_stripping(variable, role):
    for image in ("localhost:5000/mirror/x", "localhost:5000/mirror/x:latest"):
        ref = resolve(role, **{variable: image})
        assert ref.startswith("localhost:5000/mirror/x@sha256:"), ref


@pytest.mark.parametrize("variable,role", OVERRIDE_CASES)
def test_a_tag_on_the_override_gives_way_to_the_pin(variable, role):
    ref = resolve(role, **{variable: "mirror.example/x:latest"})
    assert ref.startswith("mirror.example/x@sha256:"), ref


@pytest.mark.parametrize("role", sorted(NVIDIA_DRIVER_SELINUX_ROLES.values()))
@pytest.mark.parametrize("mutation", ["no-digest", "empty-digest", "tag-as-digest", "no-entry"])
def test_an_unpinned_nvidia_driver_selinux_copy_stops_the_resolver(tmp_path, role, mutation):
    """The copy is mounted into a build that trusts only its digest: a pin with
    no sha256 digest must stop the resolver, not print `image@`."""
    context = tmp_path / "context"
    shutil.copytree(ROOT / "scripts", context / "scripts", symlinks=True)
    text = (ROOT / "image-versions.yaml").read_text(encoding="utf-8")
    # The entry is the `- name: <role>` block, up to the next blank line.
    start = text.index(f"  - name: {role}\n")
    end = text.index("\n\n", start)
    entry = text[start:end]
    digest_line = next(line for line in entry.splitlines() if line.strip().startswith("digest:"))
    changed = {
        "no-digest": entry.replace(digest_line + "\n", "").replace(digest_line, ""),
        "empty-digest": entry.replace(digest_line, "    digest: ''"),
        "tag-as-digest": entry.replace(digest_line, f"    digest: {role}"),
        "no-entry": "",
    }[mutation]
    assert mutation == "no-entry" or changed != entry
    (context / "image-versions.yaml").write_text(
        text[:start] + changed + text[end:], encoding="utf-8"
    )
    for name in ("registry-map.yaml", "tunaos.toml"):
        shutil.copy2(ROOT / name, context / name)
    out = subprocess.run(
        ["bash", "scripts/resolve-image.sh", "yellowfin", role],
        check=False,
        capture_output=True,
        text=True,
        cwd=context,
    )
    assert out.returncode != 0
    assert out.stdout.strip() == ""
    assert role in out.stderr


COMMON_OVERRIDE = "localhost:5000/mirror/common"


def run_engine(tmp_path, variant, containerfile, *, enable_hwe="0", platform="linux/amd64"):
    """Run build-image-inner.sh with a stub podman. Returns the process, the
    NAME=VALUE arguments the builder received, and the source copy."""
    context = tmp_path / "context"
    tracked = subprocess.check_output(["git", "-C", str(ROOT), "ls-files", "-z"], text=True).split(
        "\0"
    )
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
    binaries = tmp_path / "bin"
    binaries.mkdir()
    log = tmp_path / "builder.log"
    # verify-image-hostname.sh reads the built image with `podman create` (which
    # must print a container id) and `podman cp` of /etc/hostname (absent here).
    (binaries / "podman").write_text(
        r"""#!/bin/bash
printf "%s\n" "$@" >>"$BUILDER_LOG"
case "$1" in
create) echo stub-container ;;
cp) echo 'Error: "/etc/hostname" could not be found on container: no such file or directory' >&2; exit 1 ;;
esac
"""
    )
    (binaries / "podman").chmod(0o755)
    env = {
        **os.environ,
        "BUILDER_LOG": str(log),
        "PATH": f"{binaries}{os.pathsep}{os.environ['PATH']}",
        "IMAGE_TAG": f"localhost/acme/{variant}:gnome",
        "VARIANT": variant,
        "PUBLIC_IMAGE_NAME": variant,
        "CONTAINERFILE": containerfile,
        "BASE_IMAGE": "localhost/base:1",
        "PLATFORM": platform,
        "DESKTOP_FLAVOR": "gnome",
        "TUNAOS_IMAGE_FLAVOR": "gnome",
        "ENABLE_HWE": enable_hwe,
        "ENABLE_NVIDIA": "0",
        "ENABLE_ASAHI": "0",
        "ENABLE_SSHD": "0",
        "IMAGE_REGISTRY": "localhost",
        "REPO_ORGANIZATION": "acme",
        "USE_CACHE": "0",
        "IS_CI": "0",
        "SKIP_RECHUNK": "1",
        "SKIP_SUBMODULES": "1",
        "COMMON_IMAGE": COMMON_OVERRIDE,
    }
    env.pop("TUNAOS_BUILD_CONFIG", None)
    env.pop("COREOS_STABLE_VERSION", None)
    result = subprocess.run(
        ["bash", "scripts/build-image-inner.sh"],
        check=False,
        cwd=context,
        env=env,
        text=True,
        capture_output=True,
    )
    lines = log.read_text().splitlines() if log.exists() else []
    args = dict(arg.split("=", 1) for arg in lines if "=" in arg)
    return result, args, context


# tunaOS#5973: buildah 1.46.1 fills the automatic TARGETARCH with the HOST's
# architecture in a FROM line, so the engine has to pass it itself.
@pytest.mark.parametrize(
    "platform,arch",
    [
        ("linux/amd64", "amd64"),
        ("linux/amd64/v2", "amd64"),
        ("linux/amd64,linux/amd64/v2", "amd64"),
        ("linux/arm64", "arm64"),
    ],
)
def test_an_el10_build_is_told_its_target_architecture(tmp_path, platform, arch):
    result, args, _ = run_engine(tmp_path, "yellowfin", "Containerfile.el10", platform=platform)
    assert result.returncode == 0, result.stderr
    assert args["TARGETARCH"] == arch


def test_an_el10_build_refuses_to_mix_architectures(tmp_path):
    """One TARGETARCH cannot select two repositories."""
    result, args, _ = run_engine(
        tmp_path, "yellowfin", "Containerfile.el10",
        platform="linux/amd64,linux/amd64/v2,linux/arm64",
    )
    assert result.returncode != 0
    assert "one architecture" in result.stderr
    assert args == {}, "the builder must not run"


# (variant, Containerfile, resolver role for AKMODS_NVIDIA_IMAGE_REF). Only
# Containerfile.overlay reads the akmods image; the variant picks the stream
# (tunaOS#4697).
@pytest.mark.parametrize(
    "variant,containerfile,enable_hwe,akmods_role,selinux_role",
    [
        ("yellowfin", "Containerfile.el10", "0", None, "nvidia-driver-selinux-el10"),
        ("yellowfin", "Containerfile.overlay", "0", "akmods-nvidia-open-centos-10", "nvidia-driver-selinux-el10"),
        ("yellowfin", "Containerfile.overlay", "1", "akmods-nvidia-open-coreos-stable-44", "nvidia-driver-selinux-fc44"),
        ("bonito", "Containerfile.overlay", "0", "akmods-nvidia-open-coreos-stable-44", "nvidia-driver-selinux-fc44"),
    ],
)
def test_every_pinned_build_argument_is_the_resolvers_output(
    tmp_path, variant, containerfile, enable_hwe, akmods_role, selinux_role
):
    """Run the real engine against a copy of the tracked sources, with a stub
    podman that records its arguments, and compare the build arguments."""
    result, args, context = run_engine(tmp_path, variant, containerfile, enable_hwe=enable_hwe)
    assert result.returncode == 0, result.stderr
    resolver_env = {"COMMON_IMAGE": COMMON_OVERRIDE}
    for build_arg, role in ROLES.items():
        assert args[build_arg] == resolve(role, cwd=context, **resolver_env), build_arg
    assert args["NVIDIA_DRIVER_SELINUX_IMAGE_REF"] == resolve(selinux_role, cwd=context)
    assert args["COMMON_IMAGE_REF"].startswith("localhost:5000/mirror/common@sha256:")
    if akmods_role is None:
        assert "AKMODS_NVIDIA_IMAGE_REF" not in args
    else:
        assert args["AKMODS_NVIDIA_IMAGE_REF"] == resolve(akmods_role, cwd=context)


# AKMODS_BASE as scripts/build-image-inner.sh computed it on main before it
# asked resolve-image.sh (tunaOS#4750), kept verbatim as the reference. A
# variant's `akmods` org is only the fallback: registry-map.yaml's akmods entry
# wins whenever registry_ref can read it.
MAIN_AKMODS_BASE = r"""
set -euo pipefail
YQ="${YQ:-yq}"
source scripts/_registry.sh
source scripts/lib/build-config.sh
BUILD_CONFIG="$(tunaos_build_config)"
AKMODS_ORG=$($YQ -r ".variants[] | select(.id == \"${VARIANT}\") | .akmods // \"ublue-os\"" "$BUILD_CONFIG")
AKMODS_REGISTRY_BASE="$(registry_ref akmods 2>/dev/null || echo "ghcr.io/${AKMODS_ORG}")"
printf '%s\n' "${AKMODS_REGISTRY_BASE}"
"""

# AKMODS_BASE as the resolver computes it now, in the same sourced environment.
BRANCH_AKMODS_BASE = r"""
set -euo pipefail
source scripts/_registry.sh
./scripts/resolve-image.sh "${VARIANT}" akmods
"""

NON_DEFAULT_ORG = "acme-akmods"


def _bash(script, cwd, **env):
    out = subprocess.run(
        ["bash", "-c", script],
        check=False,
        capture_output=True,
        text=True,
        cwd=cwd,
        env={**os.environ, **env},
    )
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def _build_config(cwd=ROOT):
    env = {k: v for k, v in os.environ.items() if k != "TUNAOS_BUILD_CONFIG"}
    path = subprocess.run(
        ["bash", "-c", "source scripts/lib/build-config.sh; tunaos_build_config"],
        check=True,
        capture_output=True,
        text=True,
        cwd=cwd,
        env=env,
    ).stdout.strip()
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _with_akmods_org(tmp_path, org, variant=None):
    """The real build config with `akmods = org` on every variant (or one)."""
    config = _build_config()
    for entry in config["variants"]:
        if variant is None or entry["id"] == variant:
            entry["akmods"] = org
    path = tmp_path / "build-config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


def _variants():
    return [entry["id"] for entry in _build_config()["variants"]]


def _assert_akmods_base_unchanged(cwd, variant, **env):
    env = {"VARIANT": variant, **env}
    main = _bash(MAIN_AKMODS_BASE, cwd, **env)
    branch = _bash(BRANCH_AKMODS_BASE, cwd, **env)
    assert branch == main, (variant, env.get("TUNA_REGISTRY_ghcr"), main, branch)
    return branch


def test_variants_that_set_an_akmods_org_keep_their_akmods_base():
    """Every variant whose tunaos.toml entry names an akmods org, as configured."""
    configured = [entry for entry in _build_config()["variants"] if "akmods" in entry]
    assert configured, "no variant sets akmods; this test no longer guards anything"
    for entry in configured:
        _assert_akmods_base_unchanged(ROOT, entry["id"])


@pytest.mark.parametrize("variant", _variants())
@pytest.mark.parametrize("mirror", [None, "mirror.example:5000"])
def test_a_non_default_akmods_org_gives_the_akmods_base_main_gave(tmp_path, variant, mirror):
    """Every variant, given a non-default akmods org, with and without a mirror."""
    env = {"TUNAOS_BUILD_CONFIG": str(_with_akmods_org(tmp_path, NON_DEFAULT_ORG, variant))}
    if mirror:
        env["TUNA_REGISTRY_ghcr"] = mirror
    ref = _assert_akmods_base_unchanged(ROOT, variant, **env)
    assert ref == f"{mirror or 'ghcr.io'}/ublue-os", ref


def test_the_akmods_org_fallback_is_unchanged_without_a_registry_map_entry(tmp_path):
    """Where registry-map.yaml has no akmods entry, main fell back to
    ghcr.io/<akmods org>; the resolver must fall back to the same ref."""
    context = tmp_path / "context"
    shutil.copytree(ROOT / "scripts", context / "scripts", symlinks=True)
    shutil.copy2(ROOT / "image-versions.yaml", context / "image-versions.yaml")
    registry_map = (ROOT / "registry-map.yaml").read_text(encoding="utf-8")
    without_akmods = registry_map.replace("  akmods:\n    registry: ghcr\n    path: ublue-os\n", "")
    assert without_akmods != registry_map, "registry-map.yaml akmods entry moved; update this test"
    (context / "registry-map.yaml").write_text(without_akmods, encoding="utf-8")
    config = _with_akmods_org(tmp_path, NON_DEFAULT_ORG)
    for variant in _variants():
        ref = _assert_akmods_base_unchanged(context, variant, TUNAOS_BUILD_CONFIG=str(config))
        assert ref == f"ghcr.io/{NON_DEFAULT_ORG}", ref
