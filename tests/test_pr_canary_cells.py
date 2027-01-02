"""TUNA-2: five desktop canary cells build and pass the desktop contract on image-input PRs."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/tuna-pr-images.yml"
DETECTOR = ROOT / ".github/scripts/canary-cell-inputs.sh"
TUNA_DETECTOR = ROOT / ".github/scripts/tuna-pr-build-inputs.sh"
CONFIG_SCOPE = ROOT / ".github/scripts/tunaos-config-scope.py"


def workflow():
    return yaml.safe_load(WORKFLOW.read_text())


def canary_job():
    return workflow()["jobs"]["canary_cells"]


def workflow_cells():
    return [f"{c['variant']}:{c['flavor']}" for c in canary_job()["strategy"]["matrix"]["include"]]


def justfile_cells():
    text = (ROOT / "just/utilities.just").read_text()
    match = re.search(r"^test-canary-cells:.*?for cell in ([^;]+);", text, re.S | re.M)
    assert match, "test-canary-cells no longer loops over a literal cell list"
    return match.group(1).split()


def matches(*paths):
    result = subprocess.run(
        ["bash", str(DETECTOR)], input="".join(p + "\n" for p in paths), text=True, capture_output=True
    )
    return result.returncode == 0


def test_the_pr_cells_are_the_published_canary_cells():
    assert workflow_cells() == justfile_cells() == [
        "albacore:gnome", "bonito:kde", "marlin:cosmic", "flounder:xfce",
        "hummingbird:cosmic",
    ]


def test_every_canary_cell_is_a_built_amd64_cell_published_under_its_own_name():
    config = yaml.safe_load((ROOT / ".github/build-config.yml").read_text())
    variants = {v["id"]: v for v in config["variants"]}
    for cell in workflow_cells():
        variant_id, flavor_id = cell.split(":")
        variant = variants[variant_id]
        flavor = next((f for f in variant["flavors"] if f["id"] == flavor_id), None)
        assert flavor is not None, f"{cell} is not a cell in build-config"
        assert flavor.get("build_image"), f"{cell} is not built"
        assert "linux/amd64" in (flavor.get("platforms") or variant["platforms"]), cell
        # image-name and default-tag are passed as the bare variant and flavor.
        assert variant.get("publish_name", variant_id) == variant_id, cell
        assert not variant.get("tag_suffix"), cell


def test_the_canary_runs_before_the_merge_only_and_never_publishes():
    doc = workflow()
    # workflow_call: merge-queue-builds.yml.
    assert set(doc.get("on", doc.get(True))) == {"pull_request", "workflow_call"}
    detector = doc["jobs"]["tuna_build_inputs"]
    assert detector["outputs"]["canary"] == "${{ steps.filter.outputs.canary }}"
    assert "canary-cell-inputs.sh" in detector["steps"][-1]["run"]
    job = canary_job()
    assert job["needs"] == "tuna_build_inputs"
    # The detector's own condition picks the events; skipped, it has no outputs.
    assert job["if"] == "needs.tuna_build_inputs.outputs.canary == 'true'"
    assert job["uses"] == "$/.github/workflows/reusable-build-image.yml"
    assert "secrets" not in job
    assert job["strategy"]["fail-fast"] is False
    assert job["with"]["publish"] is False
    assert job["with"]["sbom"] is False
    assert job["with"]["pr-desktop-contract"] is True
    assert job["with"]["platforms"] == "linux/amd64"


def test_the_pr_path_runs_the_desktop_contract_on_the_built_image():
    image = yaml.safe_load((ROOT / ".github/workflows/reusable-build-image.yml").read_text())
    steps = image["jobs"]["build_push"]["steps"]
    names = [s.get("name") for s in steps]
    step = steps[names.index("Desktop contract (PR gate)")]
    assert "inputs.pr-desktop-contract" in step["if"]
    assert """contains(fromJSON('["pull_request","merge_group"]'), github.event_name)""" in step["if"]
    assert step["run"] == "scripts/verify-desktop-contract.sh"
    assert step["env"]["TEST_IMAGE"] == (
        "localhost/${{ inputs.image-variant }}:${{ inputs.default-tag }}"
    )
    assert names.index("Build Image") < names.index("Desktop contract (PR gate)") < names.index(
        "Boot-verify image (PR gate)"
    )


def test_canary_detector_fires_on_image_recipe_changes():
    for path in (
        "Containerfile.final",
        "Containerfile.el10",
        "Containerfile.overlay",
        "Containerfile.arch",
        "build_scripts/desktop/configure-desktop-runtime.sh",
        "build_scripts/checks/verify-desktop-experience.sh",
        "tunaos.toml",
        # the PR desktop gate's own script and the library it sources
        "scripts/verify-desktop-contract.sh",
        "scripts/lib/flavor-desktop.sh",
    ):
        assert matches(path), path
    assert matches("README.md", "build_scripts/10-base-packages.sh")


def test_canary_detector_ignores_everything_else():
    for path in (
        "docs/CI_SPEC.md",
        "README.md",
        ".github/workflows/tuna-pr-images.yml",
        ".github/scripts/canary-cell-inputs.sh",
        "system_files/usr/lib/os-release",
        "custom/Containerfile",
        "docs/build_scripts/notes.md",
        "tunaos.toml.example",
        "Justfile",
        "scripts/verify-desktop-contract.sh.md",
        "scripts/lib/flavor-desktop.py",
        "scripts/resolve-flavor.sh",
        "scripts/lib/platform.sh",
    ):
        assert not matches(path), path
    assert not matches()


def test_pr_desktop_contract_input_names_the_image_the_job_reads():
    image = yaml.safe_load((ROOT / ".github/workflows/reusable-build-image.yml").read_text())
    triggers = image.get("on", image.get(True))
    description = triggers["workflow_call"]["inputs"]["pr-desktop-contract"]["description"]
    assert "-candidate" in description
    assert "-testing" not in description


def selected_variants(*paths, script=TUNA_DETECTOR, base=None):
    env = os.environ.copy()
    env.pop("TUNA_PR_BASE_SHA", None)
    if base is not None:
        env["TUNA_PR_BASE_SHA"] = base
    result = subprocess.run(
        ["bash", str(script), "--variants"],
        input="\n".join(paths), text=True, capture_output=True, env=env, check=True,
    )
    return json.loads(result.stdout)


def all_variants():
    return selected_variants("build_scripts/lib.sh")


@pytest.mark.parametrize(("path", "expected"), [
    ("Containerfile.arch", ["marlin"]),
    ("manifests/desktops/tuna-arch.yaml", ["marlin"]),
    ("Containerfile.debian", ["flounder", "flounder-sid"]),
    ("manifests/desktops/tuna-debian.yaml", ["flounder", "flounder-sid"]),
    ("Containerfile.ubuntu", ["grouper", "stingray"]),
    ("Containerfile.opensuse", ["sailfin"]),
    ("Containerfile.gentoo", ["guppy"]),
    ("build_scripts/desktop/gentoo-binhost-version-lock.sh", ["guppy"]),
    ("gentoo-overlay/sys-apps/example/example.ebuild", ["guppy"]),
    ("system_files_overrides/guppy/etc/example.conf", ["guppy"]),
    ("system_files_overrides/marlin/etc/example.conf", ["marlin"]),
    ("system_files_overrides/bonito/etc/example.conf", ["bonito", "bonito-rawhide"]),
    ("system_files_overrides/flounder/etc/example.conf", ["flounder", "flounder-sid"]),
    ("manifests/desktop-contracts/yellowfin/tuna/linux-amd64.json", ["yellowfin"]),
])
def test_tuna_variant_local_inputs_select_their_consumers(path, expected):
    assert selected_variants(path) == expected


def test_tuna_selection_unions_paths_and_keeps_stable_unique_order():
    assert selected_variants(
        "README.md", "Containerfile.debian", "Containerfile.arch",
        "manifests/desktops/tuna-arch.yaml",
    ) == ["marlin", "flounder", "flounder-sid"]


@pytest.mark.parametrize("path", [
    "Containerfile.el10", "Containerfile.final", "Containerfile.overlay",
    "build_scripts/lib.sh", "scripts/resolve-flavor.sh", "image-versions.yaml",
    "registry-map.yaml", ".github/build-config.yml",
    ".github/workflows/tuna-pr-images.yml",
    ".github/workflows/build-variant.yml",
    ".github/workflows/reusable-build-image.yml",
    "manifests/desktops/tuna.yaml", "manifests/desktops/tuna-new.yaml",
    "manifests/new-config.yaml", "config/new-config.toml",
    "system_files_overrides/unknown/etc/example.conf",
    "system_files_overrides/nvidia/example.conf",
    "manifests/desktop-contracts/unknown/tuna/linux-amd64.json",
    "system_files/etc/example.conf", "experiences/tuna/files/example.conf",
    # the build path's own actions and scripts, and the selector's helper
    ".github/actions/ghcr-login/action.yml", ".github/actions/prepare-config/action.yml",
    ".github/actions/setup-yq/action.yml", ".github/scripts/install-oras.sh",
    ".github/scripts/canary-cell-inputs.sh", ".github/scripts/tunaos-config-scope.py",
    # imported or run by generate_matrix, or by the build recipe
    "scripts/iso-delivery-policy.py", "scripts/lib/qualification_receipt.py",
    "scripts/iso-e2e.sh", "scripts/corral-boot-gate.sh",
    # a script nobody has classified yet
    "scripts/new-tool.py", "scripts/lib/new_module.py",
])
def test_shared_or_unknown_inputs_restore_every_tuna_cell(path):
    assert "guppy" not in all_variants()
    assert selected_variants("Containerfile.arch", path) == all_variants()
    assert selected_variants(path, "Containerfile.arch") == all_variants()


def test_guppy_specific_and_shared_inputs_are_unioned_in_any_order():
    for path in ("Containerfile.gentoo", "gentoo-overlay/example", "system_files_overrides/guppy/example"):
        assert selected_variants(path, "build_scripts/lib.sh") == selected_variants("build_scripts/lib.sh", path)
        assert set(selected_variants(path, "build_scripts/lib.sh")) == set(all_variants()) | {"guppy"}
    assert set(selected_variants(".github/scripts/tuna-pr-build-inputs.sh")) == set(all_variants()) | {"guppy"}


def test_unrelated_docs_select_no_tuna_images_and_boolean_interface_agrees():
    for paths in [(), ("README.md", "docs/TESTING.md"), ("Containerfile.arch",),
                  ("Containerfile.arch", "build_scripts/lib.sh")]:
        selected = selected_variants(*paths)
        boolean = subprocess.run(
            ["bash", str(TUNA_DETECTOR)], input="\n".join(paths),
            text=True, capture_output=True,
        )
        assert boolean.returncode == (0 if selected else 1)
    assert selected_variants("README.md", "docs/TESTING.md") == []
    assert selected_variants() == []


def test_workflow_uses_one_selector_without_narrowing_the_family_canaries():
    jobs = workflow()["jobs"]
    detector = jobs["tuna_build_inputs"]
    assert detector["outputs"]["variants"] == "${{ steps.filter.outputs.variants }}"
    run = detector["steps"][-1]["run"]
    assert "tuna-pr-build-inputs.sh --variants" in run
    assert ".previous_filename // empty" in run  # renamed-away inputs count too
    assert detector["steps"][-1]["env"]["TUNA_PR_BASE_SHA"] == (
        "${{ github.event.pull_request.base.sha || github.event.merge_group.base_sha }}"
    )
    tuna = jobs["tuna_pr_images"]
    assert tuna["strategy"]["matrix"]["variant"] == (
        "${{ fromJSON(needs.tuna_build_inputs.outputs.variants) }}"
    )
    assert tuna["with"]["flavor"] == "tuna"
    assert tuna["uses"] == "$/.github/workflows/build-variant.yml"
    assert "secrets" not in tuna
    for job in (tuna, canary_job()):
        assert "max-parallel" not in job["strategy"]
    assert matches("Containerfile.arch")
    assert workflow_cells() == justfile_cells()


@pytest.fixture
def config_selector(tmp_path):
    script = tmp_path / ".github/scripts/tuna-pr-build-inputs.sh"
    script.parent.mkdir(parents=True)
    shutil.copyfile(TUNA_DETECTOR, script)
    for helper in (CONFIG_SCOPE, DETECTOR):
        shutil.copyfile(helper, script.parent / helper.name)
    parser = tmp_path / "scripts/lib/tunaos_config.py"
    parser.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "scripts/lib/tunaos_config.py", parser)
    shutil.copytree(
        ROOT / "scripts/lib/_vendor/tomli", parser.parent / "_vendor/tomli",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    config = tmp_path / "tunaos.toml"
    initial = (
        '[project]\nname = "TunaOS"\n'
        '[variants.marlin]\nbase_image = "arch:old"\n'
        '[variants.flounder]\nbase_image = "debian:old"\n'
        '[variants.guppy]\nbase_image = "gentoo:old"\n'
        '[variants.niri]\nbase_image = "nixos:old"\n'
    )
    config.write_text(initial)
    env = {**os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"}
    for args in (["init"], ["add", "tunaos.toml"], ["commit", "-m", "base"]):
        subprocess.run(["git", *args], cwd=tmp_path, env=env, check=True, capture_output=True)
    base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tmp_path, text=True).strip()
    return script, config, initial, base


def test_primary_config_variant_edits_select_only_changed_variants(config_selector):
    script, config, initial, base = config_selector
    config.write_text(initial.replace("arch:old", "arch:new"))
    assert selected_variants("tunaos.toml", script=script, base=base) == ["marlin"]
    config.write_text(initial.replace(":old", ":new"))
    assert selected_variants("tunaos.toml", script=script, base=base) == ["marlin", "guppy", "flounder"]
    # Config is still a canary input even when its Tuna subset is smaller.
    assert matches("tunaos.toml")


def test_unadmitted_variant_edits_select_no_tuna_cell(config_selector):
    # niri is not in the admitted set, so no Tuna cell consumes its table.
    # hummingbird's base-image digest bumps restored the full matrix the same
    # way before it had a Tuna cell.
    script, config, initial, base = config_selector
    config.write_text(initial.replace("nixos:old", "nixos:new"))
    assert selected_variants("tunaos.toml", script=script, base=base) == []
    config.write_text(initial.replace("nixos:old", "nixos:new").replace("arch:old", "arch:new"))
    assert selected_variants("tunaos.toml", script=script, base=base) == ["marlin"]
    # Config is still a canary input.
    assert matches("tunaos.toml")


@pytest.mark.parametrize(("change", "includes_guppy"), [
    (lambda s: s.replace('name = "TunaOS"', 'name = "Fork"'), False),
    (lambda s: s + '\n[unknown]\nsetting = true\n', False),
    (lambda s: s + '\n[variants.newfish]\nbase_image = "new:latest"\n', False),
    (lambda s: s.replace('base_image = "arch:old"', 'base_image = "arch:old"\nunknown = true'), False),
    (lambda s: s + '\n[variants.redfin]\nbase_image = "rhel:latest"\n', False),
    (lambda s: s.replace('[variants.flounder]\nbase_image = "debian:old"\n', ""), False),
    (lambda s: s + "\ninvalid TOML [", True),
    (lambda s: s + "\n# comment-only diff is not proven variant-local\n", False),
    (lambda s: s.replace("[variants.marlin]", "[unknown.marlin]"), False),
])
def test_shared_unknown_or_unreadable_config_fails_open(config_selector, change, includes_guppy):
    script, config, initial, base = config_selector
    config.write_text(change(initial))
    expected = set(all_variants())
    if includes_guppy:
        expected.add("guppy")
    assert set(selected_variants("tunaos.toml", script=script, base=base)) == expected
    assert set(selected_variants("tunaos.toml", script=script, base="0" * 40)) == set(all_variants()) | {"guppy"}


def test_guppy_config_changes_are_selected_even_with_shared_changes(config_selector):
    script, config, initial, base = config_selector
    config.write_text(initial.replace("gentoo:old", "gentoo:new"))
    assert selected_variants("tunaos.toml", script=script, base=base) == ["guppy"]
    config.write_text(config.read_text().replace('name = "TunaOS"', 'name = "Fork"'))
    assert set(selected_variants("tunaos.toml", script=script, base=base)) == set(all_variants()) | {"guppy"}


def test_unreadable_variant_config_includes_guppy(config_selector):
    script, config, _, base = config_selector
    config.write_text('variants = "invalid"\n')
    assert set(selected_variants("tunaos.toml", script=script, base=base)) == set(all_variants()) | {"guppy"}


def _digest(char):
    return "sha256:" + char * 64


IMAGE_VERSIONS = (
    "images:\n"
    "  - name: common\n    image: ghcr.io/projectbluefin/common\n    tag: latest\n"
    f"    digest: {_digest('a')}\n"
    "  # Hummingbird's GNOME payload.\n"
    "  - name: utah-packages\n    image: ghcr.io/projectbluefin/utah-packages\n    tag: latest\n"
    f"    digest: {_digest('b')}\n"
    "  - name: brew\n    image: ghcr.io/ublue-os/brew\n    tag: latest\n"
    f"    digest: {_digest('c')}\n"
    "packages:\n  foo: 1\n"
)


@pytest.fixture
def image_versions_selector(tmp_path):
    script = tmp_path / ".github/scripts/tuna-pr-build-inputs.sh"
    script.parent.mkdir(parents=True)
    shutil.copyfile(TUNA_DETECTOR, script)
    versions = tmp_path / "image-versions.yaml"
    versions.write_text(IMAGE_VERSIONS)
    env = {**os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"}
    for args in (["init"], ["add", "image-versions.yaml"], ["commit", "-m", "base"]):
        subprocess.run(["git", *args], cwd=tmp_path, env=env, check=True, capture_output=True)
    base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tmp_path, text=True).strip()
    return script, versions, base


def test_el10_only_digest_bumps_select_only_el10_variants(image_versions_selector):
    script, versions, base = image_versions_selector
    el10 = ["yellowfin", "albacore", "skipjack", "bonito", "wahoo", "bonito-rawhide", "hummingbird"]
    versions.write_text(IMAGE_VERSIONS.replace(_digest("b"), _digest("d")))
    assert selected_variants("image-versions.yaml", script=script, base=base) == el10
    versions.write_text(IMAGE_VERSIONS.replace(_digest("b"), _digest("d")).replace(_digest("c"), _digest("e")))
    assert selected_variants("image-versions.yaml", script=script, base=base) == el10


@pytest.mark.parametrize("change", [
    # every Containerfile mounts the common stage
    lambda s: s.replace(_digest("a"), _digest("d")),
    # one shared digest next to an el10-only digest still restores everything
    lambda s: s.replace(_digest("a"), _digest("d")).replace(_digest("b"), _digest("e")),
    lambda s: s.replace("tag: latest\n    digest: " + _digest("b"), "tag: stable\n    digest: " + _digest("b")),
    lambda s: s.replace("# Hummingbird's GNOME payload.", "# edited"),
    lambda s: s.replace("packages:\n  foo: 1", "packages:\n  foo: 2"),
    lambda s: s + "  - name: extra\n    image: example.com/x\n    tag: latest\n" + f"    digest: {_digest('f')}\n",
    lambda s: s,
])
def test_other_image_versions_edits_keep_the_full_matrix(image_versions_selector, change):
    script, versions, base = image_versions_selector
    versions.write_text(change(IMAGE_VERSIONS))
    assert selected_variants("image-versions.yaml", script=script, base=base) == all_variants()
    # A missing or unreadable base fails open as well.
    versions.write_text(IMAGE_VERSIONS.replace(_digest("b"), _digest("d")))
    assert selected_variants("image-versions.yaml", script=script, base="0" * 40) == all_variants()
    assert selected_variants("image-versions.yaml", script=script) == all_variants()


@pytest.mark.skipif(shutil.which("jq") is None, reason="resolve-flavor.sh needs jq")
def test_the_el10_variant_list_matches_what_resolve_flavor_sends_to_containerfile_el10():
    text = TUNA_DETECTOR.read_text()
    listed = set(re.search(r"^el10_variants=\(([^)]*)\)", text, re.M).group(1).split())
    admitted = set(all_variants())
    on_el10 = set()
    for variant in sorted(admitted):
        out = subprocess.run(
            ["bash", str(ROOT / "scripts/resolve-flavor.sh"), variant, "tuna", "0"],
            capture_output=True, text=True, check=True,
        ).stdout
        if 'CONTAINERFILE="Containerfile.el10"' in out:
            on_el10.add(variant)
    assert listed == on_el10


# Scripts and actions that the PR image path never runs. The detector lists them
# explicitly, so a new script defaults to the full matrix.
NON_BUILD_PATHS = [
    "scripts/installer-walkthrough.py", "scripts/run-walkthrough.sh",
    "scripts/install-checkpoints.py", "scripts/iso_media_provenance.py",
    "scripts/collect-qualification-receipt.py", "scripts/summarize-strict-legs.py",
    "scripts/strict-journal-extract.py", "scripts/live-overlay-matrix.sh",
    "scripts/dispatch-live-overlay.sh", "scripts/fork-simulation.py",
    "scripts/fork-simulation-gh", "scripts/run-fork-simulation.sh",
    "scripts/ci-cleanup.py", "scripts/ci-reap-stale.py", "scripts/lib/ci-scope.sh",
    "scripts/check-installer-fisherman-pins.py",
    "scripts/installer-e2e/run_e2e.py", "scripts/installer-e2e/ocr_fallback.py",
    ".github/actions/setup-just/action.yml", ".github/actions/setup-lima/action.yml",
    ".github/actions/setup-tunaos/action.yml", ".github/scripts/check-action-pins.py",
    ".github/scripts/cosign-retry.sh", ".github/scripts/pr-nudges.sh",
]


@pytest.mark.parametrize("path", NON_BUILD_PATHS)
def test_scripts_and_actions_the_pr_path_never_runs_select_nothing(path):
    assert selected_variants(path) == []
    assert not matches(path)


def test_no_build_entry_point_names_a_path_the_detector_skips():
    entry_points = [
        *ROOT.glob("Containerfile*"), ROOT / "Justfile", ROOT / "scripts/build-image-inner.sh",
        ROOT / "scripts/corral-boot-gate.sh", ROOT / "scripts/install-corral.sh",
        ROOT / "scripts/setup-kvm-tools.py", ROOT / "scripts/setup-runner-podman.py",
        ROOT / "scripts/resolve-flavor.sh", ROOT / "scripts/get-base-image.sh",
        *(p for p in (ROOT / "build_scripts").rglob("*") if p.is_file()),
        *(ROOT / ".github/actions").glob("ghcr-login/*"),
        *(ROOT / ".github/actions").glob("prepare-config/*"),
        *(ROOT / ".github/actions").glob("setup-yq/*"),
    ]
    jobs = (
        workflow_text("reusable-build-image", "build_push"),
        workflow_text("build-variant", "generate_matrix"),
    )
    text = "\n".join([p.read_text(errors="replace") for p in entry_points] + list(jobs))
    for path in NON_BUILD_PATHS:
        name = path.rsplit("/", 1)[-1]
        if name in ("ci-cleanup.py", "ci-reap-stale.py"):
            continue  # named only by Justfile's import of just/ci-cleanup.just, not by `build`
        assert name not in text, f"{path} is named on the PR build path"


def workflow_text(name, job):
    data = yaml.safe_load((ROOT / f".github/workflows/{name}.yml").read_text())
    return yaml.dump(data["jobs"][job])


def test_iso_delivery_only_config_edits_select_no_cell_and_no_canary(config_selector):
    script, config, initial, base = config_selector
    with_iso = initial + '[iso_delivery]\nretained_r2_isos = ["a.iso"]\n'
    config.write_text(with_iso)
    subprocess.run(["git", "add", "tunaos.toml"], cwd=config.parent, check=True)
    subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qm", "iso"],
        cwd=config.parent, check=True,
    )
    base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=config.parent, text=True).strip()
    config.write_text(with_iso.replace('"a.iso"', '"a.iso", "b.iso"') + "# comment\n")
    assert selected_variants("tunaos.toml", script=script, base=base) == []
    canary = subprocess.run(
        ["bash", str(script.parent / "canary-cell-inputs.sh")], input="tunaos.toml\n", text=True,
        capture_output=True, env={**os.environ, "TUNA_PR_BASE_SHA": base},
    )
    assert canary.returncode == 1
    # An iso_delivery edit next to a variant edit still selects that variant, and
    # the canaries run for it.
    config.write_text(with_iso.replace('"a.iso"', '"b.iso"').replace("arch:old", "arch:new"))
    assert selected_variants("tunaos.toml", script=script, base=base) == ["marlin"]
    canary = subprocess.run(
        ["bash", str(script.parent / "canary-cell-inputs.sh")], input="tunaos.toml\n", text=True,
        capture_output=True, env={**os.environ, "TUNA_PR_BASE_SHA": base},
    )
    assert canary.returncode == 0
    # A change to the shared config next to it restores the full matrix.
    config.write_text(with_iso.replace("TunaOS", "Fork"))
    assert selected_variants("tunaos.toml", script=script, base=base) == all_variants()


NON_IMAGE_VERSIONS = IMAGE_VERSIONS.replace(
    "packages:\n",
    "  - name: fisherman-golang\n    image: docker.io/library/golang\n    tag: 1.27\n"
    f"    digest: {_digest('1')}\n"
    "  - name: nvidia-driver-selinux-el10\n    image: ghcr.io/tuna-os/tunaos-packages\n"
    f"    tag: nvidia-driver-selinux-el10\n    digest: {_digest('f')}\n"
    "  - name: nvidia-driver-selinux-fc44\n    image: ghcr.io/tuna-os/tunaos-packages\n"
    f"    tag: nvidia-driver-selinux-fc44\n    digest: {_digest('e')}\n"
    "packages:\n",
) + (
    "downloads:\n"
    "  jsonschema: \"4.26.0\"\n"
    f"  fisherman: \"{'2' * 40}\"\n"
    "  bootc_installer: \"v1\"\n"
    "  bootc_installer_sha256:\n"
    f"    x86_64: \"{'3' * 64}\"\n"
    f"    aarch64: \"{'4' * 64}\"\n"
    f"  corral: \"{'5' * 40}\"\n"
)


@pytest.fixture
def non_image_versions_selector(image_versions_selector):
    script, versions, _ = image_versions_selector
    versions.write_text(NON_IMAGE_VERSIONS)
    env = {**os.environ, "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"}
    for args in (["add", "image-versions.yaml"], ["commit", "-m", "non-image pins"]):
        subprocess.run(["git", *args], cwd=versions.parent, env=env, check=True, capture_output=True)
    base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=versions.parent, text=True).strip()
    return script, versions, base


@pytest.mark.parametrize("change", [
    lambda s: s.replace(_digest("1"), _digest("6")),
    lambda s: s.replace(_digest("f"), _digest("6")),
    lambda s: s.replace(_digest("e"), _digest("6")),
    lambda s: s.replace("2" * 40, "7" * 40),
    lambda s: s.replace('bootc_installer: "v1"', 'bootc_installer: "v2"').replace("3" * 64, "8" * 64),
    lambda s: s.replace(_digest("1"), _digest("6")).replace("4" * 64, "9" * 64),
])
def test_pins_no_image_build_reads_select_no_cell(non_image_versions_selector, change):
    script, versions, base = non_image_versions_selector
    versions.write_text(change(NON_IMAGE_VERSIONS))
    assert selected_variants("image-versions.yaml", script=script, base=base) == []


@pytest.mark.parametrize("change", [
    lambda s: s.replace("5" * 40, "a" * 40),  # downloads.corral is installed into the boot gate
    lambda s: s.replace('jsonschema: "4.26.0"', 'jsonschema: "4.27.0"'),
    lambda s: s.replace(_digest("a"), _digest("d")).replace(_digest("1"), _digest("6")),
    lambda s: s.replace("tag: 1.27", "tag: 1.28"),
])
def test_non_image_pins_next_to_an_image_input_keep_that_input_s_cells(non_image_versions_selector, change):
    script, versions, base = non_image_versions_selector
    versions.write_text(change(NON_IMAGE_VERSIONS))
    assert selected_variants("image-versions.yaml", script=script, base=base) == all_variants()


def test_pr_images_skip_drafts_and_start_when_a_draft_is_marked_ready():
    wf = yaml.safe_load(WORKFLOW.read_text())
    assert "ready_for_review" in wf[True]["pull_request"]["types"]
    assert "!github.event.pull_request.draft" in wf["jobs"]["tuna_build_inputs"]["if"]


def test_el10_desktops_build_arm64_before_merge():
    """tunaOS#5973: the arm64 image build is the proof for the arm64 cells, so
    the pull request runs it, publishing nothing."""
    jobs = workflow()["jobs"]
    job = jobs["arm64_el10_gnome"]
    canary = jobs["canary_cells"]
    assert job["strategy"]["matrix"] == {
        "variant": ["yellowfin", "albacore", "skipjack"],
        "flavor": ["gnome", "cosmic", "xfce"],
    }
    for key in ("needs", "if", "permissions", "uses"):
        assert job[key] == canary[key], key
    assert "secrets" not in job
    inputs = job["with"]
    assert inputs["flavor"] == "${{ matrix.flavor }}"
    assert inputs["publish"] is False
    assert inputs["sbom"] is False
    assert inputs["platforms"] == "linux/arm64"
    assert json.loads(inputs["platforms-json"]) == [
        {"platform": "linux/arm64", "safeplatform": "linux-arm64"}
    ]
