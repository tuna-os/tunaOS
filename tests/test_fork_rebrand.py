"""Fork test: a fork edits [project] and [defaults.branding], and nothing else.

The test copies tunaos.toml, changes the fork keys as text (the way a person
edits the file), and runs the real generators through scripts/config.py. Then
it runs the real build-time writers on a redirected root: 90-image-info.sh,
plymouth-set-theme.sh --print, gnome-set-branding.sh, the KDE About hook and
the OCI label step of reusable-build-image.yml. No stock project name, id or
URL may survive in what they write.

What the scan ignores, and why a fork keeps it:
- absolute paths (/usr/share/tunaos/..., /usr/libexec/tunaos-countme) and
  internal ids (org.tunaos.desktop, TUNAOS_* variables and serial markers):
  build plumbing that no user sees as the product name;
- comment lines and the name of the config file, tunaos.toml;
- TUNAOS_FLATPAK_REMOTE_URL: [flatpak_preinstall] remote_url is the remote
  that publishes the org.tunaos.* apps, a dependency that a fork may keep.
The test pins no sentence text: it reads values, not wording.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_anime_finalization import Image  # noqa: E402
from test_identity_publish_integration import run_identity_step  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

FORK_PROJECT = {
    "name": "Acme OS",
    "id": "acmeos",
    "cpe_vendor": "acme",
    "website": "https://acme.example",
    "docs_url": "https://acme.example/docs",
    # Validation refuses the stock usage-report service for another project.
    "countme_endpoint": "",
}
FORK_BRANDING = {
    "homepage": "https://code.acme.example/os",
    "documentation": "https://code.acme.example/os/docs",
    "support": "https://code.acme.example/os/support",
    "bug_report": "https://code.acme.example/os/issues",
    "plymouth": "acmeos",
}

# The stock identity in any spelling: TunaOS, tunaos, tuna-os, Tuna OS, and the
# stock CPE vendor.
STOCK = re.compile(r"tuna[\s_-]?os|jamesreilly", re.I)
IGNORED = (
    re.compile(r"(?:file://)?/(?:usr|etc|var|run)/[^\s\"',;)]*"),
    re.compile(r"\bTUNAOS_[A-Z0-9_]+"),
    re.compile(r"\borg\.tunaos\.[A-Za-z0-9_.-]+"),
    re.compile(r"\btunaos\.toml\b"),
)


def residue(text):
    """The stock identity left in text, after the parts a fork keeps on purpose."""
    found = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(("#", "//")) or stripped.startswith("TUNAOS_FLATPAK_REMOTE_URL="):
            continue
        for pattern in IGNORED:
            line = pattern.sub("", line)
        found += [line.strip()] if STOCK.search(line) else []
    return found


def set_table(source, table, values):
    """Replace or remove `key = ...` lines in one [table] of TOML text."""
    start = source.index(f"\n[{table}]\n") + len(table) + 4
    end = source.find("\n[", start)
    body = source[start:end]
    for key, value in values.items():
        line = re.compile(rf"^{key} = .*$", re.M)
        assert line.search(body), f"[{table}] has no {key}"
        body = line.sub(lambda _: f"{key} = {json.dumps(value)}", body)
    # A fork without an endpoint has no metrics page either.
    body = re.sub(r"^countme_metrics_url = .*\n", "", body, flags=re.M) if table == "project" else body
    return source[:start] + body + source[end:]


@pytest.fixture(scope="module")
def fork(tmp_path_factory):
    """A fork checkout: the stock tunaos.toml with only the fork keys changed."""
    root = tmp_path_factory.mktemp("fork")
    source = (ROOT / "tunaos.toml").read_text(encoding="utf-8")
    source = set_table(source, "project", FORK_PROJECT)
    source = set_table(source, "defaults.branding", FORK_BRANDING)
    (root / "tunaos.toml").write_text(source, encoding="utf-8")
    out = root / "out"
    out.mkdir()
    for command, name in (("generate-identity", "identity.env"),
                          ("generate-variant-identity", "variant-identity.tsv"),
                          ("generate-variant-aliases", "variant-aliases.tsv"),
                          ("generate-builder-config", "iso-builder.config.json")):
        result = subprocess.run([sys.executable, str(ROOT / "scripts/config.py"), command,
                                 "--root", str(root), "--output", str(out / name)],
                                cwd=ROOT, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
    return out


def test_the_fork_edit_changes_only_the_fork_keys(fork):
    stock = (ROOT / "tunaos.toml").read_text(encoding="utf-8").splitlines()
    forked = (fork.parent / "tunaos.toml").read_text(encoding="utf-8").splitlines()
    changed = {line.split(" = ")[0] for line in set(stock) ^ set(forked)}
    assert changed <= set(FORK_PROJECT) | set(FORK_BRANDING) | {"countme_metrics_url"}


def test_generated_identity_names_only_the_fork(fork):
    identity = (fork / "identity.env").read_text(encoding="utf-8")
    assert residue(identity) == []
    assert "TUNAOS_PROJECT_NAME='Acme OS'" in identity
    assert f"TUNAOS_PLYMOUTH_THEME={FORK_BRANDING['plymouth']}" in identity


def test_every_variant_without_its_own_splash_takes_the_fork_default(fork):
    """Plymouth selection: no variant may still select a stock-named theme."""
    context = fork / "plymouth-context"
    (context / "lib").mkdir(parents=True)
    shutil.copy2(ROOT / "build_scripts/plymouth-set-theme.sh", context)
    for name in ("identity.env", "variant-identity.tsv", "variant-aliases.tsv"):
        shutil.copy2(fork / name, context / "lib" / name)
    themes = {}
    for line in (fork / "variant-identity.tsv").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            variant = line.split("\t")[0]
            themes[variant] = subprocess.run(["bash", str(context / "plymouth-set-theme.sh"), "--print", variant],
                                             capture_output=True, text=True, check=True).stdout.strip()
    stock_named = {variant: theme for variant, theme in themes.items() if STOCK.search(theme)}
    assert stock_named == {}
    assert FORK_BRANDING["plymouth"] in themes.values()


def test_the_iso_builder_brand_follows_project(fork):
    document = json.loads((fork / "iso-builder.config.json").read_text(encoding="utf-8"))
    for section in ("brand", "presentation", "output"):
        assert residue(json.dumps(document[section], indent=1)) == [], section
    assert document["brand"]["name"] == FORK_PROJECT["name"]
    assert document["output"]["filename_prefix"] == FORK_PROJECT["id"]


def test_oci_labels_name_only_the_fork(fork, tmp_path):
    outputs, job = run_identity_step("reusable-build-image.yml", "manifest", tmp_path,
                                     (fork / "identity.env").read_text(encoding="utf-8"))
    assert residue("\n".join(outputs.values())) == []
    labels = next(step for step in job["steps"] if step.get("id") == "metadata")["with"]["labels"]
    assert residue(labels) == []


# Files that system_files ships with project identity, which 90-image-info.sh renders.
SHIPPED = (
    "etc/bootc-installer/recipe.json",
    "usr/share/bootc-installer/credits.json",
    "usr/share/plasma/look-and-feel/org.tunaos.desktop/metadata.json",
    "usr/share/plasma/look-and-feel/org.tunaos.light.desktop/metadata.json",
    "usr/share/wallpapers/TunaOS/metadata.json",
    "usr/lib/systemd/system/tunaos-live-ready.service",
    "etc/systemd/system/bootc-image-factory-build.service",
    "usr/share/pixmaps/tunaos.svg",
)


@pytest.fixture
def image(fork, tmp_path):
    """90-image-info.sh run for albacore:kde with the fork's generated adapters."""
    built = Image(tmp_path, "albacore", "kde")
    for name in ("identity.env", "variant-identity.tsv", "variant-aliases.tsv"):
        shutil.copyfile(fork / name, built.context / "build_scripts/lib" / name)
    built.env.update({f"IS_{base}": "false" for base in (
        "FEDORA", "HUMMINGBIRD", "ALMALINUXKITTEN", "CENTOS", "UBUNTU", "DEBIAN",
        "ARCH", "OPENSUSE", "GENTOO")}, IS_ALMALINUX="true", IMAGE_FLAVOR="kde",
        IMAGE_REGISTRY="quay.io", IMAGE_VENDOR="acme")
    shipped = list(SHIPPED) + [path.relative_to(ROOT / "system_files").as_posix()
                               for path in (ROOT / "system_files/usr/share/plymouth/themes").glob("*/*.plymouth")]
    for relative in shipped:
        target = built.root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "system_files" / relative, target)
    built.info()
    return built


def test_the_image_names_only_the_fork(image):
    written = [
        "usr/lib/os-release", "etc/os-release", "usr/share/ublue-os/image-info.json",
        "usr/share/tunaos/identity.env", "usr/share/tunaos/identity-config.env",
        "etc/issue", "etc/xdg/fastfetch/config.jsonc", "etc/bootc-installer/images.json",
    ] + [relative for relative in SHIPPED if not relative.endswith(".svg")]
    written += [path.relative_to(image.root).as_posix()
                for path in (image.root / "usr/share/plymouth/themes").glob("*/*.plymouth")]
    leftovers = {}
    for relative in written:
        path = image.root / relative
        assert path.is_file(), relative
        text = path.read_text(encoding="utf-8")
        assert "@TUNAOS_" not in text, relative
        if residue(text):
            leftovers[relative] = residue(text)
    assert leftovers == {}


def test_the_os_release_logo_is_the_fork_icon(image):
    release = (image.root / "usr/lib/os-release").read_text(encoding="utf-8")
    assert f'LOGO="{FORK_PROJECT["id"]}"' in release
    assert (image.root / f"usr/share/pixmaps/{FORK_PROJECT['id']}.svg").is_file()


def test_the_desktop_branding_overrides_name_only_the_fork(image, fork, tmp_path):
    """GNOME dconf defaults and the KDE About page, from the image's identity."""
    subprocess.run(["bash", str(ROOT / "build_scripts/desktop/gnome-set-branding.sh"), str(image.root)],
                   env=image.env, check=True, capture_output=True, text=True)
    about = tmp_path / "kcm-about-distrorc"
    kdeglobals = tmp_path / "kdeglobals"
    kdeglobals.write_text("[General]\n", encoding="utf-8")
    subprocess.run(["bash", str(ROOT / "build_scripts/desktop/kde-set-look-and-feel.sh"), str(kdeglobals)],
                   env={**os.environ, "TUNAOS_IDENTITY": str(image.root / "usr/share/tunaos/identity.env"),
                        "TUNAOS_IDENTITY_ENV": str(fork / "identity.env"), "TUNAOS_IDENTITY_TEST_OVERRIDE": "1",
                        "TUNAOS_KCM_ABOUT": str(about)},
                   check=True, capture_output=True, text=True)
    written = sorted((image.root / "etc/dconf").rglob("*")) + [about, kdeglobals]
    leftovers = {str(path): residue(path.read_text(encoding="utf-8")) for path in written if path.is_file()}
    assert {path: found for path, found in leftovers.items() if found} == {}
    assert f"Variant=part of {FORK_PROJECT['name']}" in about.read_text(encoding="utf-8")


def test_the_scan_finds_each_stock_spelling():
    """The guard itself: it must catch what it exists for, and skip what a fork keeps."""
    for text in ("NAME=TunaOS", "HOME_URL=https://github.com/tuna-os/x", "docs at tunaos.org",
                 "Tuna OS", "cpe:/o:jamesreilly:x"):
        assert residue(text), text
    for text in ("LOGO_PATH=/usr/share/pixmaps/tunaos.svg", "Id: org.tunaos.desktop",
                 "TUNAOS_PROJECT_NAME='Acme OS'", "# Generated from tunaos.toml",
                 "TUNAOS_FLATPAK_REMOTE_URL=https://tunaos.org/flatpak/tuna-os.flatpakrepo"):
        assert not residue(text), text
