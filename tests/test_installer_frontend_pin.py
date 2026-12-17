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


# --- bump: the pins follow what tuna-os/installer promotes ------------------------

OLD = "25452dd3d942737da0383a1b8e81fb383726cebe"
NEW = "8365a117680a129ca0d3eb0185afe751d09bce14"
D86, DARM = "sha256:" + "11" * 32, "sha256:" + "22" * 32


def labels(sha, arch, runtime="org.kde.Platform/{arch}/6.11", app="org.tunaos.InstallerKde"):
    return {
        "org.flatpak.subject": f"Built from {sha}",
        "org.flatpak.ref": f"app/{app}/{arch}/master",
        "org.flatpak.metadata": f"[Application]\nname={app}\nruntime={runtime.format(arch=arch)}\n",
    }


def fake_sources(*, tags, on_prod=True, descends=True, client=True, prod_fisherman="submodule",
                 fisherman_head=None, fisherman_contains_pin=True):
    class Src:
        calls = []

        @staticmethod
        def inspect(image):
            return tags[image.rsplit("-", 1)[1]]

        @staticmethod
        def compare(base, head):
            if base == "prod":
                return "behind" if on_prod else "ahead"
            if head == fisherman_head:
                return "ahead" if fisherman_contains_pin else "diverged"
            return "ahead" if descends else "diverged"

        @staticmethod
        def path_type(ref, path):
            return prod_fisherman

        @staticmethod
        def last_commit(ref, path):
            return fisherman_head

        @staticmethod
        def holds_client(image):
            return client

        @staticmethod
        def resolve(ref, arch):
            Src.calls.append((ref, arch))
            return ("ee" if arch == "x86_64" else "ff") * 32

        @staticmethod
        def metadata(ref, arch):
            return "[Extension org.freedesktop.Platform.GL]\nversions = 26.08;1.4\n"

    return Src


def kde_pin():
    return (FRONTENDS / "kde" / "pin.env").read_text().replace(
        fp.parse_pin((FRONTENDS / "kde" / "pin.env").read_text())["SOURCE_COMMIT"], OLD)


def promoted_tags(sha=NEW, **kw):
    return {"x86_64": (D86, labels(sha, "x86_64", **kw)), "aarch64": (DARM, labels(sha, "aarch64", **kw))}


def test_a_promoted_build_moves_the_whole_set(tmp_path):
    text, line = fp.bump_frontend("kde", kde_pin(), fake_sources(tags=promoted_tags()), date="2026-12-17")
    pin = fp.parse_pin(text)
    assert (pin["OCI_DIGEST_x86_64"], pin["OCI_DIGEST_aarch64"], pin["SOURCE_COMMIT"]) == (D86, DARM, NEW)
    assert pin["DAEMON_CLIENT_IN_DIGEST"] == "yes"
    assert pin["OCI_REPO"] == "ghcr.io/tuna-os/bootc-installer"
    assert "->" in line
    # The written pin passes the frontend's own check.
    copy = tmp_path / "kde"
    copy.mkdir()
    for f in ("install.sh", "frontend-common.sh"):
        (copy / f).write_bytes((FRONTENDS / "kde" / f).read_bytes())
    (copy / "pin.env").write_text(text)
    res = subprocess.run(["bash", str(copy / "install.sh"), "--check-pin"], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


def test_a_build_that_is_not_on_prod_is_not_taken():
    """Only installer prod is all-green (promote.yml); a dev build can have red checks."""
    text, line = fp.bump_frontend("kde", kde_pin(), fake_sources(tags=promoted_tags(), on_prod=False), date="d")
    assert text is None and "not on installer prod" in line


def test_a_pin_never_moves_back():
    text, line = fp.bump_frontend("kde", kde_pin(), fake_sources(tags=promoted_tags(), descends=False), date="d")
    assert text is None and "does not descend" in line


def test_two_tags_from_different_commits_are_not_a_set():
    tags = promoted_tags()
    tags["aarch64"] = (DARM, labels(OLD, "aarch64"))
    text, line = fp.bump_frontend("kde", kde_pin(), fake_sources(tags=tags), date="d")
    assert text is None and "not built from one commit" in line


def test_the_current_pin_is_up_to_date_even_off_prod():
    """niri is pinned to a dev build (5643cf17) that prod does not have yet."""
    pin = fp.parse_pin(kde_pin())
    tags = {"x86_64": (pin["OCI_DIGEST_x86_64"], labels(OLD, "x86_64")),
            "aarch64": (pin["OCI_DIGEST_aarch64"], labels(OLD, "aarch64"))}
    text, line = fp.bump_frontend("kde", kde_pin(), fake_sources(tags=tags, on_prod=False), date="d")
    assert text is None and "up to date" in line


def test_a_moved_runtime_takes_both_arches_and_its_mesa():
    src = fake_sources(tags=promoted_tags(runtime="org.kde.Platform/{arch}/6.12"))
    text, line = fp.bump_frontend("kde", kde_pin(), src, date="d")
    pin = fp.parse_pin(text)
    assert pin["RUNTIME_REF"] == "org.kde.Platform//6.12"
    assert (pin["RUNTIME_COMMIT_x86_64"], pin["RUNTIME_COMMIT_aarch64"]) == ("ee" * 32, "ff" * 32)
    assert pin["GL_REF"] == "org.freedesktop.Platform.GL.default//26.08"
    assert ("org.kde.Platform//6.12", "aarch64") in src.calls
    assert "runtime org.kde.Platform//6.11 -> org.kde.Platform//6.12" in line


def test_a_bundle_without_the_daemon_client_says_so():
    text, line = fp.bump_frontend("kde", kde_pin(), fake_sources(tags=promoted_tags(), client=False), date="d")
    assert fp.parse_pin(text)["DAEMON_CLIENT_IN_DIGEST"] == "no"
    assert "DAEMON CLIENT NOT FOUND" in line


def test_another_app_in_the_tag_stops_the_bump():
    with pytest.raises(fp.PinError, match="person must review"):
        fp.bump_frontend("kde", kde_pin(), fake_sources(tags=promoted_tags(app="org.tunaos.InstallerNiri")), date="d")


TOML = 'x = 1\nfisherman_ref = "6a208cf10d5f3e220603d3ae35d86cf200a86ec5"\n'
FISH = "0f" * 20


def test_fisherman_ref_stays_while_prod_has_a_gitlink():
    text, line = fp.bump_fisherman(TOML, fake_sources(tags={}))
    assert text is None and "submodule" in line


def test_fisherman_ref_moves_to_the_newest_prod_commit_that_holds_it():
    text, line = fp.bump_fisherman(TOML, fake_sources(tags={}, prod_fisherman="dir", fisherman_head=FISH))
    assert f'fisherman_ref = "{FISH}"' in text and "x = 1" in text
    text, line = fp.bump_fisherman(
        TOML, fake_sources(tags={}, prod_fisherman="dir", fisherman_head=FISH, fisherman_contains_pin=False))
    assert text is None and "not merged" in line


def test_the_real_pins_and_toml_parse_for_a_bump():
    """bump reads the committed files; a format change must not break it."""
    for d in fp.NATIVE:
        pin = fp.parse_pin((FRONTENDS / d / "pin.env").read_text())
        assert fp.COMMIT.fullmatch(pin["SOURCE_COMMIT"])
    assert fp.FISHERMAN_LINE.search((ROOT / "tunaos.toml").read_text())
