"""tunaOS#2513: hummingbird:cosmic resolves its package set.

tunaos-hummingbird has no libvorbis, fprintd or libreport-filesystem. libsndfile,
pipewire, cosmic-settings-daemon, xdg-desktop-portal-cosmic, cosmic-greeter and
gvfs (cosmic-files) did not resolve, and hummingbird:cosmic failed every
scheduled build from 2026-09 (latest job 140875516538: "nothing provides
libvorbis.so.0 needed by libsndfile", "cosmic-files requires gvfs", "nothing
provides libreport-filesystem needed by mdadm").

projectbluefin/utah-packages, the digest-pinned repository hummingbird:gnome
already reads, has all three. Measured 2026-12-01 in the pinned base with
`dnf install --assumeno` and the cosmic list: with utah at priority 6 the
transaction resolves (451 packages, 67 from utah). With utah at 4 it fails:
utah's mesa-vulkan-drivers needs libdisplay-info.so.4, and cosmic-comp 1.4.0
from tunaos-hummingbird needs libdisplay-info.so.3. So utah is a gap filler for
cosmic, below tunaos-hummingbird, and the stage that installs cosmic on
hummingbird mounts it. hummingbird:cosmic is a PR canary cell, so a pull
request that breaks the solve builds red before it merges.

Falsification: structural. Remove the utah repo from cosmic's hummingbird
section, give it a priority at or above tunaos-hummingbird's, remove the mount
from the cosmic-hummingbird stage, route hummingbird:cosmic to the plain cosmic
stage, or drop the canary cell, and a test below fails.
"""
from pathlib import Path
import re
import subprocess

import pytest

yaml = pytest.importorskip("yaml")
tomllib = pytest.importorskip("tomllib")

ROOT = Path(__file__).resolve().parents[2]
CONFIG = tomllib.loads((ROOT / "tunaos.toml").read_text())
CONTAINERFILE = (ROOT / "Containerfile.el10").read_text()
INNER = (ROOT / "scripts/build-image-inner.sh").read_text()
MOUNT = "--mount=type=bind,from=utah-packages,source=/repository,target=/run/utah-packages"


def stage(name):
    for block in re.split(r"^FROM ", CONTAINERFILE, flags=re.M):
        if block.split("\n", 1)[0] == f"base-no-de AS {name}":
            return block
    raise AssertionError(f"Containerfile.el10 has no {name} stage")


def build_target(variant, flavor):
    routing = INNER[INNER.index('BUILD_TARGET="${DESKTOP_FLAVOR}"'):]
    routing = routing[:routing.index("\nfi\n") + 4]
    return subprocess.run(["bash", "-c", routing + 'printf %s "$BUILD_TARGET"'],
                          env={"VARIANT": variant, "DESKTOP_FLAVOR": flavor, "PATH": "/usr/bin:/bin"},
                          capture_output=True, text=True, check=True).stdout


def test_cosmic_on_hummingbird_reads_utah_below_the_prefix_repo():
    repos = {r["name"]: r for r in CONFIG["desktops"]["cosmic"]["packages"]["hummingbird"]["repos"]}
    utah = repos["utah-packages"]
    assert utah["baseurl"] == "file:///run/utah-packages"
    assert utah.get("unsigned") is True
    assert utah["priority"] > repos["tunaos-hummingbird"]["priority"], (
        "at a higher precedence utah's libdisplay-info 0.4 hides the 0.3 that "
        "cosmic-comp needs, and the solve fails"
    )


def test_the_cosmic_hummingbird_stage_mounts_utah_and_the_plain_stage_does_not():
    hummingbird = stage("cosmic-hummingbird")
    assert MOUNT in hummingbird
    assert "install-desktop.sh cosmic" in hummingbird
    assert "90-image-info.sh" in hummingbird
    assert "from=utah-packages" not in stage("cosmic"), "other cosmic builds must not pull utah"


@pytest.mark.parametrize("variant,flavor,target", [
    ("hummingbird", "cosmic", "cosmic-hummingbird"),
    ("hummingbird", "tuna", "tuna-hummingbird"),
    ("hummingbird", "gnome", "gnome"),
    ("bonito", "cosmic", "cosmic"),
    ("marlin", "tuna", "tuna"),
])
def test_the_build_engine_selects_the_stage(variant, flavor, target):
    assert build_target(variant, flavor) == target


def test_every_hummingbird_desktop_flavor_has_a_hummingbird_package_section():
    """install-desktop.sh routes hummingbird to packages.hummingbird only. A
    flavor without that section installs nothing and fails the nightly."""
    flavors = [f["id"] for f in CONFIG["variants"]["hummingbird"]["flavors"]]
    assert "cosmic" in flavors
    for flavor in flavors:
        if flavor == "base":
            continue
        assert "hummingbird" in CONFIG["desktops"][flavor]["packages"], flavor


def test_hummingbird_cosmic_is_a_pr_canary_cell():
    workflow = yaml.safe_load((ROOT / ".github/workflows/tuna-pr-images.yml").read_text())
    cells = workflow["jobs"]["canary_cells"]["strategy"]["matrix"]["include"]
    assert {"variant": "hummingbird", "flavor": "cosmic"} in cells


def test_cosmic_on_hummingbird_takes_its_codecs_from_utah():
    """The cosmic contract is strict on hummingbird and needs ffmpeg and
    libgstlibav.so (canary run 46737968341 stopped there). Every ffmpeg-free
    and libavutil-free build in tunaos-hummingbird needs GLIBC_2.44; the base
    has 2.43. The before_install operation installs utah's builds with
    tunaos-hummingbird's excluded."""
    import json
    section = CONFIG["desktops"]["cosmic"]["packages"]["hummingbird"]
    operations = json.loads((ROOT / "scripts/lib/desktop_operations.json").read_text())["before"]
    commands = [operations[name] for name in section.get("before_install", [])]
    codec = [c for c in commands if "gstreamer1-plugin-libav" in c.split()]
    assert codec, "no before_install operation installs the GStreamer libav plugin"
    words = codec[0].split()
    assert "ffmpeg-free" in words
    excluded = re.search(r"--setopt=tunaos-hummingbird\.excludepkgs='([^']+)'", codec[0])
    assert excluded, "the tunaos-hummingbird ffmpeg builds are not excluded"
    patterns = excluded.group(1).split(",")
    import fnmatch
    for name in ("libavutil-free", "libavcodec-free", "libswscale-free", "ffmpeg-free", "libjxl"):
        assert any(fnmatch.fnmatch(name, p) for p in patterns), name


def test_the_codec_operation_takes_libjxl_from_utah():
    """utah's libavcodec-free needs libjxl.so.0.12. A plain `libjxl` request
    resolves to tunaos-hummingbird's 0.11.2 (repo priority 5 beats utah's 6),
    which cannot satisfy it, so the operation excludes that build and utah's
    libjxl 0.12 comes in as libavcodec-free's dependency (tunaOS#5599).

    glycin-loaders in tunaos-hummingbird also provides libjxl.so.0.11 for a
    private copy, which is why libjxl used to be named explicitly: without it
    dnf did not pull a real libjxl for libavcodec-free and ffmpeg could not
    start (run 46789827684). utah's libjxl provides the 0.11 sonames too, so
    excluding the older build keeps both consumers working."""
    import json
    operations = json.loads((ROOT / "scripts/lib/desktop_operations.json").read_text())["before"]
    section = CONFIG["desktops"]["cosmic"]["packages"]["hummingbird"]
    codec = " ".join(operations[name] for name in section["before_install"])
    words = codec.split()
    assert "libjxl" not in words, "an explicit libjxl request resolves to tunaos-hummingbird's older build"
    excluded = re.search(r"--setopt=tunaos-hummingbird\.excludepkgs='([^']+)'", codec)
    assert excluded, "the tunaos-hummingbird libjxl build is not excluded"
    import fnmatch
    assert any(fnmatch.fnmatch("libjxl", p) for p in excluded.group(1).split(",")), (
        "without the libjxl exclude, utah's libjxl 0.12 cannot replace the 0.11.2 "
        "that tunaos-hummingbird's priority pulls in (tunaOS#5599)"
    )


def test_the_codec_operation_excludes_tunaos_hummingbird_libjxl():
    """utah's libavcodec-free needs libjxl.so.0.12; tunaos-hummingbird ships
    libjxl 0.11.2, and dnf fails with "cannot install both libjxl-0.11.2 from
    tunaos-hummingbird and libjxl-0.12.0 from utah" unless the 0.11 build is
    excluded too (canary hummingbird:cosmic, 2026-12-09)."""
    import fnmatch
    import json
    operations = json.loads((ROOT / "scripts/lib/desktop_operations.json").read_text())["before"]
    command = operations["install-hummingbird-utah-codecs"]
    excluded = re.search(r"--setopt=tunaos-hummingbird\.excludepkgs='([^']+)'", command)
    assert excluded
    assert any(fnmatch.fnmatch("libjxl", p) for p in excluded.group(1).split(","))


def test_cosmic_on_hummingbird_starts_cosmic_greeter_not_agreety():
    """greetd's own config.toml runs agreety; cosmic-greeter.service runs
    greetd with cosmic-greeter.toml (run 46789827684)."""
    section = CONFIG["desktops"]["cosmic"]["packages"]["hummingbird"]
    assert section.get("display_manager") == "cosmic-greeter"
