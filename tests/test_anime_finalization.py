"""PR #3465: execute wallpaper writers in the Containerfiles' order.

Full 90-image-info.sh runs with only filesystem paths redirected and its unrelated
OS detection/countme boundary stubbed. This is source execution, not an OS build.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
WALLS = ROOT / "system_files/usr/share/backgrounds/tunaos"
IDS = [line.split("\t")[0] for line in
       (ROOT / "build_scripts/lib/variant-identity.tsv").read_text().splitlines()
       if line and not line.startswith("#")]


class Image:
    def __init__(self, tmp_path, variant="yellowfin", flavor="gnome", target=None):
        self.root = tmp_path / "root"
        self.context = tmp_path / "context"
        self.walls = self.root / "usr/share/backgrounds/tunaos"
        for directory in ("etc/xdg", "usr/lib", "usr/share/tunaos", "usr/share/backgrounds/tunaos"):
            (self.root / directory).mkdir(parents=True, exist_ok=True)
        for directory in ("build_scripts/lib", "build_scripts/desktop", "build_scripts/checks", "manifests"):
            (self.context / directory).mkdir(parents=True, exist_ok=True)
        for path in ("etc/os-release", "usr/lib/os-release"):
            (self.root / path).write_text('NAME="Fixture"\n')
        self.env = {**os.environ, "IMAGE_NAME": variant, "IMAGE_NAME_VARIANT": variant,
                    "IMAGE_VENDOR": "tuna-os", "BASE_IMAGE": "fixture", "MAJOR_VERSION_NUMBER": "1",
                    "DESKTOP_FLAVOR": target or flavor, "TUNAOS_IMAGE_FLAVOR": flavor,
                    "PKG_MGR": "dnf"}
        (self.context / "build_scripts/lib.sh").write_text("# OS detection boundary\n")
        countme = self.context / "build_scripts/install-countme.sh"
        countme.write_text("#!/bin/sh\nexit 0\n")
        countme.chmod(0o755)
        # The fastfetch check starts the host's shells; tests/bats/test_fastfetch_precedence.bats covers it.
        fetch_check = self.context / "build_scripts/checks/verify-fastfetch.sh"
        fetch_check.parent.mkdir(parents=True, exist_ok=True)
        fetch_check.write_text("#!/bin/sh\nexit 0\n")
        fetch_check.chmod(0o755)
        # 90-image-info.sh's last writer: the real installer, into the fixture.
        shutil.copy2(ROOT / "build_scripts/install-branding-contract.sh",
                        self.context / "build_scripts/install-branding-contract.sh")
        self.env.update(TUNAOS_BRANDING_DEST=str(self.root), TUNAOS_BUILD_CONTEXT=str(ROOT))
        shutil.copyfile(ROOT / "build_scripts/lib/variant-identity.tsv",
                        self.context / "build_scripts/lib/variant-identity.tsv")
        for adapter in ("identity.env", "variant-aliases.tsv"):
            shutil.copyfile(ROOT / "build_scripts/lib" / adapter, self.context / "build_scripts/lib" / adapter)
        for rel in ("tunaos.toml", "scripts/lib/tunaos_config.py", "scripts/lib/installer_medium.py",
                    "installer-medium/evidence/images.json"):
            dst = self.context / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, dst)
        shutil.copytree(ROOT / "scripts/lib/_vendor", self.context / "scripts/lib/_vendor")
        for path in ("build_scripts/90-image-info.sh", "build_scripts/desktop/select-wallpaper.sh",
                     "build_scripts/checks/verify-installer-catalog.sh",
                     "build_scripts/tunaos-login-banner.sh",
                     "build_scripts/efi-boot-label.sh", "build_scripts/checks/verify-efi-boot-label.sh"):
            source = (ROOT / path).read_text()
            # Keep the whole script and ordering; redirect literal filesystem roots.
            source = source.replace("/usr/", f"{self.root}/usr/").replace("/etc/", f"{self.root}/etc/")
            source = source.replace("/run/context", str(self.context))
            source = source.replace(f"#!{self.root}/usr/bin/env bash", "#!/usr/bin/env bash")
            target_path = self.context / path
            target_path.write_text(source)
            target_path.chmod(0o755)
        shutil.copytree(ROOT / "system_files/usr/share/tunaos/fastfetch", self.root / "usr/share/tunaos/fastfetch")
        shutil.copyfile(WALLS / f"{variant}.jpg", self.walls / f"{variant}.jpg")
        self.reset_copy()

    def reset_copy(self):
        shutil.copyfile(WALLS / "tunaos-default.jpg", self.walls / "tunaos-default.jpg")

    def run(self, path, *args):
        result = subprocess.run(["bash", str(self.context / path), *args],
                                env=self.env, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr

    def resolve_published_ref(self):
        env = {
            **self.env,
            "IMAGE_REGISTRY": self.env.get("IMAGE_REGISTRY", "ghcr.io"),
            "REPO_ORGANIZATION": self.env.get("IMAGE_VENDOR", "tuna-os"),
        }
        variant = self.env.get("IMAGE_NAME_VARIANT", self.env.get("IMAGE_NAME", "yellowfin"))
        flavor = self.env.get("TUNAOS_IMAGE_FLAVOR", self.env.get("DESKTOP_FLAVOR", "gnome"))
        res = subprocess.run(
            ["bash", str(ROOT / "scripts/published-image-ref.sh"), variant, flavor, "ghcr"],
            cwd=ROOT, env=env, text=True, capture_output=True, check=True
        )
        return res.stdout.strip()

    def info(self):
        if "TUNAOS_PUBLISHED_IMAGE_REF" not in self.env:
            self.env["TUNAOS_PUBLISHED_IMAGE_REF"] = self.resolve_published_ref()
        self.run("build_scripts/90-image-info.sh")

    def desktop(self):
        self.run("build_scripts/desktop/select-wallpaper.sh", self.env["TUNAOS_IMAGE_FLAVOR"])

    def output(self):
        return (self.walls / "tunaos-default.jpg").read_bytes()


@pytest.mark.parametrize("variant", IDS)
@pytest.mark.parametrize("flavor", ["gnome", "kde", "cosmic", "niri", "xfce", "pantheon"])
def test_real_art_survives_final_identity_writer(tmp_path, variant, flavor):
    image = Image(tmp_path, variant, flavor)
    image.info()
    image.desktop()
    image.info()
    assert image.output() == (WALLS / f"{variant}.jpg").read_bytes()
    assert (image.walls / f"{variant}.jpg").read_bytes() == (WALLS / f"{variant}.jpg").read_bytes()


@pytest.mark.parametrize("variant", IDS)
def test_fastfetch_shows_the_variants_own_art(tmp_path, variant):
    """The config is JSON after its comment line, and its logo is the committed one."""
    image = Image(tmp_path, variant)
    image.info()
    comment, body = (image.root / "etc/xdg/fastfetch/config.jsonc").read_text(encoding="utf-8").split("\n", 1)
    assert comment.startswith("//")
    written = json.loads(body)
    logos = ROOT / "system_files/usr/share/tunaos/fastfetch"
    assert written["logo"] == json.loads((logos / f"{variant}.logo.json").read_text(encoding="utf-8"))
    assert (logos / Path(written["logo"]["source"]).name).is_file()
    # A wrapped line runs through the art beside it.
    assert written["display"]["disableLinewrap"] is True


def test_identity_writer_fails_when_the_variant_has_no_wallpaper(tmp_path):
    image = Image(tmp_path, "marlin", "kde")
    (image.walls / "marlin.jpg").unlink()
    result = subprocess.run(["bash", str(image.context / "build_scripts/90-image-info.sh")],
                            env=image.env, capture_output=True, text=True)
    assert result.returncode != 0
    assert "variant marlin has no wallpaper" in result.stderr
    assert image.output() == (WALLS / "tunaos-default.jpg").read_bytes()


def test_containerfile_order_and_final_writer_contract():
    for name in ("el10", "gentoo"):
        source = (ROOT / f"Containerfile.{name}").read_text()
        assert source.rindex("90-image-info.sh") > source.index("/build_scripts/desktop/install-desktop.sh")
    for name in ("debian", "ubuntu"):
        source = (ROOT / f"Containerfile.{name}").read_text()
        assert source.index("/build_scripts/90-image-info.sh") < source.index("/build_scripts/desktop/install-desktop.sh")
    overlay = (ROOT / "Containerfile.overlay").read_text()
    assert overlay.index("/build_scripts/00-copy-files.sh") < overlay.index("/build_scripts/90-image-info.sh")
    source = (ROOT / "build_scripts/90-image-info.sh").read_text()
    assert 'VARIANT_WALLPAPER=' not in source


def test_a_forks_installer_and_plasma_names_follow_tunaos_toml(tmp_path):
    """The installer slides and Plasma names swap tunaos.toml's [project] name,
    not a literal "TunaOS", for the variant; image references stay put; the
    installer logo is the variant's own mark, which this build installs."""
    image = Image(tmp_path, "marlin", "kde")
    project = "Acme (OS) 2.0+"   # every regex special [project] name allows
    identity = image.context / "build_scripts/lib/identity.env"
    identity.write_text(identity.read_text().replace("TUNAOS_PROJECT_NAME=TunaOS", f"TUNAOS_PROJECT_NAME='{project}'"))
    image.env.update({f"IS_{base}": "false" for base in (
        "FEDORA", "HUMMINGBIRD", "ALMALINUX", "ALMALINUXKITTEN", "CENTOS", "UBUNTU",
        "DEBIAN", "OPENSUSE", "GENTOO")}, IS_ARCH="true", IMAGE_FLAVOR="kde")
    recipe = image.root / "etc/bootc-installer/recipe.json"
    recipe.parent.mkdir(parents=True)
    stock = (ROOT / "system_files/etc/bootc-installer/recipe.json").read_text()
    recipe.write_text(stock.replace("TunaOS", project))
    meta = image.root / "usr/share/wallpapers/TunaOS/metadata.json"
    meta.parent.mkdir(parents=True)
    meta.write_text(json.dumps({"KPlugin": {"Authors": [{"Name": f"{project} Contributors"}], "Name": project}},
                               indent=4))
    mark = image.root / "usr/share/tunaos/logos/marlin.svg"
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text("<svg><!-- the fork's marlin mark --></svg>\n")
    image.info()
    written = json.loads(recipe.read_text())
    assert written["tour"]["completed"]["description"] == \
        "Reboot your machine to enter your new Marlin workstation environment!"
    assert written["tour"]["distro"]["title"] == "Built on Arch Linux"
    assert written["imgref"] == image.env["TUNAOS_PUBLISHED_IMAGE_REF"]
    assert project not in json.dumps({k: v for k, v in written.items() if k not in ("imgref", "local_imgref")})
    plugin = json.loads(meta.read_text())["KPlugin"]
    assert plugin["Name"] == "Marlin" and plugin["Authors"][0]["Name"] == f"{project} Contributors"
    logo = Path(written["distro_logo"])
    assert logo == image.root / "usr/share/pixmaps/tunaos.svg"   # the harness re-roots /usr/
    assert logo.read_text() == mark.read_text()


@pytest.mark.parametrize("project", ["tunaos", "latest", "usr"])
def test_a_project_name_that_collides_with_recipe_data_only_renames_display_text(tmp_path, project):
    """A [project] name is replaced in slide text, never in paths, image
    references or step names. "tunaos" is inside local_imgref and log_file,
    "latest" is its tag and "usr" is in credits_data; the old recursive
    replace turned containers-storage:ghcr.io/tuna-os/tunaos:latest into
    containers-storage:ghcr.io/tuna-os/Marlin:latest."""
    image = Image(tmp_path, "marlin", "kde")
    identity = image.context / "build_scripts/lib/identity.env"
    identity.write_text(identity.read_text().replace("TUNAOS_PROJECT_NAME=TunaOS", f"TUNAOS_PROJECT_NAME='{project}'"))
    image.env.update({f"IS_{base}": "false" for base in (
        "FEDORA", "HUMMINGBIRD", "ALMALINUX", "ALMALINUXKITTEN", "CENTOS", "UBUNTU",
        "DEBIAN", "OPENSUSE", "GENTOO")}, IS_ARCH="true", IMAGE_FLAVOR="kde")
    recipe = image.root / "etc/bootc-installer/recipe.json"
    recipe.parent.mkdir(parents=True)
    stock = (ROOT / "system_files/etc/bootc-installer/recipe.json").read_text()
    recipe.write_text(stock.replace("TunaOS", project))
    image.info()
    written, original = json.loads(recipe.read_text()), json.loads(stock)
    # Display text follows the variant, including a project name inside a sentence.
    assert written["tour"]["completed"]["description"] == \
        "Reboot your machine to enter your new Marlin workstation environment!"
    assert written["tour"]["welcome"]["title"] == "Welcome to Marlin"
    # Data keeps its value: references, paths and step names.
    for key in ("log_file", "credits_data", "bootloader", "filesystem"):
        assert written[key] == original[key], key
    # A KDE image: the installer makes the account (tunaOS#6510).
    assert written["steps"] == {**original["steps"], "user": {"template": "user"}}
    assert written["imgref"] == image.env["TUNAOS_PUBLISHED_IMAGE_REF"]
    assert written["local_imgref"] == f"containers-storage:{image.env['TUNAOS_PUBLISHED_IMAGE_REF']}"
    # A URL in a slide is not the project name: the rendered home URL keeps "tunaos".
    home = next(line.split("=", 1)[1] for line in identity.read_text().splitlines()
                if line.startswith("TUNAOS_HOME_URL="))
    assert written["tour"]["community"]["description"] == \
        original["tour"]["community"]["description"].replace("@TUNAOS_HOME_URL@", home)
    assert written["tour"]["welcome"]["image"] == original["tour"]["welcome"]["image"]


@pytest.mark.parametrize('project', ['TunaOS', 'Acme (OS) 2.0+'])
def test_config_only_project_name_uses_unmodified_shipped_display_assets(tmp_path, project):
    """Only the authored TOML changes; metadata/recipe stay exactly as shipped.

    This closes the gap hidden by fixtures which pre-rebrand those inputs.
    Uses the real compiler and final writer, not an image/install qualification.
    """
    import sys

    image = Image(tmp_path, 'marlin', 'kde')
    config_root = tmp_path / 'config'
    config_root.mkdir()
    stock_config = (ROOT / 'tunaos.toml').read_text(encoding='utf-8')
    original = '[project]\nname = "TunaOS"'
    assert stock_config.count(original) == 1
    forked = stock_config.replace(original, f'[project]\nname = "{project}"')
    if project != 'TunaOS':
        # A renamed project cannot keep TunaOS's own usage-report endpoint.
        endpoint = 'countme_endpoint = "https://countme.tunaos.org/v1/report"'
        assert forked.count(endpoint) == 1
        forked = forked.replace(endpoint, 'countme_endpoint = ""')
        metrics = 'countme_metrics_url = "https://tunaos.org/metrics"'
        assert forked.count(metrics) == 1
        forked = forked.replace(metrics, 'countme_metrics_url = ""')
    (config_root / 'tunaos.toml').write_text(forked, encoding='utf-8')
    subprocess.run([sys.executable, str(ROOT / 'scripts/config.py'), 'generate-identity',
                    '--root', str(config_root), '--output',
                    str(image.context / 'build_scripts/lib/identity.env')], check=True)
    image.env.update({f'IS_{base}': 'false' for base in (
        'FEDORA', 'HUMMINGBIRD', 'ALMALINUX', 'ALMALINUXKITTEN', 'CENTOS', 'UBUNTU',
        'DEBIAN', 'OPENSUSE', 'GENTOO')}, IS_ARCH='true', IMAGE_FLAVOR='kde')
    recipe_path = 'etc/bootc-installer/recipe.json'
    metadata_paths = {
        'usr/share/wallpapers/TunaOS/metadata.json': 'Marlin',
        'usr/share/plasma/look-and-feel/org.tunaos.desktop/metadata.json': 'Marlin',
        'usr/share/plasma/look-and-feel/org.tunaos.light.desktop/metadata.json': 'Marlin Light',
    }
    for relative in (recipe_path, *metadata_paths):
        destination = image.root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / 'system_files' / relative, destination)
    image.info()
    recipe = json.loads((image.root / recipe_path).read_text(encoding='utf-8'))
    actual = {
        'completed': recipe['tour']['completed']['description'],
        **{path: json.loads((image.root / path).read_text(encoding='utf-8'))['KPlugin']['Name']
           for path in metadata_paths},
    }
    assert actual == {
        'completed': 'Reboot your machine to enter your new Marlin workstation environment!',
        **metadata_paths,
    }


@pytest.mark.parametrize('project', ['TunaOS', 'Acme (OS) 2.0+', 'tunaos', 'latest'])
def test_project_display_rewrite_preserves_custom_labels_and_data(tmp_path, project):
    image = Image(tmp_path, 'marlin', 'kde')
    identity = image.context / 'build_scripts/lib/identity.env'
    identity.write_text(identity.read_text().replace('TUNAOS_PROJECT_NAME=TunaOS',
                                                    f"TUNAOS_PROJECT_NAME='{project}'"))
    image.env.update({f'IS_{base}': 'false' for base in (
        'FEDORA', 'HUMMINGBIRD', 'ALMALINUX', 'ALMALINUXKITTEN', 'CENTOS', 'UBUNTU',
        'DEBIAN', 'OPENSUSE', 'GENTOO')}, IS_ARCH='true', IMAGE_FLAVOR='kde')
    recipe_path = image.root / 'etc/bootc-installer/recipe.json'
    recipe_path.parent.mkdir(parents=True)
    recipe = json.loads((ROOT / 'system_files/etc/bootc-installer/recipe.json').read_text())
    untouched = (f'https://example.test/{project}/TunaOS /TunaOS/foo TunaOS-extra preTunaOS repo.TunaOS.org '
                 'https://example.test/?brand=TunaOS https://example.test/#TunaOS '
                 'custom://host/?brand=TunaOS mailto:TunaOS@example.test')
    recipe['tour']['features'].update(title=f'{project} and TunaOS', description=untouched,
                                      image=f'/custom/{project}/TunaOS.svg', custom='TunaOS')
    recipe['tour']['community']['description'] = (
        f'TunaOS. ({project}) [TunaOS](https://example.test/?brand=TunaOS%20OS) '
        '<a href="https://example.test/#TunaOS">TunaOS</a> '
        '[TunaOS](/docs?brand=TunaOS) <a href="/docs#TunaOS">TunaOS</a>')
    recipe_path.write_text(json.dumps(recipe))
    meta_paths = [image.root / f'usr/share/plasma/look-and-feel/org.tunaos{suffix}.desktop/metadata.json'
                  for suffix in ('', '.light')]
    meta_paths.append(image.root / 'usr/share/wallpapers/TunaOS/metadata.json')
    metadata = []
    for path, name in zip(meta_paths, (project, project + ' Light', 'My Custom TunaOS Light Theme')):
        path.parent.mkdir(parents=True)
        data = {'Name': project, 'KPlugin': {'Name': name, 'Authors': [{'Name': project}],
                'Id': f'org.{project}', 'Website': f'https://example.test/{project}',
                'Description': 'TunaOS ' + project}}
        path.write_text(json.dumps(data, indent=4) + '\n')
        metadata.append(data)
    custom_bytes = meta_paths[2].read_bytes()
    image.info()
    result = json.loads(recipe_path.read_text())
    assert result['tour']['features']['title'] == 'Marlin and Marlin'
    assert result['tour']['features']['description'] == untouched
    assert result['tour']['community']['description'] == (
        'Marlin. (Marlin) [Marlin](https://example.test/?brand=TunaOS%20OS) '
        '<a href="https://example.test/#TunaOS">Marlin</a> '
        '[Marlin](/docs?brand=TunaOS) <a href="/docs#TunaOS">Marlin</a>')
    assert result['tour']['features']['image'] == recipe['tour']['features']['image']
    assert result['tour']['features']['custom'] == 'TunaOS'
    for key in ('log_file', 'credits_data', 'bootloader', 'filesystem'):
        assert result[key] == recipe[key]
    assert result['steps'] == {**recipe['steps'], 'user': {'template': 'user'}}
    assert result['imgref'] == image.env['TUNAOS_PUBLISHED_IMAGE_REF']
    assert result['local_imgref'] == f"containers-storage:{image.env['TUNAOS_PUBLISHED_IMAGE_REF']}"
    for path, original, expected in zip(meta_paths, metadata, ('Marlin', 'Marlin Light', 'My Custom TunaOS Light Theme')):
        actual = json.loads(path.read_text())
        assert actual['KPlugin']['Name'] == expected
        actual['KPlugin']['Name'] = original['KPlugin']['Name']
        assert actual == original
    assert meta_paths[2].read_bytes() == custom_bytes
