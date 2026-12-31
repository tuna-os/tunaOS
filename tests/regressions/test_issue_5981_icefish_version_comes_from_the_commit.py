"""tunaOS#5981: every Icefish build reported version 0.1.0 and a 1970 date.

`bootc status` showed the same version and date for each build, so a user
could not tell a new image from an old one. The version, the creation date and
the revision now come from the commit that the flake is evaluated from.

Falsification: static -- on the unfixed tree icefish-base.nix sets the literal
"0.1.0" and flake.nix passes no --created, so three of the four tests go red. The
VM tests (icefish/tests/) compare the values with `bootc status`.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]


def code(path):
    return "\n".join(line.split(" #", 1)[0] if not line.lstrip().startswith("#") else ""
                     for line in (ROOT / path).read_text().splitlines())


def test_the_module_has_no_fixed_version():
    base = code("icefish/modules/icefish-base.nix")
    assert "system.image.version = cfg.version;" in base
    option = base[base.index("options.icefish.version"):]
    option = option[:option.index("};")]
    # A default would bring back a version that never changes.
    assert not re.search(r"^\s*default\s*=", option, re.M)


def test_the_published_image_carries_the_commit():
    flake = code("flake.nix")
    build = flake[flake.index("build ="):flake.index("iceSource = lib.fileset")]
    assert "self.lastModifiedDate" in build and "self.shortRev" in build
    for needed in (
        "icefish.version = build.version;",
        "--created ${build.created}",
        "--history.created ${build.created}",
        "org.opencontainers.image.created=${build.created}",
        "org.opencontainers.image.revision=${build.revision}",
    ):
        assert needed in flake, needed


def test_the_build_does_not_read_the_clock():
    for path in ("flake.nix", "icefish/modules/icefish-base.nix"):
        assert "currentTime" not in code(path), path


def test_both_vm_tests_check_bootc_status():
    assert 't.assertEqual(booted["image"]["version"], "${version}")' in code("icefish/tests/install-boot.nix")
    published = code("icefish/tests/published-boot.nix")
    assert "bootc status --format json" in published
    assert "build.version" in published and "build.created" in published
