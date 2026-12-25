"""Icefish is an in-tree sibling: icefish/, the root flake.nix and build-icefish.yml.

The flavor list has one source, the icefish record of tunaos.toml. The flake
reads it at evaluation and the workflow reads it in its resolve job. These
tests hold the two readers, the schema of an in-tree sibling, and the
knowledge the workflow carries over from tuna-os/icefish.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/build-icefish.yml"
FLAKE = ROOT / "flake.nix"
RESOLVER = ROOT / "scripts/icefish-flavors.py"
SPEC = importlib.util.spec_from_file_location("icefish_config_under_test", ROOT / "scripts/lib/tunaos_config.py")
config = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(config)


def record(document=None) -> dict:
    document = document or config.load()
    return next(s for s in document["sibling_images"] if s["id"] == "icefish")


def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())


def triggers() -> dict:
    doc = workflow()
    return doc.get("on", doc.get(True))


def steps_text(job: str) -> str:
    return "\n".join(str(step.get("run", "")) for step in workflow()["jobs"][job]["steps"])


# ── the record and the schema ──────────────────────────────────────────────


def test_icefish_is_built_in_this_repository():
    icefish = record()
    assert "repo" not in icefish
    assert (ROOT / icefish["path"]).is_dir()
    assert (ROOT / ".github/workflows" / icefish["workflow"]) == WORKFLOW


@pytest.mark.parametrize("change", [
    {"repo": "tuna-os/icefish"},            # both repo and path
    {"path": None},                         # neither
    {"path": "../icefish"},
    {"path": "/icefish"},
    {"path": "icefish/../.."},
])
def test_an_in_tree_sibling_needs_exactly_one_relative_path(change):
    document = config.load()
    icefish = record(document)
    for key, value in change.items():
        if value is None:
            icefish.pop(key)
        else:
            icefish[key] = value
    with pytest.raises(config.ConfigError):
        config.validate(document)


# ── one flavor list ────────────────────────────────────────────────────────


def resolved(root: Path = ROOT) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(RESOLVER), "--root", str(root)],
                          capture_output=True, text=True)


def test_the_resolver_prints_base_then_the_lowercased_desktops():
    proc = resolved()
    assert proc.returncode == 0, proc.stderr
    flavors = json.loads(proc.stdout)
    assert flavors == ["base"] + [d.lower() for d in record()["desktops"]]


def test_the_resolver_follows_a_desktop_added_to_the_record(tmp_path):
    source = (ROOT / "tunaos.toml").read_text()
    head, sep, tail = source.partition('id = "icefish"')
    # A desktop the record does not list yet (the record rejects duplicates).
    assert "Hyprland" not in record()["desktops"]
    tail = re.sub(r'^desktops = \[', 'desktops = ["Hyprland", ', tail, count=1, flags=re.M)
    (tmp_path / "tunaos.toml").write_text(head + sep + tail)
    proc = resolved(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)[:2] == ["base", "hyprland"]


def test_every_declared_desktop_has_a_module_and_a_flake_entry():
    flake = FLAKE.read_text()
    known = flake[flake.index("known = {"):flake.index("# base, then the desktops")]
    for desktop in record()["desktops"]:
        name = desktop.lower()
        assert (ROOT / "icefish/modules/desktops" / f"{name}.nix").is_file(), name
        assert re.search(rf"^\s+{name} = \{{", known, re.M), f"flake.nix known has no {name}"


def test_the_flake_reads_the_record_from_tunaos_toml():
    flake = FLAKE.read_text()
    assert "builtins.readFile ./tunaos.toml" in flake
    assert '"icefish"' in flake and "record.desktops" in flake
    # The installer pins are this tree's, not a second copy in flake inputs.
    assert "medium.fisherman_ref" in flake
    assert "installer-medium/frontends/gnome-setup/PIN" in flake
    inputs = flake[flake.index("inputs = {"):flake.index("outputs =")]
    assert "tuna-os/tunaOS" not in inputs and "tuna-os/installer" not in inputs


def test_derivations_read_filtered_sources_not_the_whole_tree():
    flake = FLAKE.read_text()
    assert "lib.fileset.toSource" in flake
    # Every Icefish file the outputs name comes from the filtered source.
    assert not re.search(r'(?<![\w/])\./(modules|pkgs|tests|patches)/', flake)


# ── the workflow ───────────────────────────────────────────────────────────


def test_the_matrix_comes_from_the_resolve_job():
    jobs = workflow()["jobs"]
    assert "scripts/icefish-flavors.py" in steps_text("resolve")
    assert jobs["build"]["strategy"]["matrix"]["flavor"] == (
        "${{ fromJSON(needs.changed.outputs.flavors || needs.resolve.outputs.flavors) }}")
    assert "needs.resolve.outputs.flavors" in str(jobs["eval"]["steps"])


def test_eval_checks_nix_formatting():
    flake = FLAKE.read_text()
    assert "formatter.${system}" in flake
    assert "nix fmt -- --ci" in steps_text("eval")


def test_the_workflow_runs_on_its_inputs_nightly_and_on_dispatch():
    on = triggers()
    assert on["schedule"] and "workflow_dispatch" in on
    for event in ("push", "pull_request"):
        paths = on[event]["paths"]
        for needed in ("icefish/**", "flake.nix", "flake.lock", "tunaos.toml",
                       "installer-medium/**", ".github/workflows/build-icefish.yml"):
            assert needed in paths, f"{event} paths miss {needed}"


def test_the_image_name_follows_the_repository_owner():
    assert workflow()["env"]["IMAGE"] == "ghcr.io/${{ github.repository_owner }}/icefish"
    assert "ghcr.io/tuna-os" not in WORKFLOW.read_text()


def test_the_vm_tests_keep_their_disks_on_runner_temp():
    text = steps_text("build")
    assert text.count('export TMPDIR="$RUNNER_TEMP" XDG_RUNTIME_DIR="$RUNNER_TEMP/xdg"') == 2


def test_only_main_pushes_and_signs():
    for step in workflow()["jobs"]["build"]["steps"]:
        if step.get("name") in ("Push", "Sign") or "cosign-installer" in str(step.get("uses", "")):
            condition = step["if"]
            assert "github.ref == 'refs/heads/main'" in condition
            assert "github.event_name != 'pull_request'" in condition
            assert "matrix.flavor != 'niri'" in condition


# ── the key signature (#5491) ──────────────────────────────────────────────


SIGN_KEY = ROOT / "icefish/ci/sign-key.sh"
REF = "ghcr.io/example/icefish@sha256:" + "0" * 64


def owner() -> str:
    """The owner of the published image, which names its key file."""
    return record()["image"].split("/")[1]


def sign_key(tmp_path, key, status=0, as_function=False, ref=REF):
    """Run sign-key.sh with a stub cosign; return the process and its arguments."""
    log = tmp_path / "cosign.args"
    stub = f'printf "%s\\n" "$@" >"{log}"; exit {status}'
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "COSIGN_PASSWORD": "pass-word-value"}
    if key is not None:
        env["COSIGN_PRIVATE_KEY"] = key
    command = ["bash", str(SIGN_KEY), ref]
    if as_function:
        # niri-gpu.sh has no cosign binary, only a shell function around nix run.
        command = ["bash", "-c", f'cosign() (\n{stub}\n); export -f cosign; bash "$0" "$1"',
                   str(SIGN_KEY), ref]
    else:
        (tmp_path / "cosign").write_text(f"#!/bin/sh\n{stub}\n")
        (tmp_path / "cosign").chmod(0o755)
    proc = subprocess.run(command, env=env, capture_output=True, text=True)
    return proc, log.read_text().split() if log.exists() else None


@pytest.mark.parametrize("key", [None, ""])
def test_without_a_key_the_key_signature_is_skipped(tmp_path, key):
    proc, args = sign_key(tmp_path, key)
    assert proc.returncode == 0, proc.stderr
    assert "::notice::" in proc.stdout
    assert args is None


@pytest.mark.parametrize("as_function", [False, True])
def test_with_a_key_cosign_attaches_a_sig_signature(tmp_path, as_function):
    proc, args = sign_key(tmp_path, "private-key-value", as_function=as_function)
    assert proc.returncode == 0, proc.stderr
    assert args == ["sign", "--yes", "--key", "env://COSIGN_PRIVATE_KEY",
                    "--new-bundle-format=false", "--use-signing-config=false", REF]
    for secret in ("private-key-value", "pass-word-value"):
        assert secret not in proc.stdout + proc.stderr


def test_a_failed_key_signature_fails_the_job(tmp_path):
    proc, args = sign_key(tmp_path, "private-key-value", status=1)
    assert args is not None
    assert proc.returncode != 0


# Machines require the signature once the owner's public key is committed, so
# a publish that cannot make a matching one must not pass.


def own_ref() -> str:
    return record()["image"] + "@sha256:" + "0" * 64


def test_the_owner_of_the_image_has_a_committed_public_key():
    pub = (ROOT / f"icefish/keys/{owner()}.pub").read_text().split()
    assert pub[:3] == ["-----BEGIN", "PUBLIC", "KEY-----"]
    assert "PRIVATE" not in pub


@pytest.mark.parametrize("key", [None, ""])
def test_without_a_key_an_image_that_machines_check_fails(tmp_path, key):
    proc, args = sign_key(tmp_path, key, ref=own_ref())
    assert proc.returncode != 0
    assert "::error::" in proc.stdout
    assert args is None


def test_the_signature_is_checked_against_the_committed_public_key(tmp_path):
    log = tmp_path / "cosign.calls"
    (tmp_path / "cosign").write_text(f'#!/bin/sh\necho "$*" >>"{log}"\n[ "$1" != verify ]\n')
    (tmp_path / "cosign").chmod(0o755)
    proc = subprocess.run(
        ["bash", str(SIGN_KEY), own_ref()],
        env={"PATH": f"{tmp_path}:/usr/bin:/bin", "COSIGN_PRIVATE_KEY": "another-key"},
        capture_output=True, text=True, check=False)
    sign, verify = log.read_text().splitlines()
    assert sign.startswith("sign ")
    assert verify == (f"verify --key {SIGN_KEY.parent}/../keys/{owner()}.pub"
                      f" --new-bundle-format=false {own_ref()}")
    # A private key that does not match the public one fails the publish.
    assert proc.returncode != 0


def test_the_image_root_carries_what_its_policy_names():
    """`podman run IMAGE bootc install` reads policy.json from the image root."""
    patch = (ROOT / "icefish/patches/nixos-bootc-image-policy.patch").read_text()
    added = "\n".join(line[1:] for line in patch.splitlines() if line.startswith("+"))
    for prefix in ("pki/containers/", "containers/registries.d/"):
        assert prefix in added


def test_the_hosted_publish_path_adds_the_key_signature():
    steps = workflow()["jobs"]["build"]["steps"]
    sign = next(s for s in steps if s.get("name") == "Sign")
    run = sign["run"]
    assert run.index('cosign sign --yes "${IMAGE}@${DIGEST}"') < run.index(
        'icefish/ci/sign-key.sh "${IMAGE}@${DIGEST}"')
    for name in ("COSIGN_PRIVATE_KEY", "COSIGN_PASSWORD"):
        assert sign["env"][name] == "${{ secrets.%s }}" % name
        assert [s.get("name") for s in steps if name in (s.get("env") or {})] == ["Sign"]


def test_the_gpu_publish_path_adds_the_key_signature():
    step = next(s for s in workflow()["jobs"]["niri-gpu"]["steps"] if "PUSH" in (s.get("env") or {}))
    push = step["env"]["PUSH"].removeprefix("${{ ").removesuffix(" && '1' || '0' }}")
    for name in ("COSIGN_PRIVATE_KEY", "COSIGN_PASSWORD"):
        assert step["env"][name] == "${{ %s && secrets.%s || '' }}" % (push, name)
        # By name only: a value on the command line shows in the process list.
        assert re.search(rf"-e {name}(?![=\w])", step["run"])
    script = (ROOT / "icefish/ci/niri-gpu.sh").read_text()
    assert script.index("export -f cosign") < script.index("icefish/ci/sign-key.sh")
    assert script.index('cosign sign --yes "${IMAGE}@') < script.index("icefish/ci/sign-key.sh")


def test_the_gpu_job_never_runs_pull_request_code_and_survives_other_flavors():
    job = workflow()["jobs"]["niri-gpu"]
    assert job["runs-on"] == "tuna-iso-gpu"
    condition = " ".join(job["if"].split())
    assert "!cancelled()" in condition
    assert "github.event_name != 'pull_request'" in condition
    run = steps_text("niri-gpu")
    command = "\n".join(line for line in run.splitlines() if not line.lstrip().startswith("#"))
    assert "icefish/ci/niri-gpu.sh" in command and (ROOT / "icefish/ci/niri-gpu.sh").is_file()
    # --privileged makes crun mount a new sysfs, which the runner pod forbids.
    assert "--privileged" not in command
    for flag in ("--cap-add=all", "--network host", "seccomp=unconfined"):
        assert flag in command, flag


def test_a_gpu_only_dispatch_skips_the_matrix_and_never_publishes():
    jobs = workflow()["jobs"]
    assert triggers()["workflow_dispatch"]["inputs"]["gpu_only"]["type"] == "boolean"
    for job in ("eval", "packages", "build"):
        assert "!inputs.gpu_only" in jobs[job]["if"], job
    push = next(s for s in jobs["niri-gpu"]["steps"] if "PUSH" in (s.get("env") or {}))["env"]["PUSH"]
    assert "!inputs.gpu_only" in push


# ── the brand comes from tunaos.toml ───────────────────────────────────────


BRAND_LITERAL = re.compile(r"TunaOS|tunaOS|tunaos\.org|Icefish|\"icefish\"|tuna-os/")


@pytest.mark.parametrize("module", sorted((ROOT / "icefish/modules").rglob("*.nix")), ids=lambda p: p.name)
def test_no_module_names_the_brand(module):
    """Name, URLs, image and assets come from the brand option (flake.nix brandOf)."""
    code = [line.split("#", 1)[0] for line in module.read_text().splitlines()]
    hits = [line.strip() for line in code if BRAND_LITERAL.search(line)]
    assert not hits, f"{module.name}: brand literal in code: {hits}"


def test_the_brand_check_changes_the_project_and_the_image():
    flake = FLAKE.read_text()
    check = flake[flake.index("brand-follows-config ="):]
    check = check[:check.index("pkgs.runCommand")]
    for field in ("project", "id = ", "image = "):
        assert field in check
    for fact in ("NAME", "HOME_URL", "hostname", "image-ref", "first-boot greeting"):
        assert f'"{fact}"' in check, fact
    assert "brand-follows-config" in str(workflow()["jobs"]["eval"]["steps"])


def test_the_update_signature_check_runs_in_eval():
    """#5491: the signature policy is proven on every eval, with no key of ours."""
    assert "update-signature-policy =" in FLAKE.read_text()
    assert ".#checks.x86_64-linux.update-signature-policy" in steps_text("eval")


def test_the_workflow_runs_the_update_signature_upgrade_test():
    """#5491: an installed machine accepts a signed update and refuses an unsigned one."""
    assert "base-update-signature =" in FLAKE.read_text()
    assert (ROOT / "icefish/tests/update-signature.nix").is_file()
    check = ".#checks.x86_64-linux.base-update-signature"
    assert f"{check}.drvPath" in steps_text("eval")
    job = workflow()["jobs"]["update-signature"]
    text = steps_text("update-signature")
    assert f"{check}.driver" in text and "bin/nixos-test-driver" in text
    # Pull requests and main pushes alike, whichever flavors changed.
    assert "github.event_name" not in job["if"] and "changed" not in job["needs"]
    # Throwaway keys only: no secret and no write permission.
    assert "secrets." not in json.dumps(job)
    assert "write" not in json.dumps(job.get("permissions", {}))
    assert any("upload-artifact" in str(s.get("uses", "")) for s in job["steps"])


def test_the_record_carries_a_branding_row():
    branding = record()["branding"]
    assert set(branding) == {"accent", "gnome_accent", "base", "homage", "plymouth"}
    assert (ROOT / "system_files/usr/share/plymouth/themes" / branding["plymouth"]).is_dir()


def flake_inputs():
    """Every path outside the flake's own file that flake.nix reads."""
    code = "\n".join(line.split("#", 1)[0] for line in FLAKE.read_text().splitlines())
    found = {p.rstrip("/") for p in re.findall(r"(?<![\w.])\./([\w][\w./-]*)", code)}
    return sorted(found)


def filter_covers(path, paths):
    """A `paths:` list covers a file by name, and a file or directory through `<dir>/**`."""
    return path in paths or any(
        f.endswith("/**") and (path + "/").startswith(f[:-2]) for f in paths
    )


def test_the_workflow_runs_on_every_input_the_flake_reads():
    on = triggers()
    inputs = flake_inputs()
    assert inputs, "found no ./ path in flake.nix"
    for event in ("push", "pull_request"):
        missing = [p for p in inputs if not filter_covers(p, on[event]["paths"])]
        assert not missing, f"{event} paths miss flake inputs: {missing}"


# ── the FlatPark remote and its apps (#5243) ───────────────────────────────


def test_the_default_apps_follow_the_remotes_tunaos_toml_declares():
    flake = FLAKE.read_text()
    remotes = flake[flake.index("flatparkOf ="):flake.index("# The installer pins are")]
    assert "config.flatpak_remotes.flatpark" in remotes
    assert "config.flatpak_preinstall" in remotes
    assert "policy.common" in remotes and "policy.desktop_additions" in remotes
    # FlatPark apps are kept when the flavor registers FlatPark.
    assert 'optional (flatparkOf flavor != null) "flatpark"' in remotes
    assert 'app.remote or "flathub" == "flathub"' not in remotes
    # No app list is copied into Nix.
    for name in ("flake.nix", "icefish/modules/icefish-base.nix"):
        assert "org.tunaos." not in (ROOT / name).read_text(), name
    for target in ("icefish.flatparkRemote = flatparkOf flavor;",
                   "flatparkRemote = flatparkOf name;", 'flatparkRemote = flatparkOf "niri";'):
        assert target in flake, target


def test_the_flatpark_remote_is_registered_with_its_pinned_key():
    module = (ROOT / "icefish/modules/icefish-base.nix").read_text()
    assert '"flatpak/remotes.d/flatpark.flatpakrepo"' in module
    assert "cfg.flatparkRemote.url" in module
    assert "cfg.flatparkRemote.gpg_fingerprint" in module
    # The check is the one the other bases run, not a second copy of it.
    assert "cfg.flatpakrepoPin" in module
    assert "./build_scripts/lib/flatpakrepo-pin.sh" in FLAKE.read_text()
    pinned = config.load()["flatpak_remotes"]["flatpark"]["gpg_fingerprint"]
    assert pinned not in module + FLAKE.read_text()


def test_the_vm_test_checks_the_flatpark_remote():
    text = (ROOT / "icefish/tests/install-boot.nix").read_text()
    assert "grep -qx flatpark" in text


@pytest.mark.parametrize("remotes", [["flathub"], ["flathub", "flatpark"]], ids=["base", "desktop"])
def test_the_branding_check_accepts_the_remotes_icefish_registers(tmp_path, remotes):
    """The image declares its remotes; without the list the check wants Flathub only."""
    urls = {"flathub": "https://dl.flathub.org/repo/", "flatpark": "https://dl.flatpark.org/"}
    args = []
    for name in remotes:
        repo = tmp_path / f"{name}.flatpakrepo"
        repo.write_text(f"[Flatpak Repo]\nTitle={name}\nUrl={urls[name]}\n")
        args.append(f"{name}={repo}")
    share = tmp_path / "usr/share/tunaos"
    share.mkdir(parents=True)
    script = ROOT / "icefish/modules/flatpak-remotes-expected.sh"
    (share / "flatpak-remotes.expected").write_text(
        subprocess.run(["bash", script, *args], check=True, capture_output=True, text=True).stdout)
    flatpak = tmp_path / "flatpak"
    listing = "".join(f"{name}\\t{urls[name]}\\n" for name in remotes)
    flatpak.write_text(f"#!/bin/sh\nprintf '{listing}'\n")
    flatpak.chmod(0o755)
    check = ROOT / "build_scripts/checks/verify-branding-runtime.sh"
    program = ("BRANDING_ADVISORY_IDS=(); BRANDING_CHECK_IDS=(); "
               "declare -A BRANDING_CHECK_STATUS BRANDING_CHECK_DETAIL; "
               f"source {check}; check_flatpak_remotes")
    out = subprocess.run(
        ["bash", "-c", program],
        env={"PATH": f"{tmp_path}:/usr/bin:/bin", "TUNAOS_BRANDING_ROOT": str(tmp_path)},
        check=True, capture_output=True, text=True)
    assert "ok: [flatpak.remotes]" in out.stdout, out.stdout + out.stderr


def test_the_image_installs_the_expected_remotes_and_the_vm_test_checks_them():
    module = (ROOT / "icefish/modules/icefish-base.nix").read_text()
    assert '"${brand.projectId}/flatpak-remotes.expected"' in module
    assert "./flatpak-remotes-expected.sh" in module
    assert "ok: [flatpak.remotes]" in (ROOT / "icefish/tests/install-boot.nix").read_text()
