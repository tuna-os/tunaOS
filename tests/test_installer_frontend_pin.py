"""installer-medium/frontends/frontend_pin.py: the installer_ref path of
image-installer.yml (a medium that tests a tuna-os/installer commit).

No network, no flatpak: git repositories are built in tmp_path, and the
flathub lookups are injected.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FRONTENDS = ROOT / "installer-medium" / "frontends"
spec = importlib.util.spec_from_file_location("frontend_pin", FRONTENDS / "frontend_pin.py")
fp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fp)

DIGEST = "sha256:" + "ab" * 32
REF = "5643cf17e2edaeb0d4c1ca6e7d111199ea4c0dc4"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True, capture_output=True, text=True,
    ).stdout.strip()


def commit_all(repo: Path) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "c")
    return git(repo, "rev-parse", "HEAD")


def installer(tmp_path: Path, *, fisherman: str, runtime: str = "6.11") -> Path:
    """A tuna-os/installer checkout whose fisherman is in-tree or a gitlink."""
    src = tmp_path / "installer"
    (src / "shared/ci").mkdir(parents=True)
    (src / "frontends/kde/flatpak").mkdir(parents=True)
    (src / "shared/ci/frontends.json").write_text(json.dumps({
        "kde": {
            "app-id": "org.tunaos.InstallerKde",
            "manifest-path": "frontends/kde/flatpak/org.tunaos.InstallerKde.json",
            "flatpak-builder-image": "kde-6.11",
        },
    }))
    (src / "frontends/kde/flatpak/org.tunaos.InstallerKde.json").write_text(
        json.dumps({"runtime": "org.kde.Platform", "runtime-version": runtime})
    )
    git(tmp_path, "init", "-q", str(src))
    git(src, "remote", "add", "origin", "https://github.com/tuna-os/installer")
    if fisherman == "tree":
        (src / "fisherman/fisherman/cmd/fishermand").mkdir(parents=True)
        (src / "fisherman/fisherman/go.mod").write_text("module fisherman\n")
        (src / "fisherman/fisherman/cmd/fishermand/main.go").write_text("package main\n")
    elif fisherman == "gitlink":
        sub = tmp_path / "fisherman"
        git(tmp_path, "init", "-q", str(sub))
        (sub / "fisherman/cmd/fishermand").mkdir(parents=True)
        (sub / "fisherman/go.mod").write_text("module fisherman\n")
        (sub / "fisherman/cmd/fishermand/main.go").write_text("package main\n")
        sub_ref = commit_all(sub)
        git(src, "update-index", "--add", "--cacheinfo", f"160000,{sub_ref},fisherman")
        (src / ".gitmodules").write_text(
            '[submodule "fisherman"]\n\tpath = fisherman\n\turl = https://github.com/tuna-os/fisherman.git\n'
        )
        # What a checkout with submodules has on disk: the module of the
        # submodule at fisherman/fisherman, exactly where the in-tree one sits.
        (src / "fisherman/fisherman/cmd/fishermand").mkdir(parents=True)
        (src / "fisherman/fisherman/go.mod").write_text("module fisherman\n")
        git(src, "add", ".gitmodules", "shared", "frontends")
        git(src, "commit", "-qm", "c")
        return src
    commit_all(src)
    return src


def test_an_in_tree_fisherman_builds_from_the_installer_commit(tmp_path):
    src = installer(tmp_path, fisherman="tree")
    repo, ref = fp.fisherman_source(src)
    assert repo == "https://github.com/tuna-os/installer.git"
    assert ref == git(src, "rev-parse", "HEAD")


def test_a_gitlink_fisherman_builds_from_the_submodule_commit(tmp_path):
    """dev of tuna-os/installer still has fisherman as a gitlink (installer#495
    open); the files of the checked-out submodule must not pass for in-tree."""
    src = installer(tmp_path, fisherman="gitlink")
    repo, ref = fp.fisherman_source(src)
    assert repo == "https://github.com/tuna-os/fisherman.git"
    assert ref == git(tmp_path / "fisherman", "rev-parse", "HEAD")
    assert ref != git(src, "rev-parse", "HEAD")


def test_no_fisherman_at_all_is_an_error(tmp_path):
    src = installer(tmp_path, fisherman="none")
    with pytest.raises(fp.PinError):
        fp.fisherman_source(src)


def test_https_repo_refuses_other_transports():
    assert fp.https_repo("git@github.com:tuna-os/fisherman") == "https://github.com/tuna-os/fisherman.git"
    with pytest.raises(fp.PinError):
        fp.https_repo("file:///tmp/fisherman")


def test_the_row_comes_from_the_checkout_and_must_be_plain(tmp_path):
    src = installer(tmp_path, fisherman="tree")
    row = fp.frontend_row(src, "kde")
    assert row["flatpak-builder-image"] == "kde-6.11"
    with pytest.raises(fp.PinError, match="not a native frontend"):
        fp.frontend_row(src, "gnome")
    table = src / "shared/ci/frontends.json"
    data = json.loads(table.read_text())
    data["kde"]["flatpak-builder-image"] = "kde; rm -rf /"
    table.write_text(json.dumps(data))
    with pytest.raises(fp.PinError, match="plain tag"):
        fp.frontend_row(src, "kde")
    data["kde"]["flatpak-builder-image"] = "kde-6.11"
    data["kde"]["manifest-path"] = "../../etc/passwd.json"
    table.write_text(json.dumps(data))
    with pytest.raises(fp.PinError, match="manifest path"):
        fp.frontend_row(src, "kde")


def test_the_oci_digest_is_the_single_manifest(tmp_path):
    (tmp_path / "index.json").write_text(json.dumps({"manifests": [{"digest": DIGEST}]}))
    assert fp.oci_digest(tmp_path) == DIGEST
    (tmp_path / "index.json").write_text(json.dumps({"manifests": [{"digest": DIGEST}, {"digest": DIGEST}]}))
    with pytest.raises(fp.PinError):
        fp.oci_digest(tmp_path)


def no_lookup(*_):
    raise AssertionError("an unchanged runtime needs no flathub lookup")


@pytest.mark.parametrize("desktop", ["kde", "cosmic", "niri", "xfce"])
def test_the_override_names_the_local_build_and_still_passes_the_pin_check(tmp_path, desktop):
    pin_text = (FRONTENDS / desktop / "pin.env").read_text()
    pin = fp.parse_pin(pin_text)
    text = fp.override_pin(
        pin_text, app_id=pin["APP_ID"], digest=DIGEST, source=REF, arch="x86_64",
        runtime=pin["RUNTIME_REF"], resolve=no_lookup, metadata=no_lookup,
    )
    out = fp.parse_pin(text)
    assert out["OCI_DIGEST_x86_64"] == DIGEST
    assert out["SOURCE_COMMIT"] == REF
    assert out["OCI_REPO"] == fp.LOCAL_REPO
    assert out["RUNTIME_COMMIT_x86_64"] == pin["RUNTIME_COMMIT_x86_64"]
    # The frontend's own pin check accepts the override: no branch, no tag.
    copy = tmp_path / desktop
    copy.mkdir()
    for f in ("install.sh", "frontend-common.sh"):
        (copy / f).write_bytes((FRONTENDS / desktop / f).read_bytes())
        (copy / f).chmod(0o755)
    (copy / "pin.env").write_text(text)
    res = subprocess.run(["bash", str(copy / "install.sh"), "--check-pin"], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


def test_a_moved_runtime_is_resolved_with_its_mesa(tmp_path):
    """xfce's manifest moved from org.gnome.Platform//49 to //51 on installer dev."""
    pin_text = (FRONTENDS / "kde" / "pin.env").read_text()
    calls = []

    def resolve(ref, arch):
        calls.append((ref, arch))
        return "cd" * 32

    meta = "[Runtime]\nname=org.kde.Platform\n\n[Extension org.freedesktop.Platform.GL]\nversions = 26.08;26.08-extra;1.4\nversion = 1.4\n"
    text = fp.override_pin(
        pin_text, app_id="org.tunaos.InstallerKde", digest=DIGEST, source=REF, arch="x86_64",
        runtime="org.kde.Platform//6.12", resolve=resolve, metadata=lambda *_: meta,
    )
    out = fp.parse_pin(text)
    assert out["RUNTIME_REF"] == "org.kde.Platform//6.12"
    assert out["GL_REF"] == "org.freedesktop.Platform.GL.default//26.08"
    assert calls == [("org.kde.Platform//6.12", "x86_64"), ("org.freedesktop.Platform.GL.default//26.08", "x86_64")]


def test_the_override_refuses_another_app_and_a_floating_source():
    pin_text = (FRONTENDS / "kde" / "pin.env").read_text()
    with pytest.raises(fp.PinError, match="app id"):
        fp.override_pin(pin_text, app_id="org.tunaos.InstallerNiri", digest=DIGEST, source=REF,
                        arch="x86_64", runtime="org.kde.Platform//6.11")
    with pytest.raises(fp.PinError):
        fp.override_pin(pin_text, app_id="org.tunaos.InstallerKde", digest=DIGEST, source="dev",
                        arch="x86_64", runtime="org.kde.Platform//6.11")


def test_the_cli_writes_the_override_from_a_checkout(tmp_path):
    src = installer(tmp_path, fisherman="tree")
    oci = tmp_path / "oci"
    oci.mkdir()
    (oci / "index.json").write_text(json.dumps({"manifests": [{"digest": DIGEST}]}))
    out = tmp_path / "pin.env"
    rc = fp.main(["override", "--pin", str(FRONTENDS / "kde/pin.env"), "--checkout", str(src),
                  "--desktop", "kde", "--oci", str(oci), "--arch", "x86_64", "--out", str(out)])
    assert rc == 0
    pin = fp.parse_pin(out.read_text())
    assert pin["SOURCE_COMMIT"] == git(src, "rev-parse", "HEAD")
    assert pin["OCI_DIGEST_x86_64"] == DIGEST
