"""tunaOS#4697: every external image a Containerfile reads is pinned by digest.

The *-nvidia flavors took their kernel from ghcr.io/ublue-os/akmods-nvidia-open
by a tag upstream re-pushes, and install it with `rpm --nosignature`.
scripts/check-base-image-pins.sh reads only `base_image`, so no gate saw it.

This resolves every FROM, `--mount=...,from=` and `COPY --from=` in the
Containerfiles this repository builds. Each must be a stage of the same file, a
localhost/ image, a digest, an argument the resolver fills with a digest, or an
entry in EXEMPT with its reason.

Falsification: put a tag back in Containerfile.overlay's akmods FROM, or drop a
`digest:` from the akmods entries in registry-map.yaml, and this fails.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
AKMODS = "ublue-os/akmods-nvidia-open"

JUSTFILE_STREAM = re.search(
    r'env\("COREOS_STABLE_VERSION", "(\d+)"\)', (ROOT / "Justfile").read_text(encoding="utf-8")
).group(1)
HWE_STREAM = re.search(
    r"HWE_COREOS_STABLE_VERSION:-(\d+)",
    (ROOT / "scripts" / "build-image-inner.sh").read_text(encoding="utf-8"),
).group(1)
AKMODS_ROLES = [
    "akmods-nvidia-open-centos-10",
    f"akmods-nvidia-open-coreos-stable-{JUSTFILE_STREAM}",
    # EL10 HWE keeps its own stream (HWE_COREOS_STABLE_VERSION).
    f"akmods-nvidia-open-coreos-stable-{HWE_STREAM}",
]

# Build argument -> the scripts/resolve-image.sh roles that fill it.
# tests/test_build_uses_the_single_image_resolver.py proves the build engine
# passes the resolver's output.
RESOLVED = {
    "${COMMON_IMAGE_REF}": ["common"],
    "${BREW_IMAGE_REF}": ["brew"],
    "${UTAH_PACKAGES_IMAGE_REF}": ["utah-packages"],
    "${GNOME50_EL10_PACKAGES_IMAGE_REF}": ["gnome50-el10-packages"],
    "${GNOME50_EL10_PACKAGES_AARCH64_IMAGE_REF}": ["gnome50-el10-packages-aarch64"],
    "gnome50-el10-packages-${TARGETARCH}": [],
    "${WOLFI_PACKAGES_IMAGE_REF}": ["wolfi-packages"],
    "${AKMODS_NVIDIA_IMAGE_REF}": AKMODS_ROLES,
    "${NVIDIA_DRIVER_SELINUX_IMAGE_REF}": ["nvidia-driver-selinux-el10", "nvidia-driver-selinux-fc44"],
}

VARIANT_BASE = "tunaos.toml base_image, checked by scripts/check-base-image-pins.sh"
BUILD_CONTEXT = "a --build-context directory, not an image"
EXEMPT = {
    ("Containerfile.el10", "${BASE_IMAGE}"): VARIANT_BASE,
    ("Containerfile.gentoo", "${BASE_IMAGE}"): VARIANT_BASE,
    ("Containerfile.opensuse", "${BASE_IMAGE}"): VARIANT_BASE,
    ("Containerfile.wolfi", "${BASE_IMAGE}"): VARIANT_BASE,
    ("build_scripts/asahi/Containerfile.aurora-trial-sid", "${BASE_IMAGE}"): VARIANT_BASE,
    ("build_scripts/asahi/Containerfile.aurora-trial", "${BASE_IMAGE}"):
        "quay.io deletes old digests of this pre-release tag within days, and the image is never published",
    ("Containerfile.overlay", "${BASE_IMAGE}"): "the parent image this project built",
    ("Containerfile.custom", "${BASE_IMAGE}"): "the image the person running build-custom names",
    ("Containerfile.final", "${RECHUNKED_BASE}"): "the image the same build just rechunked",
    ("installer-medium/Containerfile.live", "${SOURCE_IMAGE}"): "the published cell under test",
    ("installer-medium/Containerfile.live", "bootc"): BUILD_CONTEXT,
    ("installer-medium/Containerfile.live", "tunaos-tpm2"): BUILD_CONTEXT,
    ("snapper/Containerfile", "kernel"): BUILD_CONTEXT,
    ("snapper/Containerfile", "seed"): BUILD_CONTEXT,
}


def _expand(ref, args):
    """Substitute ARG defaults; a reference with no default stays as written."""

    def value(match):
        return args.get(match[1] or match[2]) or match[0]

    for _ in range(5):
        ref = re.sub(r"\$\{(\w+)\}|\$(\w+)", value, ref)
    return ref


def external_references(text):
    """(as written, expanded) for each image reference that is not a stage."""
    lines = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    text = re.sub(r"\\\n", " ", "\n".join(lines))
    args = {}
    for name, default in re.findall(r"(?mi)^\s*ARG\s+(\w+)=(\S+)", text):
        args.setdefault(name, default.strip("\"'"))
    stages, found = {"scratch"}, []
    for line in text.splitlines():
        if stage := re.match(r"(?i)\s*FROM\s+(?:--\S+\s+)*(\S+)(?:\s+AS\s+(\S+))?", line):
            references = [stage[1]]
        elif re.match(r"(?i)\s*(RUN|COPY|ADD)\s", line):
            references = re.findall(r"--from=(\S+)", line)
            for mount in re.findall(r"--mount=(\S+)", line):
                references += re.findall(r"(?:^|,)from=([^,\s]+)", mount)
        else:
            continue
        found += [
            (ref, _expand(ref, args))
            for ref in references
            if ref.lower() not in stages and not ref.isdigit()
        ]
        if stage and stage[2]:
            stages.add(stage[2].lower())
    return found


def _is_pinned(expanded):
    return bool(DIGEST.search(expanded)) or expanded.startswith("localhost/")


def _containerfiles():
    tracked = subprocess.check_output(["git", "-C", str(ROOT), "ls-files"], text=True).splitlines()
    # _upstream-snapshots/ holds other projects' files for comparison; nothing
    # here builds them.
    return [
        path
        for path in tracked
        if Path(path).name.startswith("Containerfile")
        and not path.startswith("_upstream-snapshots/")
    ]


def _resolve(role, **env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("TUNA_") and k != "YQ"}
    return subprocess.run(
        ["bash", "scripts/resolve-image.sh", "yellowfin", role],
        check=False,
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={**clean, **env},
    )


def test_every_external_image_is_pinned_or_exempt():
    files = _containerfiles()
    assert "Containerfile.overlay" in files
    unpinned = [
        f"{path}: {written} -> {expanded}"
        for path in files
        for written, expanded in external_references((ROOT / path).read_text(encoding="utf-8"))
        if written not in RESOLVED and (path, written) not in EXEMPT and not _is_pinned(expanded)
    ]
    assert not unpinned, "pin these by digest, or record why not in EXEMPT:\n" + "\n".join(unpinned)


def test_every_exemption_is_still_needed():
    used = {
        (path, written)
        for path in _containerfiles()
        for written, _ in external_references((ROOT / path).read_text(encoding="utf-8"))
    }
    assert not set(EXEMPT) - used
    assert not set(RESOLVED) - {written for _, written in used}


@pytest.mark.parametrize("role", sorted({role for roles in RESOLVED.values() for role in roles}))
def test_the_resolver_fills_each_argument_with_a_digest(role):
    result = _resolve(role)
    assert result.returncode == 0, result.stderr
    assert DIGEST.search(result.stdout.strip()), result.stdout


@pytest.mark.parametrize(
    "text",
    [
        # The shape Containerfile.overlay had.
        'ARG BASE="ghcr.io/x"\nARG V="${V:-centos-10}"\nFROM ${BASE}/akmods:${V} AS a',
        "FROM --platform=linux/amd64 quay.io/x/y",
        "FROM scratch\nRUN --mount=type=tmpfs,dst=/t \\\n  --mount=type=bind,from=ghcr.io/x/y:1,src=/a \\\n  true",
        "FROM scratch\nCOPY --from=ghcr.io/x/y:latest /a /b",
    ],
)
def test_the_gate_sees_a_moving_tag(text):
    assert [r for r in external_references(text) if not _is_pinned(r[1])]


def test_the_gate_accepts_stages_and_digests():
    pin = "ghcr.io/x/y:1@sha256:" + "a" * 64
    text = f"ARG I={pin}\nFROM ${{I}} AS a\nFROM a AS b\n# COPY --from=ghcr.io/x/z /c /c\nCOPY --from=a /a /b"
    assert external_references(text) == [("${I}", pin)]


def test_an_unpinned_akmods_stream_stops_the_build():
    result = _resolve("akmods-nvidia-open-coreos-stable-1")
    assert result.returncode != 0
    assert "registry-map.yaml" in result.stderr


def test_the_akmods_pin_follows_a_registry_mirror():
    result = _resolve(AKMODS_ROLES[0], TUNA_REGISTRY_ghcr="mirror.example:5000")
    assert result.stdout.startswith(f"mirror.example:5000/{AKMODS}@sha256:"), result.stderr


def test_renovate_proposes_each_akmods_bump_and_a_person_merges_it():
    text = (ROOT / "registry-map.yaml").read_text(encoding="utf-8")
    images = yaml.safe_load(text)["images"]
    pinned = {(images[role]["digest"], images[role]["tag"]) for role in AKMODS_ROLES}
    config = json.loads((ROOT / "renovate.json").read_text(encoding="utf-8"))
    matches = {
        (match["currentDigest"], match["currentValue"])
        for manager in config["customManagers"]
        if manager.get("registryUrlTemplate") == "https://ghcr.io"
        for pattern in manager["matchStrings"]
        for match in re.finditer(pattern.replace("(?<", "(?P<"), text)
        if match["packageName"] == AKMODS
    }
    assert matches == pinned

    rules = config["packageRules"]
    (hold,) = [i for i, r in enumerate(rules) if r.get("matchDepNames") == [AKMODS]]
    assert rules[hold]["automerge"] is False
    # In the combined PR, this rule's automerge: false would hold every other update.
    assert rules[hold].get("groupName") not in (None, "all non-major dependencies")
    assert not [
        r
        for r in rules[hold + 1 :]
        if r.get("automerge") is True and "digest" in r.get("matchUpdateTypes", ["digest"])
    ]
