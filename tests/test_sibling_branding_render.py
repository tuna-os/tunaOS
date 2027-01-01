"""BuildStream siblings render their branding from tunaos.toml.

scripts/branding/render-sibling-branding.py writes the os-release keys,
fastfetch, /etc/issue, the logo, the splash selection and a runtime check for
one [[sibling_images]] record. tuna-os/tromso, brussels, ohio and athens run it
at a pinned commit, so a fork rebrands them in tunaos.toml only. These tests
check that the output follows the config, and that the runtime check passes
on a system that shows it and fails on one that does not.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RENDER = ROOT / "scripts/branding/render-sibling-branding.py"
FASTFETCH_STUB = ROOT / "tests/fixtures/fastfetch-stub.py"
SPEC = importlib.util.spec_from_file_location(
    "sibling_branding_config_under_test", ROOT / "scripts/lib/tunaos_config.py"
)
config_lib = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(config_lib)
CONFIG = config_lib.load(ROOT / "tunaos.toml")
BUILDSTREAM = [s for s in CONFIG["sibling_images"] if "repo" in s]

pytest.importorskip("pyfiglet")


def render(sibling: str, out: Path, config: Path = ROOT / "tunaos.toml") -> dict[str, str]:
    subprocess.run(
        [
            sys.executable,
            str(RENDER),
            "--sibling",
            sibling,
            "--out",
            str(out),
            "--config",
            str(config),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    env = {}
    for line in (out / "branding.env").read_text().splitlines():
        if line and not line.startswith("#"):
            key, _, value = line.partition("=")
            env[key] = subprocess.run(
                ["bash", "-c", f"printf %s {value}"], check=False, capture_output=True, text=True
            ).stdout
    return env


def os_release(path: Path) -> dict[str, str]:
    return {
        k: v.strip('"')
        for k, _, v in (
            l.partition("=")
            for l in path.read_text().splitlines()
            if "=" in l and not l.startswith("#")
        )
    }


def test_every_buildstream_sibling_has_a_branding_row():
    assert BUILDSTREAM, "no BuildStream sibling in tunaos.toml"
    for sibling in BUILDSTREAM:
        assert "branding" in sibling, (
            f"{sibling['id']}: the repository renders its brand from this row"
        )


@pytest.mark.parametrize("sibling", [s["id"] for s in BUILDSTREAM])
def test_the_rendered_files_follow_the_config(tmp_path, sibling):
    out = tmp_path / "out"
    env = render(sibling, out)
    record = next(s for s in BUILDSTREAM if s["id"] == sibling)
    branding = config_lib.variant_branding(CONFIG, sibling)
    project, urls = CONFIG["project"], CONFIG["defaults"]["branding"]
    osr = os_release(out / "os-release")
    name = record.get("name") or sibling[:1].upper() + sibling[1:]
    assert osr["NAME"] == osr["PRETTY_NAME"] == env["SIBLING_NAME"] == name
    assert osr["DEFAULT_HOSTNAME"] == sibling
    assert osr["LOGO"] == project["id"]
    assert osr["HOME_URL"] == urls["homepage"] and osr["BUG_REPORT_URL"] == urls["bug_report"]
    assert osr["VARIANT"] == record["desktops"][0]
    rgb = [str(int(branding["accent"][i : i + 2], 16)) for i in (1, 3, 5)]
    assert osr["ANSI_COLOR"] == "38;2;" + ";".join(rgb)
    rootfs = out / "rootfs"
    fastfetch = (rootfs / "etc/xdg/fastfetch/config.jsonc").read_text()
    assert f"part of {project['name']}" in fastfetch
    built_on = '"key": "built on",\n      "format": '
    assert built_on + json.dumps(branding["base"], ensure_ascii=False) in fastfetch
    assert f'"source": "/usr/share/{project["id"]}/fastfetch/{sibling}.txt"' in fastfetch
    assert "38;2;" + ";".join(rgb) in fastfetch
    assert (rootfs / f"usr/share/{project['id']}/fastfetch/{sibling}.txt").read_text().count(
        "$1"
    ) > 0
    assert (
        f"Theme={branding['plymouth']}\n"
        in (rootfs / "usr/share/plymouth/plymouthd.defaults").read_text()
    )
    assert f"built on {branding['base']}" in (rootfs / "etc/issue").read_text()
    assert (rootfs / f"usr/share/pixmaps/{project['id']}.svg").is_file()
    identity = (rootfs / f"usr/share/{project['id']}/identity.env").read_text()
    assert f"TUNAOS_ACCENT='{branding['accent']}'" in identity
    accent = list((rootfs / "usr/share/glib-2.0/schemas").glob("*accent.gschema.override"))
    assert bool(accent) == (record["desktops"][0] in ("GNOME", "Tuna"))
    if accent:
        assert f"accent-color='{branding['gnome_accent']}'" in accent[0].read_text()
    about = rootfs / "etc/xdg/kcm-about-distrorc"
    assert about.is_file() == (record["desktops"][0] == "KDE")
    if about.is_file():
        assert f"Variant=part of {project['name']}" in about.read_text()
    assert os.access(rootfs / f"usr/libexec/{project['id']}/verify-sibling-branding", os.X_OK)
    wants = (
        rootfs
        / f"usr/lib/systemd/system/multi-user.target.wants/{project['id']}-sibling-branding.service"
    )
    assert wants.is_symlink() and wants.resolve().is_file()


def test_the_output_does_not_change_with_the_commit(tmp_path):
    """A new pin renders the same bytes unless the config changed, so a pin
    bump that does not touch the brand passes the siblings' drift check."""
    sibling = BUILDSTREAM[0]["id"]
    render(sibling, tmp_path / "a")
    render(sibling, tmp_path / "b")
    a = {
        p.relative_to(tmp_path / "a"): p.read_bytes()
        for p in (tmp_path / "a").rglob("*")
        if p.is_file()
    }
    b = {
        p.relative_to(tmp_path / "b"): p.read_bytes()
        for p in (tmp_path / "b").rglob("*")
        if p.is_file()
    }
    assert a == b


def test_a_fork_rebrands_a_sibling_in_the_config_only(tmp_path):
    sibling = BUILDSTREAM[0]
    text = (ROOT / "tunaos.toml").read_text()
    start = text.index(f'id = "{sibling["id"]}"')
    row = text.index("branding = {", start)
    end = text.index("}", row)
    line = text[row:end].replace(
        f'accent = "{sibling["branding"]["accent"]}"', 'accent = "#123456"'
    )
    line = line.replace(f'base = "{sibling["branding"]["base"]}"', 'base = "Example Base"')
    config = tmp_path / "tunaos.toml"
    config.write_text(text[:row] + line + text[end:])
    out = tmp_path / "out"
    render(sibling["id"], out, config)
    assert os_release(out / "os-release")["ANSI_COLOR"] == "38;2;18;52;86"
    assert "built on Example Base" in (out / "rootfs/etc/issue").read_text()
    assert '"format": "Example Base"' in (out / "rootfs/etc/xdg/fastfetch/config.jsonc").read_text()


def booted(tmp_path: Path, sibling: str) -> tuple[Path, Path, dict[str, str]]:
    """A fixture root that shows the rendered brand, and a fastfetch stub."""
    out = tmp_path / "out"
    env = render(sibling, out)
    root = tmp_path / "root"
    shutil.copytree(out / "rootfs", root, symlinks=True)
    (root / "usr/lib").mkdir(parents=True, exist_ok=True)
    (root / "usr/lib/os-release").write_text((out / "os-release").read_text() + 'VERSION_ID="1"\n')
    (root / "etc/os-release").symlink_to("../usr/lib/os-release")
    (root / "proc/sys/kernel").mkdir(parents=True)
    (root / "proc/sys/kernel/hostname").write_text(sibling + "\n")
    theme = root / "usr/share/plymouth/themes" / env["SIBLING_PLYMOUTH"]
    theme.mkdir(parents=True, exist_ok=True)
    (theme / f"{env['SIBLING_PLYMOUTH']}.plymouth").write_text("[Plymouth Theme]\n")
    stubs = tmp_path / "bin"
    stubs.mkdir()
    fastfetch = stubs / "fastfetch"
    shutil.copyfile(FASTFETCH_STUB, fastfetch)
    fastfetch.chmod(0o755)
    return root, stubs, env


def check(root: Path, stubs: Path) -> subprocess.CompletedProcess:
    pid = next(p.name for p in (root / "usr/libexec").iterdir())
    return subprocess.run(
        ["bash", str(root / f"usr/libexec/{pid}/verify-sibling-branding")],
        env={
            **os.environ,
            "SIBLING_BRANDING_ROOT": str(root),
            "PATH": f"{stubs}:{os.environ['PATH']}",
        },
        check=False,
        capture_output=True,
        text=True,
    )


def test_the_runtime_check_passes_on_the_rendered_brand(tmp_path):
    sibling = BUILDSTREAM[0]["id"]
    root, stubs, _ = booted(tmp_path, sibling)
    result = check(root, stubs)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"TUNAOS_BRANDING_OK variant={sibling} " in result.stdout


@pytest.mark.parametrize(
    "damage, failed",
    [
        (
            lambda root: (root / "usr/lib/os-release").write_text(
                'NAME="GNOME OS"\nPRETTY_NAME="GNOME OS 50"\n'
            ),
            "os-release.config",
        ),
        (lambda root: (root / "proc/sys/kernel/hostname").write_text("org.gnome.os\n"), "hostname"),
        (lambda root: (root / "etc/issue").write_text("KDE Linux \\r (\\l)\n"), "issue"),
        (
            lambda root: (root / "usr/share/plymouth/plymouthd.defaults").write_text(
                "[Daemon]\nTheme=spinner\n"
            ),
            "plymouth",
        ),
        (
            lambda root: (
                (root / "boot/loader/entries").mkdir(parents=True)
                or (root / "boot/loader/entries/ostree-1.conf").write_text(
                    "title Aurora (ostree:0)\n"
                )
            ),
            "boot.bls",
        ),
    ],
)
def test_the_runtime_check_fails_on_an_upstream_brand(tmp_path, damage, failed):
    sibling = BUILDSTREAM[0]["id"]
    root, stubs, _ = booted(tmp_path, sibling)
    damage(root)
    result = check(root, stubs)
    assert result.returncode == 1
    verdict = next(l for l in result.stdout.splitlines() if l.startswith("TUNAOS_BRANDING_FAIL"))
    assert failed in verdict.split("failed=")[1].split(",")


@pytest.mark.parametrize(
    "module, key, value",
    [
        ("os", "format", "{pretty-name}"),
        ("os", "format", "{pretty-name}  ·  part of Elsewhere"),
        ("os", "format", "Elsewhere  ·  part of {project}"),
        ("custom", "format", ""),
        ("custom", "format", "Elsewhere"),
        ("custom", "format", "{base} Nightly"),
        ("custom", "key", "based on"),
    ],
)
def test_the_runtime_check_fails_on_a_wrong_fastfetch(tmp_path, module, key, value):
    sibling = BUILDSTREAM[0]["id"]
    root, stubs, env = booted(tmp_path, sibling)
    path = root / "etc/xdg/fastfetch/config.jsonc"
    text = path.read_text()
    fastfetch = json.loads(text[text.index("{") :])
    target = next(m for m in fastfetch["modules"] if isinstance(m, dict) and m["type"] == module)
    target[key] = value.replace("{project}", env["TUNAOS_PROJECT_NAME"]).replace(
        "{base}", env["SIBLING_BASE"]
    )
    path.write_text(json.dumps(fastfetch))
    result = check(root, stubs)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "failed=fastfetch" in result.stdout


def test_a_sibling_name_is_validated():
    config = config_lib.load(ROOT / "tunaos.toml")
    config["sibling_images"][0]["name"] = 'Bad"Name'
    with pytest.raises(config_lib.ConfigError, match="name"):
        config_lib.validate(config)


def test_a_flavor_may_name_itself_in_variant(tmp_path):
    """Ohio's NVIDIA build sets VARIANT="NVIDIA"; the brand keys still match."""
    sibling = BUILDSTREAM[0]["id"]
    root, stubs, _ = booted(tmp_path, sibling)
    osr = root / "usr/lib/os-release"
    osr.write_text(osr.read_text().replace('VARIANT="', 'VARIANT="NVIDIA ', 1))
    assert check(root, stubs).returncode == 0


def stub_bootc(stubs: Path, status: dict) -> None:
    script = stubs / "bootc"
    payload = json.dumps(status)
    script.write_text(f"#!/bin/sh\nprintf '%s\\n' {payload!r}\n")
    script.chmod(0o755)


def test_switched_machine_accepts_factory_issue_and_skips_rollback_bls(tmp_path):
    """A switched machine retains /usr/share/factory/etc/issue and an older rollback BLS entry."""
    root, stubs, env = booted(tmp_path, "ohio")
    booted_verity = "a" * 128
    rollback_verity = "b" * 128
    factory = root / "usr/share/factory/etc/issue"
    factory.parent.mkdir(parents=True, exist_ok=True)
    factory_text = "\\S\nKernel \\r on \\m (\\l)\n"
    factory.write_text(factory_text)
    (root / "etc/issue").write_text(factory_text)
    (root / "proc/cmdline").write_text(f"rw composefs.digest=v1-sha512-12:{booted_verity}\n")
    entries = root / "boot/efi/loader/entries"
    entries.mkdir(parents=True)
    (entries / "bootc_ohio-20261212-1.conf").write_text(
        f"title {env['SIBLING_NAME']}\n"
        f"linux /EFI/Linux/bootc_composefs-{booted_verity}/vmlinuz\n"
        f"options rw composefs.digest=v1-sha512-12:{booted_verity}\n"
    )
    rollback_entry = entries / "bootc_ohio-20261205-0.conf"
    rollback_text = (
        "title Bluefin\n"
        f"linux /EFI/Linux/bootc_composefs-{rollback_verity}/vmlinuz\n"
        f"options rw composefs.digest=v1-sha512-12:{rollback_verity}\n"
    )
    rollback_entry.write_text(rollback_text)
    stub_bootc(
        stubs,
        {
            "status": {
                "booted": {"composefs": {"verity": booted_verity}},
                "staged": None,
                "rollback": {"composefs": {"verity": rollback_verity}},
            }
        },
    )

    result = check(root, stubs)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "TUNAOS_BRANDING_OK variant=ohio " in result.stdout
    assert rollback_entry.read_text() == rollback_text
    assert (root / "etc/issue").read_text() == factory_text


@pytest.mark.parametrize(
    "setup_case",
    [
        "fresh_install",
        "live_dakota",
        "live_dracut",
    ],
)
def test_factory_issue_still_fails_on_fresh_install_and_live_media(tmp_path, setup_case):
    root, stubs, _ = booted(tmp_path, "ohio")
    booted_verity = "a" * 128
    factory = root / "usr/share/factory/etc/issue"
    factory.parent.mkdir(parents=True, exist_ok=True)
    factory_text = "\\S\nKernel \\r on \\m (\\l)\n"
    factory.write_text(factory_text)
    (root / "etc/issue").write_text(factory_text)

    if setup_case == "fresh_install":
        stub_bootc(
            stubs,
            {
                "status": {
                    "booted": {"composefs": {"verity": booted_verity}},
                    "staged": None,
                    "rollback": None,
                }
            },
        )
        (root / "proc/cmdline").write_text(f"rw composefs.digest=v1-sha512-12:{booted_verity}\n")
    elif setup_case == "live_dakota":
        (root / "proc/cmdline").write_text(
            f"ro dakota.live composefs.digest=?v1-sha512-12:{booted_verity}\n"
        )
    else:
        (root / "proc/cmdline").write_text("ro rd.live.image root=live:CDLABEL=OHIO\n")

    result = check(root, stubs)
    assert result.returncode == 1
    verdict = next(l for l in result.stdout.splitlines() if l.startswith("TUNAOS_BRANDING_FAIL"))
    assert "issue" in verdict.split("failed=")[1].split(",")


def test_custom_issue_banner_fails_and_stays_untouched_on_switched_machine(tmp_path):
    root, stubs, _ = booted(tmp_path, "ohio")
    factory = root / "usr/share/factory/etc/issue"
    factory.parent.mkdir(parents=True, exist_ok=True)
    factory.write_text("\\S\nKernel \\r on \\m (\\l)\n")
    custom = "Custom admin login banner\n"
    (root / "etc/issue").write_text(custom)
    stub_bootc(
        stubs,
        {
            "status": {
                "booted": {"composefs": {"verity": "a" * 128}},
                "staged": None,
                "rollback": {"composefs": {"verity": "b" * 128}},
            }
        },
    )

    result = check(root, stubs)
    assert result.returncode == 1
    verdict = next(l for l in result.stdout.splitlines() if l.startswith("TUNAOS_BRANDING_FAIL"))
    assert "issue" in verdict.split("failed=")[1].split(",")
    assert (root / "etc/issue").read_text() == custom


def test_staged_entry_with_wrong_title_fails_even_with_valid_booted_entry(tmp_path):
    root, stubs, env = booted(tmp_path, "ohio")
    booted_verity = "a" * 128
    staged_verity = "c" * 128
    rollback_verity = "b" * 128
    entries = root / "boot/efi/loader/entries"
    entries.mkdir(parents=True)
    (entries / "bootc_ohio-20261212-0.conf").write_text(
        f"title {env['SIBLING_NAME']}\noptions rw composefs.digest=v1-sha512-12:{booted_verity}\n"
    )
    (entries / "bootc_ohio-20261213-1.conf").write_text(
        f"title Bluefin\noptions rw composefs.digest=v1-sha512-12:{staged_verity}\n"
    )
    (entries / "bootc_ohio-20261205-0.conf").write_text(
        f"title Bluefin\noptions rw composefs.digest=v1-sha512-12:{rollback_verity}\n"
    )
    stub_bootc(
        stubs,
        {
            "status": {
                "booted": {"composefs": {"verity": booted_verity}},
                "staged": {"composefs": {"verity": staged_verity}},
                "rollback": {"composefs": {"verity": rollback_verity}},
            }
        },
    )

    result = check(root, stubs)
    assert result.returncode == 1
    verdict = next(l for l in result.stdout.splitlines() if l.startswith("TUNAOS_BRANDING_FAIL"))
    assert "boot.bls" in verdict.split("failed=")[1].split(",")
    assert "bootc_ohio-20261213-1.conf" in result.stderr
    assert "bootc_ohio-20261205-0.conf" not in result.stderr
