"""A Promote that moves a cell's base must rebind that cell's live overlay.

live-overlay:<name>-<tag> of the published image records the base platform manifest it was
customized from (org.tunaos.live-overlay.base-digest), and tacklebox refuses an
overlay bound to any other base (fail-closed since #425). live-overlay.yml only
ran by hand: skipjack:gnome was promoted within two hours of a manual publish of
its overlay, and browser builds of it were refused from then on.

Promote now dispatches live-overlay.yml for its own cell with the index digest
it wrote, and the overlay run binds only bases its tag still names. These tests
run the real scripts and workflow steps against stub gh/skopeo/podman.
"""

from __future__ import annotations

import json
import os
import subprocess
import textwrap
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
REUSABLE = ROOT / ".github/workflows/reusable-build-image.yml"
LIVE_OVERLAY = ROOT / ".github/workflows/live-overlay.yml"

PROMOTED_INDEX = "sha256:" + "1" * 64
AMD64 = "sha256:" + "a" * 64
AMD64_V2 = "sha256:" + "b" * 64
ARM64 = "sha256:" + "c" * 64
NEWER_AMD64 = "sha256:" + "d" * 64

CONFIG = {
    "config": {"global_platforms": ["linux/amd64", "linux/arm64"]},
    "variants": [
        {
            "id": "skipjack",
            "platforms": ["linux/amd64", "linux/amd64/v2", "linux/arm64"],
            "flavors": [
                {"id": "base", "build_image": True},
                {"id": "gnome", "build_image": True},
                {"id": "kde", "build_image": True, "platforms": ["linux/amd64"]},
                {"id": "tuna", "build_image": True},
                {"id": "gnome-asahi", "build_image": True},
                {"id": "gnome-nvidia-hwe", "build_image": False},
            ],
        },
        {
            "id": "bonito-rawhide",
            "publish_name": "bonito",
            "tag_suffix": "rawhide",
            "platforms": ["linux/amd64"],
            "flavors": [{"id": "gnome", "build_image": True}],
        },
    ],
}


def index(*entries: tuple[str, str]) -> str:
    """A raw OCI index as podman writes Promote's: architecture may carry /v2."""
    return json.dumps({
        "schemaVersion": 2,
        "mediaType": "application/vnd.oci.image.index.v1+json",
        "manifests": [
            {"mediaType": "application/vnd.oci.image.manifest.v1+json",
             "digest": digest, "size": 1,
             "platform": {"os": "linux", "architecture": arch}}
            for arch, digest in entries
        ],
    })


@pytest.fixture
def config(tmp_path: Path) -> Path:
    path = tmp_path / "build-config.yml"
    path.write_text(yaml.safe_dump(CONFIG))
    return path


def stub(bin_dir: Path, name: str, body: str) -> None:
    bin_dir.mkdir(exist_ok=True)
    path = bin_dir / name
    path.write_text("#!/usr/bin/env bash\n" + textwrap.dedent(body))
    path.chmod(0o755)


# ── which cells have an overlay to rebind ────────────────────────────────────

def select(config: Path, variant: str, flavor: str) -> list[dict]:
    out = subprocess.run(
        ["bash", str(ROOT / "scripts/live-overlay-matrix.sh"), variant, flavor],
        env=os.environ | {"TUNAOS_BUILD_CONFIG": str(config)},
        text=True, capture_output=True, check=True,
    ).stdout
    return json.loads(out)["include"]


def test_a_desktop_cell_selects_one_row_per_real_arch(config):
    rows = select(config, "skipjack", "gnome")
    assert [(r["platform"], r["runner"]) for r in rows] == [
        ("linux/amd64", "ubuntu-latest"),
        ("linux/arm64", "ubuntu-24.04-arm"),
    ]
    assert {(r["variant"], r["flavor"]) for r in rows} == {("skipjack", "gnome")}


@pytest.mark.parametrize("flavor", ["base", "tuna", "gnome-asahi", "gnome-nvidia-hwe"])
def test_cells_without_a_live_overlay_select_nothing(config, flavor):
    assert select(config, "skipjack", flavor) == []


def test_all_selects_every_desktop_cell(config):
    cells = {(r["variant"], r["flavor"]) for r in select(config, "all", "all")}
    assert cells == {("skipjack", "gnome"), ("skipjack", "kde"), ("bonito-rawhide", "gnome")}


def test_a_renamed_variant_builds_from_the_tag_promote_publishes(config):
    """flounder-sid:gnome is published as flounder:gnome-sid; the legacy
    flounder-sid:gnome repository stopped moving and must not be the base."""
    rows = select(config, "bonito-rawhide", "gnome")
    assert {r["image"] for r in rows} == {"bonito:gnome-rawhide"}
    assert {r["image"] for r in select(config, "skipjack", "gnome")} == {"skipjack:gnome"}


def test_the_matrix_image_is_the_published_image_ref(config):
    env = os.environ | {"TUNAOS_BUILD_CONFIG": str(config), "IMAGE_REGISTRY": "", "REPO_ORGANIZATION": "",
                        "GITHUB_REPOSITORY_OWNER": "tuna-os"}
    for row in select(config, "all", "all"):
        ref = subprocess.run(
            ["bash", str(ROOT / "scripts/published-image-ref.sh"), row["variant"], row["flavor"], "ghcr"],
            env=env, text=True, capture_output=True, check=True,
        ).stdout.strip()
        assert ref == f"ghcr.io/tuna-os/{row['image']}"


# ── when Promote dispatches ──────────────────────────────────────────────────

PROMOTE = {
    "EVENT_NAME": "schedule",
    "REPOSITORY": "tuna-os/tunaOS",
    "REF": "refs/heads/main",
    "PROMOTED": "true",
    "BASE_INDEX_DIGEST": PROMOTED_INDEX,
    "VARIANT": "skipjack",
    "FLAVOR": "gnome",
    "IMAGE_NAME": "skipjack",
    "IMAGE_TAG": "gnome",
}


def dispatch(tmp_path: Path, config: Path, state: str = "active", **overrides):
    calls = tmp_path / "gh-calls"
    stub(tmp_path / "bin", "gh", f"""\
        printf '%s\\n' "$*" >> {calls}
        if [[ "$1" == api ]]; then echo {state}; fi
    """)
    env = os.environ | PROMOTE | overrides | {
        "TUNAOS_BUILD_CONFIG": str(config),
        "GH": str(tmp_path / "bin/gh"),
    }
    proc = subprocess.run(
        ["bash", str(ROOT / "scripts/dispatch-live-overlay.sh")],
        env=env, text=True, capture_output=True,
    )
    lines = calls.read_text().splitlines() if calls.exists() else []
    return proc, [line for line in lines if line.startswith("workflow run")]


def test_a_promoted_desktop_cell_dispatches_its_overlay_with_the_promoted_index(tmp_path, config):
    proc, runs = dispatch(tmp_path, config)
    assert proc.returncode == 0, proc.stderr
    assert runs == [
        "workflow run live-overlay.yml --repo tuna-os/tunaOS --ref main "
        f"-f variant=skipjack -f flavors=gnome -f base_index_digest={PROMOTED_INDEX}"
    ]


def test_a_manual_build_on_main_dispatches_too(tmp_path, config):
    proc, runs = dispatch(tmp_path, config, EVENT_NAME="workflow_dispatch")
    assert proc.returncode == 0, proc.stderr
    assert len(runs) == 1


@pytest.mark.parametrize("overrides", [
    {"EVENT_NAME": "pull_request"},
    {"REPOSITORY": "someone/tunaOS"},
    {"REF": "refs/heads/feature"},
    {"PROMOTED": ""},
    {"FLAVOR": "base", "IMAGE_TAG": "base"},
    {"FLAVOR": "tuna", "IMAGE_TAG": "tuna"},
    # Promote wrote the legacy name; the overlay's base is bonito:gnome-rawhide.
    {"VARIANT": "bonito-rawhide", "IMAGE_NAME": "bonito-rawhide", "IMAGE_TAG": "gnome"},
], ids=["pull-request", "fork", "branch", "not-promoted", "base", "tuna", "legacy-name"])
def test_nothing_is_dispatched_for_a_cell_promote_did_not_rebase(tmp_path, config, overrides):
    proc, runs = dispatch(tmp_path, config, **overrides)
    assert proc.returncode == 0, proc.stderr
    assert runs == []
    assert "not dispatching" in proc.stdout


def test_a_renamed_variant_dispatches_when_its_published_tag_moves(tmp_path, config):
    proc, runs = dispatch(tmp_path, config, VARIANT="bonito-rawhide", IMAGE_NAME="bonito",
                          IMAGE_TAG="gnome-rawhide")
    assert proc.returncode == 0, proc.stderr
    assert runs == [
        "workflow run live-overlay.yml --repo tuna-os/tunaOS --ref main "
        f"-f variant=bonito-rawhide -f flavors=gnome -f base_index_digest={PROMOTED_INDEX}"
    ]


def test_a_promotion_without_its_index_digest_fails(tmp_path, config):
    proc, runs = dispatch(tmp_path, config, BASE_INDEX_DIGEST="")
    assert proc.returncode == 1
    assert runs == []
    assert "no index digest" in proc.stderr


def test_a_disabled_overlay_workflow_fails_with_the_fix(tmp_path, config):
    proc, runs = dispatch(tmp_path, config, state="disabled_manually")
    assert proc.returncode == 1
    assert runs == []
    assert "gh workflow enable live-overlay.yml" in proc.stderr


# ── which bases an overlay may bind ──────────────────────────────────────────

def in_index(raw: str, platform: str, digest: str) -> int:
    return subprocess.run(
        ["bash", "-c", f'source {ROOT}/scripts/lib/platform-digest.sh; '
                       'index_lists_platform_digest "$1" "$2"', "_", platform, digest],
        input=raw, text=True, capture_output=True,
    ).returncode


PROMOTE_INDEX = index(("amd64", AMD64), ("amd64/v2", AMD64_V2), ("arm64", ARM64))


@pytest.mark.parametrize("platform,digest", [
    ("linux/amd64", AMD64),
    ("linux/amd64", AMD64_V2),
    ("linux/arm64", ARM64),
])
def test_a_base_from_the_index_belongs_to_it(platform, digest):
    assert in_index(PROMOTE_INDEX, platform, digest) == 0


@pytest.mark.parametrize("platform,digest", [
    ("linux/amd64", NEWER_AMD64),  # the tag moved to a newer Promote
    ("linux/amd64", ARM64),        # listed, but for another arch
], ids=["tag-moved", "wrong-arch"])
def test_a_base_outside_the_index_is_refused(platform, digest):
    assert in_index(PROMOTE_INDEX, platform, digest) == 1


@pytest.mark.parametrize("raw,platform,digest", [
    ("not json", "linux/amd64", AMD64),
    (PROMOTE_INDEX, "linux/amd64", "latest"),
    (PROMOTE_INDEX, "windows/amd64", AMD64),
], ids=["unreadable", "not-a-digest", "unsupported-platform"])
def test_an_unusable_question_is_an_error_not_a_refusal(raw, platform, digest):
    assert in_index(raw, platform, digest) == 2


# ── Promote reports the index it wrote ───────────────────────────────────────

def run_promote(tmp_path: Path, all_built: str, bare_exists: bool = False) -> tuple[subprocess.CompletedProcess, dict]:
    """Run the real Promote tag step with root's view of /tmp modelled.

    The runner's `sudo` stub runs skopeo as the same user, which would hide
    the failure that matters: Ubuntu 24.04 sets fs.protected_regular=2, so
    root opening a runner-owned file that already exists in a sticky,
    world-writable directory (a `mktemp` file in /tmp) is refused. The fake
    skopeo applies that kernel rule to --digestfile, and TMPDIR is a sticky
    1777 directory like /tmp.
    """
    step = next(s for s in yaml.safe_load(REUSABLE.read_text())["jobs"]["tag-image"]["steps"]
                if s.get("name") == "Pull Image and Apply Tags")
    bin_dir = tmp_path / "bin"
    stub(bin_dir, "sudo", 'exec "$@"\n')
    inspect_cmd = "echo '{}'; exit 0" if bare_exists else "echo 'manifest unknown' >&2; exit 1"
    stub(bin_dir, "skopeo", f"""\
        if [[ "$1" == inspect ]]; then
          {inspect_cmd}
        fi
        while (($#)); do
          if [[ "$1" == --digestfile ]]; then
            dir="$(dirname "$2")"
            if [[ -e "$2" && -k "$dir" && -w "$dir" ]]; then
              echo "Failed to write digest to file \\"$2\\": open $2: permission denied" >&2
              exit 1
            fi
            printf '%s' {PROMOTED_INDEX} > "$2"
          fi
          shift
        done
    """)
    sticky_tmp = tmp_path / "tmp"
    sticky_tmp.mkdir()
    sticky_tmp.chmod(0o1777)
    output = tmp_path / "github-output"
    output.write_text("")
    env = os.environ | {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "TMPDIR": str(sticky_tmp),
        "GITHUB_OUTPUT": str(output),
        "IMAGE_NAME": "skipjack", "IMAGE_ALIASES": "", "IMAGE_REGISTRY": "ghcr.io/tuna-os",
        "DEFAULT_TAG": "gnome", "MAJOR_VERSION": "", "ALL_PLATFORMS_BUILT": all_built,
        "INPUT_PLATFORMS": "linux/amd64", "MAX_RETRIES": "1",
        "CANDIDATE_DIGEST": "sha256:" + "9" * 64,
        "STAGED_REFS": f"ghcr.io/tuna-os/skipjack@{PROMOTED_INDEX}",
    }
    assert step["run"].strip() == "scripts/promote-tags.sh"
    proc = subprocess.run(["bash", "-e", str(ROOT / step["run"].strip())], env=env, text=True,
                          capture_output=True)
    # Single-line name=value outputs only; published_refs is a name<<EOF block
    # whose <repo>@<digest> lines carry no "=".
    return proc, dict(line.split("=", 1) for line in output.read_text().splitlines() if "=" in line)


def test_root_can_write_the_promoted_index_digest_under_protected_regular(tmp_path):
    proc, _ = run_promote(tmp_path, "true")
    assert proc.returncode == 0, proc.stderr
    assert "permission denied" not in proc.stderr


def test_promote_reports_the_index_it_wrote_to_the_bare_tag(tmp_path):
    proc, outputs = run_promote(tmp_path, "true")
    assert proc.returncode == 0, proc.stderr
    assert outputs["promoted"] == "true"
    assert outputs["index_digest"] == PROMOTED_INDEX


def test_an_existing_cell_does_not_rebind_the_live_overlay_from_testing(tmp_path):
    proc, outputs = run_promote(tmp_path, "true", bare_exists=True)
    assert proc.returncode == 0, proc.stderr
    assert "promoted" not in outputs
    assert "index_digest" not in outputs
    assert outputs["testing_promoted"] == "true"
    assert outputs["testing_index_digest"] == PROMOTED_INDEX


def test_promoted_digest_step_reads_the_testing_tag_promote_wrote():
    steps = yaml.safe_load(REUSABLE.read_text())["jobs"]["tag-image"]["steps"]
    promoted = next(s for s in steps if s.get("id") == "promoted")
    assert promoted["env"]["PROMOTED_REF"] == "${{ env.IMAGE_REGISTRY }}/${{ env.IMAGE_NAME }}:${{ env.DEFAULT_TAG }}-testing"
    assert promoted["env"]["INDEX_DIGEST"] == "${{ steps.tag.outputs.testing_index_digest }}"
    for name in ("Install cosign for the promoted index", "Sign the promoted index"):
        step = next(s for s in steps if s.get("name") == name)
        # Both run before the tag step, so they cannot ask what it wrote.
        assert step["if"] == "needs.manifest.outputs.all_platforms_built == 'true'"


def test_a_withheld_promotion_reports_nothing_to_rebind(tmp_path):
    proc, outputs = run_promote(tmp_path, "false")
    assert proc.returncode == 0, proc.stderr
    assert "promoted" not in outputs
    assert "index_digest" not in outputs


# ── the overlay run builds from the base the tag names ───────────────────────

def leg_index_check(tmp_path: Path, base_digest: str) -> subprocess.CompletedProcess:
    """Run the overlay leg's Promote-index check, then report whether it went on."""
    job = yaml.safe_load(LIVE_OVERLAY.read_text())["jobs"]["overlay"]
    run = next(s for s in job["steps"] if s.get("name") == "Run live customize and publish overlay")["run"]
    start = run.index('if [[ -n "${BASE_INDEX_DIGEST}" ]]; then')
    end = run.index("# Installer bundle selection", start)
    bin_dir = tmp_path / "bin"
    stub(bin_dir, "skopeo", f"cat <<'EOF'\n{PROMOTE_INDEX}\nEOF\n")
    output = tmp_path / "leg-output"
    output.write_text("")
    script = (f"source {ROOT}/scripts/lib/platform-digest.sh\n"
              + run[start:end] + '\necho "CUSTOMIZING FROM ${BASE_DIGEST}"\n')
    env = os.environ | {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "GITHUB_OUTPUT": str(output),
        "IMG": "ghcr.io/tuna-os/skipjack:gnome", "PLATFORM": "linux/amd64",
        "BASE_DIGEST": base_digest, "BASE_INDEX_DIGEST": PROMOTED_INDEX,
    }
    proc = subprocess.run(["bash", "-euo", "pipefail", "-c", script], env=env,
                          text=True, capture_output=True)
    proc.github_output = output.read_text()
    return proc


def test_the_leg_builds_from_promotes_base(tmp_path):
    proc = leg_index_check(tmp_path, AMD64)
    assert proc.returncode == 0, proc.stderr
    assert f"CUSTOMIZING FROM {AMD64}" in proc.stdout


def test_a_moved_tag_builds_from_the_base_it_names_now(tmp_path):
    """publish-compatible-index decides the binding; the leg must not drop out."""
    proc = leg_index_check(tmp_path, NEWER_AMD64)
    assert proc.returncode == 0, proc.stderr
    assert "moved past Promote's index" in proc.stdout
    assert f"CUSTOMIZING FROM {NEWER_AMD64}" in proc.stdout
    assert proc.github_output == ""


# ── the overlay run binds only what the tag still names ──────────────────────

def publish_index(tmp_path: Path, tag_index: str, amd64_base: str = AMD64
                  ) -> tuple[subprocess.CompletedProcess, list[str]]:
    job = yaml.safe_load(LIVE_OVERLAY.read_text())["jobs"]["publish-compatible-index"]
    step = next(s for s in job["steps"] if s.get("name") == "Publish complete current-run platform groups")
    bin_dir = tmp_path / "bin"
    calls = tmp_path / "podman-calls"
    stub(bin_dir, "skopeo", f"cat <<'EOF'\n{tag_index}\nEOF\n")
    stub(bin_dir, "podman", f"printf '%s\\n' \"$*\" >> {calls}\n")
    stub(bin_dir, "sleep", "exit 0\n")
    work = tmp_path / "work"
    (work / "receipts").mkdir(parents=True)
    (work / "scripts/lib").mkdir(parents=True)
    (work / "scripts/lib/platform-digest.sh").write_text(
        (ROOT / "scripts/lib/platform-digest.sh").read_text())
    for platform, digest, base in [("linux/amd64", "sha256:" + "e" * 64, amd64_base),
                                   ("linux/arm64", "sha256:" + "f" * 64, ARM64)]:
        (work / f"receipts/{platform.replace('/', '-')}.json").write_text(json.dumps({
            "variant": "skipjack", "flavor": "gnome", "platform": platform,
            "repository": "ghcr.io/tuna-os/live-overlay", "digest": digest,
            "base_digest": base, "installer": "app@" + "0" * 64,
        }))
    matrix = {"include": [{"variant": "skipjack", "flavor": "gnome", "image": "skipjack:gnome", "platform": p}
                          for p in ("linux/amd64", "linux/arm64")]}
    env = os.environ | {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "MATRIX": json.dumps(matrix),
        "PUBLISH_DEST": "ghcr.io/tuna-os",
    }
    proc = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=work, env=env,
                          text=True, capture_output=True)
    pushes = [c for c in (calls.read_text().splitlines() if calls.exists() else [])
              if c.startswith("manifest push")]
    return proc, pushes


def test_an_overlay_built_from_the_current_base_is_bound(tmp_path):
    proc, pushes = publish_index(tmp_path, PROMOTE_INDEX)
    assert proc.returncode == 0, proc.stderr
    assert pushes == [
        "manifest push --all ghcr.io/tuna-os/live-overlay:skipjack-gnome "
        "docker://ghcr.io/tuna-os/live-overlay:skipjack-gnome"
    ]


def test_an_overlay_is_not_bound_once_a_newer_promote_moved_its_base(tmp_path):
    newer = index(("amd64", NEWER_AMD64), ("arm64", ARM64))
    proc, pushes = publish_index(tmp_path, newer)
    assert proc.returncode == 0, proc.stderr
    assert pushes == []
    assert "moved since this run built from it (linux/amd64)" in proc.stdout


def test_a_leg_that_followed_a_moved_tag_is_bound_to_that_base(tmp_path):
    """The tag moved past Promote's index; the leg built from what it names now."""
    newer = index(("amd64", NEWER_AMD64), ("arm64", ARM64))
    proc, pushes = publish_index(tmp_path, newer, amd64_base=NEWER_AMD64)
    assert proc.returncode == 0, proc.stderr
    assert len(pushes) == 1


def test_the_x13s_flavor_has_a_live_overlay_for_its_one_platform():
    # Without one, the browser-built X13s ISO carries no installer.
    out = subprocess.run(["bash", str(ROOT / "scripts/live-overlay-matrix.sh"), "bonito", "gnome-x13s"],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    rows = json.loads(out)["include"]
    assert [(r["image"], r["platform"]) for r in rows] == [("bonito:gnome-x13s", "linux/arm64")]
