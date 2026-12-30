"""scripts/rpak-smoke.sh against a stubbed flatpak and rpak (tunaOS#4115).

The real transactions need a built image and the network, so these tests cover
what the script reports: it refuses an unsuitable place, and a step that could
not run is never a pass. They read the `RESULT<TAB>id<TAB>status` lines.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SMOKE = ROOT / "scripts" / "rpak-smoke.sh"
EXTRA_HOST = "extra.example.invalid"

# One fake for both CLIs. State is a JSON file; `install` of the extra-data ref
# fails while its host is blocked in the fake hosts file.
FAKE = f"""#!{sys.executable}
import json, os, sys
state_file = os.environ["FAKE_STATE"]
state = json.load(open(state_file))
argv = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(os.path.basename(sys.argv[0]) + " " + " ".join(argv) + "\\n")
opts = [a for a in argv if a.startswith("-")]
words = [a for a in argv if not a.startswith("-")]
scope = "user" if "--user" in opts else "system"
remotes = state["remotes"].setdefault(scope, {{}})
installed = state["installed"].setdefault(scope, {{}})
def save():
    json.dump(state, open(state_file, "w"))
if "--version" in opts:
    print("Flatpak 1.0-fake")
elif "--default-arch" in opts:
    print("x86_64")
elif not words:
    sys.exit(2)
elif words[0] == "remotes":
    for name, r in remotes.items():
        print("\\t".join([name, r["url"], str(r["prio"]), r["options"]]))
elif words[0] == "remote-add":
    remotes.setdefault(words[1], {{"url": "https://" + words[1] + "/", "prio": 1, "options": scope}})
    save()
elif words[0] == "remote-modify":
    for o in opts:
        if o.startswith("--prio="):
            remotes[words[1]]["prio"] = int(o.split("=", 1)[1])
        if o.startswith("--url="):
            remotes[words[1]]["url"] = o.split("=", 1)[1]
    save()
elif words[0] == "remote-info":
    print("[Runtime]\\nname=x")
    if state["extra_data"]:
        sep = state["extra_sep"]
        print("[Extra Data]\\nNoRuntime=true")
        print("uri" + sep + "http://{EXTRA_HOST}/blob")
        print("size" + sep + "1000")
elif words[0] == "install":
    remote, ref = words[1], words[2]
    if "DoesNotExist" in ref:
        sys.exit(1)
    if "openh264" in ref and "{EXTRA_HOST}" in open(os.environ["SMOKE_HOSTS_FILE"]).read():
        sys.exit(1)
    installed[ref] = remote
    save()
elif words[0] == "update":
    sys.exit(0 if words[1] in installed else 1)
elif words[0] == "uninstall":
    if words[1] not in installed:
        sys.exit(1)
    del installed[words[1]]
    save()
elif words[0] == "info":
    if words[1] not in installed:
        sys.exit(1)
    print(installed[words[1]] if "--show-origin" in opts else "c0ffee" * 10)
elif words[0] == "list":
    for ref in installed:
        print(ref)
elif words[0] == "clean":
    print("nothing to clean")
"""


class Sandbox:
    def __init__(
        self,
        tmp_path: Path,
        *,
        rpak=True,
        extra_data=True,
        extra_sep=" = ",
        remotes=("flathub", "flatpark"),
    ):
        import json

        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        names = ["flatpak"] + (["rpak"] if rpak else [])
        for name in names:
            stub = self.bin / name
            stub.write_text(f"{FAKE}# {name}\n")  # distinct bytes, as the real two are
            stub.chmod(0o755)
        for name, body in (("id", "echo 0"), ("dbus-daemon", "exit 0")):
            stub = self.bin / name
            stub.write_text(f"#!/bin/sh\n{body}\n")
            stub.chmod(0o755)
        self.state = tmp_path / "state.json"
        self.state.write_text(
            json.dumps(
                {
                    "extra_data": extra_data,
                    "extra_sep": extra_sep,
                    "installed": {},
                    "remotes": {
                        "system": {
                            n: {"url": f"https://{n}/", "prio": 1, "options": "system"}
                            for n in remotes
                        }
                    },
                }
            )
        )
        self.log = tmp_path / "calls.log"
        self.log.touch()
        self.hosts = tmp_path / "hosts"
        self.hosts.write_text("127.0.0.1 localhost\n")
        marker = tmp_path / "containerenv"
        marker.touch()
        (tmp_path / "tmp").mkdir()
        (tmp_path / "contract").write_text("version=v0.0.0\n")
        self.env = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "TMPDIR": str(tmp_path / "tmp"),
            "FAKE_STATE": str(self.state),
            "FAKE_LOG": str(self.log),
            "SMOKE_FLATPAK": str(self.bin / "flatpak"),
            "SMOKE_HOSTS_FILE": str(self.hosts),
            "SMOKE_CONTAINER_MARKERS": str(marker),
            "SMOKE_DBUS_SOCKET": str(tmp_path / "no-bus"),
            "SMOKE_RPAK_CONTRACT": str(tmp_path / "contract"),
            "SMOKE_FLATPAK_REPO": str(tmp_path / "repo"),
            "IMAGE_REF": "ghcr.io/example/image:tag",
            "IMAGE_DIGEST": "sha256:" + "0" * 64,
        }

    def run(self, **env):
        return subprocess.run(
            ["bash", str(SMOKE)],
            check=False,
            env={**self.env, **env},
            text=True,
            capture_output=True,
            timeout=60,
        )


def results(res: subprocess.CompletedProcess[str]) -> dict[str, str]:
    rows = [line.split("\t") for line in res.stdout.splitlines() if line.startswith("RESULT\t")]
    return {row[1]: row[2] for row in rows}


def detail(res: subprocess.CompletedProcess[str], step: str) -> str:
    rows = [line.split("\t") for line in res.stdout.splitlines() if line.startswith("RESULT\t")]
    return next(row[3] for row in rows if row[1] == step)


# Flathub serves `uri = x` for openh264; FlatPark refs carry `uri=x`.
@pytest.mark.parametrize("extra_sep", [" = ", "="], ids=["spaced", "unspaced"])
def test_all_steps_report_against_a_working_stub(tmp_path, extra_sep):
    box = Sandbox(tmp_path, extra_sep=extra_sep)
    res = box.run()
    got = results(res)
    assert res.returncode == 0, res.stdout + res.stderr
    assert got.pop("f.extra-data-redeploy") == "observed"
    assert "extra-data-bytes=1000" in detail(res, "f.extra-data-redeploy").split()
    assert set(got.values()) == {"pass"}, got
    for scope in ("system", "user"):
        for remote in ("flathub", "flatpark"):
            for step in ("install", "update", "list", "uninstall"):
                assert f"d.{scope}.{remote}.{step}" in got
            assert f"g.{scope}.{remote}" in got
    assert box.hosts.read_text() == "127.0.0.1 localhost\n"


@pytest.mark.parametrize(
    "entry",
    [
        '{ id = "org.example.FromToml", branch = "stable", remote = "flatpark" }',
        '{id="org.example.FromToml",branch="stable",remote="flatpark"}',
    ],
    ids=["spaced", "unspaced"],
)
def test_flatpark_app_comes_from_tunaos_toml(tmp_path, entry):
    toml = tmp_path / "tunaos.toml"
    toml.write_text(f"[flatpak_preinstall]\ncommon = [\n  {entry},\n]\n")
    box = Sandbox(tmp_path)
    box.run(TUNAOS_TOML=str(toml))
    assert "flatpark org.example.FromToml" in box.log.read_text()


def test_image_without_rpak_fails_and_runs_no_transaction(tmp_path):
    box = Sandbox(tmp_path, rpak=False)
    res = box.run()
    assert res.returncode == 1
    assert results(res)["a.binaries"] == "fail"
    assert "pass" not in {
        v for k, v in results(res).items() if k.startswith(("b.", "c.", "d.", "e.", "g."))
    }
    assert "install" not in box.log.read_text()


@pytest.mark.parametrize("refusal", ["not-a-container", "not-root"])
def test_refuses_to_touch_a_machine_that_is_not_disposable(tmp_path, refusal):
    box = Sandbox(tmp_path)
    env = {}
    if refusal == "not-a-container":
        env["SMOKE_CONTAINER_MARKERS"] = str(tmp_path / "absent")
    else:
        (box.bin / "id").write_text("#!/bin/sh\necho 1000\n")
    res = box.run(**env)
    assert res.returncode == 3
    assert results(res) == {}
    assert box.log.read_text() == ""


def test_a_ref_without_extra_data_leaves_those_steps_not_run(tmp_path):
    res = Sandbox(tmp_path, extra_data=False).run()
    got = results(res)
    assert got["e.extra-data-failure"] == "not run"
    assert got["f.extra-data-redeploy"] == "not run"
    assert res.returncode == 2


def test_an_unwritable_hosts_file_cannot_pass_the_failed_fetch(tmp_path):
    box = Sandbox(tmp_path)
    res = box.run(SMOKE_HOSTS_FILE=str(tmp_path / "missing" / "hosts"))
    assert results(res)["e.extra-data-failure"] == "not run"
    assert res.returncode != 0


def test_a_missing_remote_fails_and_its_transactions_are_not_run(tmp_path):
    res = Sandbox(tmp_path, remotes=("flathub",)).run()
    got = results(res)
    assert got["b.remotes"] == "fail"
    assert got["c.remote-preserved"] == "not run"
    for step in ("install", "update", "list", "uninstall"):
        assert got[f"d.system.flatpark.{step}"] == "not run"
    assert got["g.system.flatpark"] == "not run"
    assert res.returncode == 1


def test_workflow_is_dispatch_only_read_only_and_passes_the_image_through_env():
    yaml = pytest.importorskip("yaml")
    text = (ROOT / ".github" / "workflows" / "rpak-smoke.yml").read_text()
    doc = yaml.safe_load(text)
    assert set(doc.get("on", doc.get(True))) == {"workflow_dispatch"}
    assert doc["permissions"] == {"contents": "read"}
    assert "secrets." not in text
    for job in doc["jobs"].values():
        for step in job["steps"]:
            assert "${{" not in step.get("run", "")
