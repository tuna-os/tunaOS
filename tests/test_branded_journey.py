"""The branded fork journey (#3474): what the fork edits, and what the installed system must show."""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/branded-journey.yml"
REGISTRY = "registry.acme.example.org:5000"
sys.path.append(str(ROOT / "scripts/installer-e2e"))
import fork_brand  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


journey = _load("branded_journey", "scripts/branded-journey.py")


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture(scope="module", params=["rpm", "apt"])
def fork(request, tmp_path_factory):
    """A copy of the tracked tree as one commit, and the plan of the fork made on it."""
    root = tmp_path_factory.mktemp(request.param) / "source"
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True).stdout
    for name in filter(None, tracked.decode().split("\0")):
        source = ROOT / name
        if source.is_symlink() or source.is_file():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, root / name, follow_symlinks=False)
    git(root, "init", "--quiet")
    git(root, "add", "--all", "--force")
    git(root, "-c", "user.name=t", "-c", "user.email=t@invalid", "-c", "commit.gpgsign=false",
        "commit", "--quiet", "--no-verify", "-m", "stock")
    return root, journey.prepare(root, request.param, REGISTRY)


def test_the_fork_edits_the_config_its_generated_files_and_its_own_art(fork):
    root, plan = fork
    changed = set(git(root, "diff", "--name-only", plan["stockCommit"], plan["forkCommit"]).splitlines())
    art = {path for path in changed if path.endswith((".png", ".jpg", ".script", ".plymouth"))}
    assert "tunaos.toml" in changed
    assert changed - art - {"tunaos.toml"} <= journey.RECIPE.GENERATED_PATHS
    assert f"system_files/usr/share/backgrounds/tunaos/{plan['variant']}.jpg" in art


def test_the_update_is_one_more_edit_of_the_config(fork):
    root, plan = fork
    changed = set(git(root, "diff", "--name-only", plan["forkCommit"], plan["updateCommit"]).splitlines())
    assert "tunaos.toml" in changed and changed - {"tunaos.toml"} <= journey.RECIPE.GENERATED_PATHS
    assert plan["fork"] != plan["update"]
    assert git(root, "rev-parse", "HEAD") == plan["forkCommit"]


def test_the_bundle_gives_both_commits_to_a_clone_of_the_stock_tree(fork, tmp_path):
    """The checkout and the registry of the job are gone when someone reads the evidence."""
    root, plan = fork
    bundle = tmp_path / "fork-source.bundle"
    journey.bundle(root, plan, bundle)
    clone = tmp_path / "clone"
    git(tmp_path, "init", "--quiet", str(clone))
    git(clone, "fetch", "--quiet", str(root), plan["stockCommit"])
    git(clone, "fetch", "--quiet", str(bundle), "refs/heads/branded-journey-update")
    assert git(clone, "rev-parse", "FETCH_HEAD", "FETCH_HEAD^") == f"{plan['updateCommit']}\n{plan['forkCommit']}"
    assert bundle.name in WORKFLOW.read_text(encoding="utf-8").split("Upload evidence")[1]


def test_the_splash_of_the_fork_still_asks_for_the_disk_password(fork):
    """A splash with no password prompt leaves the user of an encrypted disk at a still picture."""
    root, plan = fork
    theme = root / "system_files/usr/share/plymouth/themes" / plan["fork"]["theme"]
    script = (theme / f"{theme.name}.script").read_text()
    assert "Plymouth.SetDisplayPasswordFunction(" in script
    assert "fish-" not in script


def test_a_code_change_in_the_fork_stops_the_run(fork):
    root, _ = fork
    (root / "Justfile").write_text("changed\n")
    with (root / "tunaos.toml").open("a") as stream:
        stream.write("\n# edit\n")
    with pytest.raises(journey.JourneyError, match="Justfile"):
        journey.commit(root, "x", {"tunaos.toml"})
    git(root, "reset", "--hard", "--quiet")


EXPECTED = {"home_url": "https://acme.example.org", "theme": "acmeos", "package": "tree",
            "splash_sha256": "a" * 64, "wallpaper_sha256": "b" * 64}


def _guest(**changes):
    seen = {**EXPECTED, **changes}
    return lambda _command, timeout=120: (0, "".join(f"{k}={v}\n" for k, v in seen.items() if v is not None))


def test_the_brand_passes_only_when_every_value_is_the_one_of_the_fork():
    assert fork_brand.check(_guest(), EXPECTED)["status"] == "pass"
    for key in EXPECTED:
        for wrong in ("stock", None):
            record = fork_brand.check(_guest(**{key: wrong}), EXPECTED)
            assert record["status"] == "fail" and key in record["error"]
    assert fork_brand.check(lambda _c, timeout=120: (1, "no answer"), EXPECTED)["status"] == "fail"


def test_the_brand_command_is_valid_shell():
    command = fork_brand.read_command(EXPECTED)
    assert subprocess.run(["bash", "-n", "-c", command], check=False).returncode == 0


def test_the_guest_gets_the_address_and_certificate_of_the_registry(tmp_path):
    certificate, sent = tmp_path / "ca.crt", []
    certificate.write_text("CERT\nDATA\n")

    def root(command, timeout=120):
        sent.append(command)
        return 0, ""

    fork_brand.trust_registry(root, REGISTRY, certificate)
    assert f"/etc/containers/certs.d/{REGISTRY}/ca.crt" in sent[0] and "CERT\nDATA" in sent[0]
    assert "10.0.2.2 registry.acme.example.org'" in sent[0]
    with pytest.raises(RuntimeError):
        fork_brand.trust_registry(root, "host:5000; rm", certificate)
    with pytest.raises(RuntimeError):
        fork_brand.trust_registry(lambda _c, timeout=120: (1, "read-only"), REGISTRY, certificate)


def test_a_fork_updates_with_bootc_upgrade():
    run_e2e = _load("run_e2e_for_journey", "scripts/installer-e2e/run_e2e.py")
    sent = []

    def root(command, timeout=120):
        sent.append(command)
        return 0, "rc=0 boot=b last=x"

    clock = iter(range(0, 100_000, 5))
    result = run_e2e.watched_bootc_switch(root, "r.example:5000/a/b@sha256:" + "a" * 64, upgrade=True,
                                          clock=lambda: next(clock), sleep=lambda _s: None)
    assert result["rc"] == 0
    assert "bootc upgrade;" in sent[0] and "bootc switch" not in sent[0]


def test_the_workflow_can_publish_nothing():
    document = yaml.safe_load(WORKFLOW.read_text())
    assert document["permissions"] == {}
    for job in document["jobs"].values():
        assert job["permissions"] == {"contents": "read"}
    text = WORKFLOW.read_text()
    assert "secrets." not in text and "podman login" not in text


def test_the_label_run_takes_only_branches_of_this_repository():
    document = yaml.safe_load(WORKFLOW.read_text())
    condition = document["jobs"]["journey"]["if"]
    assert "github.event.pull_request.head.repo.full_name == github.repository" in condition
    assert document[True]["pull_request"]["types"] == ["labeled"]
