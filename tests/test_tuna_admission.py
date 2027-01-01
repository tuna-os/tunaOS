"""Tuna Desktop (formerly Roost) admission must preserve signed sourcing and an installed-session gate."""
import hashlib
import re
import subprocess
from pathlib import Path
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def rollout():
    return yaml.safe_load((ROOT / ".github/build-config.yml").read_text())


def test_every_variant_has_an_explicit_tuna_rollout_record():
    """ADR 0008: each variant ships a tuna flavor or is published as unsupported
    with a recorded reason. Neither may be a silent omission."""
    config = rollout()
    records = config["tuna_rollout"]
    assert set(records) == {v["id"] for v in config["variants"]}
    for variant in config["variants"]:
        record = records[variant["id"]]
        has_cell = any(f["id"] == "tuna" for f in variant["flavors"])
        assert record["package_target"]
        if record["status"] == "admitted":
            assert has_cell, f"{variant['id']} is admitted but has no tuna flavor"
        else:
            assert record["status"] == "unsupported"
            assert record["reason"].startswith(f"unsupported until package target {record['package_target']} ")
            assert not has_cell, f"{variant['id']} is unsupported but still builds a tuna flavor"


def test_tuna_cells_are_amd64_images_without_iso_expansion():
    config = rollout()
    admitted = [v for v in config["variants"] if config["tuna_rollout"][v["id"]]["status"] == "admitted"]
    assert {v["id"] for v in admitted} == {"marlin", "yellowfin", "albacore", "skipjack", "wahoo", "bonito", "bonito-rawhide", "hummingbird", "grouper", "stingray", "flounder", "flounder-sid", "sailfin", "guppy", "wolffish"}
    for variant in admitted:
        flavor = next(f for f in variant["flavors"] if f["id"] == "tuna")
        assert flavor["stage"] == 2
        # marlin's tuna flavor also declares arm64: the tuna-desktop package is
        # served for aarch64 by repo.tunaos.org/pacman/arch/aarch64.
        # sailfin:tuna is amd64-only: the aarch64 index lacks beta.3 (tunaOS#5813),
        # and so does rpm/el10/aarch64 for the EL10 cells (tunaOS#5973).
        expected = ["linux/amd64", "linux/arm64"] if variant["id"] == "marlin" else ["linux/amd64"]
        assert flavor["platforms"] == expected
        assert not flavor.get("promotion_hold", False)
        assert not flavor["build_iso"]
        assert not flavor["build_qcow2"]
        assert flavor["luks_e2e"] is False
    manifest = yaml.safe_load((ROOT / "manifests/desktops/tuna.yaml").read_text())
    assert "tunaos/tuna-desktop=1.0.0beta.4-1" in manifest["packages"]["pacman"]
    assert "orca" in manifest["packages"]["pacman"], "the Screen Reader key needs distribution Orca"
    assert manifest["display_manager"] == "gdm"
    assert "tuna-gdm-theme.sh" in manifest["post_install"]


def test_guppy_tuna_promotion_hold_reaches_reusable_workflow():
    matrix_workflow = (ROOT / ".github/workflows/build-variant.yml").read_text()
    reusable_workflow = (ROOT / ".github/workflows/reusable-build-image.yml").read_text()
    assert "promotion_hold: (.promotion_hold // false)" in matrix_workflow
    assert "promotion_hold: .promotion_hold" in matrix_workflow
    assert ("promote: ${{ !matrix.promotion_hold && "
            "github.event.repository.default_branch == github.ref_name }}"
            in matrix_workflow)
    assert "inputs.promote" in reusable_workflow


def test_all_tuna_bases_use_gdm_and_remove_greetd_components():
    arch = yaml.safe_load((ROOT / "manifests/desktops/tuna-arch.yaml").read_text())
    assert arch["display_manager"] == "gdm"
    assert "tuna-greeter.sh" in arch["post_install"]
    assert "gdm" in arch["packages"]["pacman"]
    # tuna-desktop's packaging/marlin/Containerfile admits the tuna-shell
    # GeoClue agent right after installing the package (v1.0.0-beta.3). Every
    # format pins beta.3 or later, so the Arch adapter and the shared profile both run it.
    assert arch["post_install"][0] == "tuna-geoclue-agent-policy.sh"
    assert "tunaos/tuna-desktop=1.0.0beta.4-1" in arch["packages"]["pacman"]
    hook = (ROOT / "build_scripts/desktop/tuna-geoclue-agent-policy.sh").read_text()
    assert "\nTUNA_IMAGE_BUILD=1 /usr/libexec/tuna-geoclue-agent-policy\n" in hook

    shared = yaml.safe_load((ROOT / "manifests/desktops/tuna.yaml").read_text())
    assert shared["display_manager"] == "gdm"
    assert "tuna-gdm-theme.sh" in shared["post_install"]
    assert shared["post_install"][0] == "tuna-geoclue-agent-policy.sh"
    # The helper reads the packaged geoclue.conf. Debian's GNOME packages do
    # not pull in the GeoClue service, so the apt section names it.
    assert "geoclue-2.0" in shared["packages"]["apt"]["packages"]
    removed = {"greetd", "greetd-gtkgreet", "gtkgreet", "cage"}
    assert removed.isdisjoint(arch["packages"]["pacman"])
    for target in ("el10", "fedora", "eln", "rawhide", "zypper"):
        section = shared["packages"][target]
        assert section["display_manager"] == "gdm", target
        assert "gdm" in section["packages"], target
        assert removed.isdisjoint(section["packages"]), target
    apt = shared["packages"]["apt"]
    assert apt["display_manager"] == "gdm"
    assert {"gdm3", "gjs"} <= set(apt["packages"])
    assert removed.isdisjoint(apt["packages"])
    assert not any("greetd" in script for script in shared["post_install"])


def test_pull_requests_select_admitted_tuna_images_in_ci():
    config = rollout()
    admitted = {
        variant["id"]
        for variant in config["variants"]
        if config["tuna_rollout"][variant["id"]]["status"] == "admitted"
    }
    workflow = yaml.safe_load((ROOT / ".github/workflows/tuna-pr-images.yml").read_text())
    event = workflow.get("on", workflow.get(True))
    # Pull requests and merge-queue-builds.yml (workflow_call). Neither
    # publishes, so the credential resolver stops at "none". The workflow-level path
    # filter only decides whether the run starts; the detector below stays the
    # authority on relevance. tests/test_pr_workflow_path_filters.py checks the
    # filter is a superset of the detector over every tracked file.
    assert set(event) == {"pull_request", "workflow_call"}
    assert "paths-ignore" not in event["pull_request"]
    filter_paths = event["pull_request"]["paths"]
    for path in ("build_scripts/**", "system_files_overrides/**", "tunaos.toml"):
        assert path in filter_paths
    assert workflow["permissions"]["contents"] == "read"
    detector = workflow["jobs"]["tuna_build_inputs"]
    # Queue entries; on a pull request only the base image branches, whose
    # auto-merge needs that run, a fork, and the full-matrix label.
    assert detector["if"] == (
        "github.event_name == 'merge_group' || (github.event_name == 'pull_request' "
        "&& !github.event.pull_request.draft "
        "&& (startsWith(github.head_ref, 'renovate/base-image-') "
        "|| startsWith(github.head_ref, 'automation/base-image-') "
        "|| github.event.pull_request.head.repo.full_name != github.repository "
        "|| contains(github.event.pull_request.labels.*.name, 'full-matrix')))"
    )
    assert detector["permissions"] == {"contents": "read", "pull-requests": "read"}
    assert detector["outputs"]["relevant"] == "${{ steps.filter.outputs.relevant }}"

    job = workflow["jobs"]["tuna_pr_images"]
    assert job["needs"] == "tuna_build_inputs"
    assert job["if"] == "needs.tuna_build_inputs.outputs.relevant == 'true'"
    # actions: write only satisfies GitHub's caller-covers-callee startup
    # check (reusable-build-image.yml's Live overlay job declares it). That
    # job never runs on pull_request (#4159), so PR code cannot use it.
    assert job["permissions"] == {
        "contents": "read",
        "packages": "write",
        "id-token": "write",
        "actions": "write",
    }
    assert "secrets" not in job
    assert job["uses"] == "$/.github/workflows/build-variant.yml"
    assert job["with"]["flavor"] == "tuna"
    assert job["with"]["variant"] == "${{ matrix.variant }}"
    assert job["strategy"]["matrix"]["variant"] == (
        "${{ fromJSON(needs.tuna_build_inputs.outputs.variants) }}"
    )
    # Shared inputs omit guppy; its recipe and the selector still select it.
    import json
    for path, expected in (
        ("build_scripts/lib.sh", admitted - {"guppy"}),
        ("Containerfile.gentoo", {"guppy"}),
        (".github/scripts/tuna-pr-build-inputs.sh", admitted),
    ):
        selected = subprocess.run(
            ["bash", str(ROOT / ".github/scripts/tuna-pr-build-inputs.sh"), "--variants"],
            input=path + "\n", text=True, capture_output=True, check=True,
        )
        all_variants = json.loads(selected.stdout)
        assert set(all_variants) == expected, path
        assert len(all_variants) == len(expected), path
    variant_workflow = yaml.safe_load((ROOT / ".github/workflows/build-variant.yml").read_text())
    build_base = variant_workflow["jobs"]["build_base"]["with"]
    assert build_base["publish"] == """${{ !contains(fromJSON('["pull_request","merge_group"]'), github.event_name) }}"""
    assert build_base["sbom"] == """${{ !contains(fromJSON('["pull_request","merge_group"]'), github.event_name) }}"""


def test_tuna_build_input_filter_catches_sources_and_ignores_docs():
    script = ROOT / ".github/scripts/tuna-pr-build-inputs.sh"

    def matches(path):
        result = subprocess.run(
            ["bash", str(script)],
            input=path + "\n",
            text=True,
            capture_output=True,
        )
        return result.returncode == 0

    for path in (
        "tunaos.toml",
        "build_scripts/desktop/tuna-gdm-theme.sh",
        ".github/scripts/tuna-pr-build-inputs.sh",
        "system_files_overrides/tuna/example.conf",
    ):
        assert matches(path), path
    assert not matches("docs/CI_SPEC.md")

def test_rpm_cells_install_the_pinned_beta_from_signed_factory_repositories():
    manifest = yaml.safe_load((ROOT / "manifests/desktops/tuna.yaml").read_text())
    for target, nevr in (("el10", "tuna-desktop-1.0.0~beta.3-1.el10"), ("fedora", "tuna-desktop-1.0.0~beta.3-1.fc44"), ("rawhide", "tuna-desktop-1.0.0~beta.3-1.fc46"), ("eln", "tuna-desktop-1.0.0~beta.3-1.eln159")):
        section = manifest["packages"][target]
        assert section["display_manager"] == "gdm"
        assert nevr in section["packages"]
        for package in ("gdm", "xdg-desktop-portal-gnome", "xdg-desktop-portal-gtk"):
            assert package in section["packages"], (target, package)
        # ELN publishes no gnome-keyring; oo7 is its Secret Service (tunaOS#3810).
        secret_service = ("oo7-daemon", "pam_oo7") if target == "eln" else ("gnome-keyring",)
        for package in secret_service:
            assert package in section["packages"], (target, package)
        assert {"greetd", "greetd-gtkgreet", "gtkgreet", "cage"}.isdisjoint(section["packages"]), target
        # tuned-ppd, as each base's GNOME flavor ships, conflicts with
        # power-profiles-daemon (the yellowfin/skipjack package-set dry-run).
        assert "power-profiles-daemon" not in section["packages"], target
        # beta.1 imports the session environment with
        # dbus-update-activation-environment (tuna-os/tuna-desktop#691).
        assert "dbus-tools" in section["packages"], target
        for repo in section["repos"]:
            assert repo["baseurl"].startswith("https://repo.tunaos.org/")
            assert not repo.get("unsigned"), "factory packages must keep gpgcheck"
            # Behind the distro repositories: the factory tiers only fill gaps.
            assert repo["priority"] > 99
    assert "tuned-ppd" in manifest["packages"]["fedora"]["packages"]
    assert "tuned-ppd" in manifest["packages"]["rawhide"]["packages"]
    assert "tuned-ppd" in manifest["packages"]["eln"]["packages"]
    installer = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
    assert '_TD_OS="rawhide"' in installer, "a Rawhide base must read the rawhide section"
    base_packages = (ROOT / "build_scripts/10-base-packages.sh").read_text()
    el10_base = base_packages.split("\nelse\n", 1)[1]
    assert "\t\ttuned-ppd \\\n" in el10_base, "the EL10 base must keep supplying tuned-ppd"
    # The ELN repository supplies Tuna Desktop; the login manager comes from ELN.
    assert manifest["packages"]["eln"]["repos"] == [{"name": "tunaos-eln", "baseurl": "https://repo.tunaos.org/rpm/eln/x86_64/", "priority": 100}]
    containerfile = (ROOT / "Containerfile.el10").read_text()
    context = containerfile.split("FROM scratch as context\n", 1)[1].split("FROM ", 1)[0]
    assert "COPY experiences/tuna /experiences/tuna" in context
    stage = containerfile.split("FROM base-no-de AS tuna\n", 1)[1]
    assert "install-desktop.sh tuna" in stage


def test_hummingbird_cell_installs_the_build_chain_beta_beside_utah_packages():
    """Hummingbird ships no desktop upstream. tuna-desktop comes from the
    signed build-chain index; the GNOME session pieces, TuneD and TuneD's
    rpm-ostree come from the digest-pinned utah-packages repository, as for
    hummingbird:gnome (tunaOS#3200)."""
    manifest = yaml.safe_load((ROOT / "manifests/desktops/tuna.yaml").read_text())
    section = manifest["packages"]["hummingbird"]
    assert section["display_manager"] == "gdm"
    assert "tuna-desktop-1.0.0~beta.3-1.bfin1" in section["packages"]
    for package in ("gdm", "gnome-keyring", "xdg-desktop-portal-gnome", "xdg-desktop-portal-gtk",
                    "dbus-tools", "tuned-ppd"):
        assert package in section["packages"], package
    assert "power-profiles-daemon" not in section["packages"]
    assert {"greetd", "greetd-gtkgreet", "gtkgreet", "cage"}.isdisjoint(section["packages"])
    assert section["repos"] == [
        {"name": "tunaos-hummingbird", "baseurl": "https://repo.tunaos.org/hummingbird/20251124-$basearch/", "priority": 5},
        {"name": "utah-packages", "baseurl": "file:///run/utah-packages", "priority": 4, "unsigned": True},
    ]
    containerfile = (ROOT / "Containerfile.el10").read_text()
    stages = containerfile.split("\nFROM ")
    tuna = next(s for s in stages if s.startswith("base-no-de AS tuna\n"))
    hummingbird = next(s for s in stages if s.startswith("base-no-de AS tuna-hummingbird\n"))
    assert "target=/run/utah-packages" in hummingbird and "install-desktop.sh tuna" in hummingbird
    assert "from=utah-packages" not in tuna, "the other tuna builds must not pull utah-packages"
    build = (ROOT / "scripts/build-image-inner.sh").read_text()
    assert '--target="${BUILD_TARGET}"' in build
    routing = build[build.index('BUILD_TARGET="${DESKTOP_FLAVOR}"'):]
    routing = routing[:routing.index("\nfi\n") + 4]
    for variant, target in (("hummingbird", "tuna-hummingbird"), ("bonito", "tuna")):
        chosen = subprocess.run(["bash", "-c", routing + 'printf %s "$BUILD_TARGET"'],
                                env={"VARIANT": variant, "DESKTOP_FLAVOR": "tuna", "PATH": "/usr/bin:/bin"},
                                capture_output=True, text=True, check=True).stdout
        assert chosen == target, (variant, chosen)
    installer = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
    assert '"${IS_HUMMINGBIRD:-false}" == "true" && "${_TD_DESKTOP}" != "tuna"' in installer, \
        "Tuna on Hummingbird must take the strict dnf transaction, not --skip-unavailable"


def test_apt_cells_install_the_pinned_beta_from_the_signed_tideforge_index_for_their_base():
    manifest = yaml.safe_load((ROOT / "manifests/desktops/tuna.yaml").read_text())
    section = manifest["packages"]["apt"]
    assert section["display_manager"] == "gdm"
    assert "tuna-desktop=1.0.0~beta.3-1" in section["packages"]
    for package in ("gdm3", "gjs", "xdg-desktop-portal-gnome", "xdg-desktop-portal-gtk", "gnome-keyring", "orca", "power-profiles-daemon"):
        assert package in section["packages"], package
    assert {"greetd", "greetd-gtkgreet", "gtkgreet", "cage"}.isdisjoint(section["packages"])
    repos = {repo["condition"]: repo for repo in section["repos"]}
    assert set(repos) == {"ubuntu", "ubuntu-rolling", "debian-sid", "debian-trixie"}
    # trixie's tuna-desktop carries a private gtk4-layer-shell; Debian's 1.0
    # library must not be installed beside it.
    assert not any(p.startswith("libgtk4-layer-shell") for p in section["packages"])
    for index in ("ubuntu", "ubuntu-rolling", "debian-sid", "debian-trixie"):
        repo = repos[index]
        assert repo["uri"] == f"https://repo.tunaos.org/tideforge/{index}/"
        # signed-by: apt refuses the index unless the keyring signs it.
        assert repo["keyring_url"] == f"https://repo.tunaos.org/tideforge/{index}/tideforge.gpg"
    installer = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
    assert "deb [signed-by=${_TD_AR_KEYRING_PATH}]" in installer
    assert "ubuntu-rolling) [[" in installer
    assert "debian-sid) [[" in installer
    assert "debian-trixie) [[" in installer

    for name in ("Containerfile.ubuntu", "Containerfile.debian"):
        containerfile = (ROOT / name).read_text()
        context = containerfile.split("FROM scratch AS context\n", 1)[1].split("FROM ", 1)[0]
        assert "COPY experiences/tuna /experiences/tuna" in context, name
        stage = containerfile.split("FROM base-no-de AS tuna\n", 1)[1]
        assert "install-desktop.sh tuna" in stage, name


def test_a_noble_base_installs_beta3_from_the_noble_index_without_ptyxis():
    """Noble (24.04) has its own apt section, as Rawhide has its own fedora
    one: its archive lacks ptyxis, and its Tideforge index is its own. gurnard,
    the noble variant, retired on 2026-12-04 (tunaOS#4731); the section stays
    for its frozen tags' rebuild path and any later noble base."""
    manifest = yaml.safe_load((ROOT / "manifests/desktops/tuna.yaml").read_text())
    noble, apt = manifest["packages"]["noble"], manifest["packages"]["apt"]
    assert noble["display_manager"] == "gdm"
    assert "tuna-desktop=1.0.0~beta.3-1" in noble["packages"]
    assert "ptyxis" not in noble["packages"] and "gnome-terminal" in noble["packages"]
    # Everything else is the shared apt list: only the pin and the terminal differ.
    assert {p for p in noble["packages"] if not p.startswith("tuna-desktop=")} - {"gnome-terminal"} == \
        {p for p in apt["packages"] if not p.startswith("tuna-desktop=")} - {"ptyxis"}
    # The factory's libgtk4-layer-shell0 arrives as tuna-desktop's dependency.
    assert not any(p.startswith("libgtk4-layer-shell") for p in noble["packages"])
    assert noble["repos"] == [{
        "name": "tideforge",
        "uri": "https://repo.tunaos.org/tideforge/ubuntu-noble/",
        "suite": "./",
        "keyring_url": "https://repo.tunaos.org/tideforge/ubuntu-noble/tideforge.gpg",
        "condition": "ubuntu-noble",
    }]
    import importlib.util
    spec = importlib.util.spec_from_file_location("tunaos_packages", ROOT / "scripts/lib/tunaos_packages.py")
    packages = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(packages)
    import tomllib
    document = tomllib.loads((ROOT / "tunaos.toml").read_text())
    policy = {key: document[key] for key in ("package_groups", "desktops")}
    assert packages.resolve(policy, "tuna", manager="apt", os_id="ubuntu", noble=True)["family"] == "noble"
    assert packages.resolve(policy, "tuna", manager="apt", os_id="ubuntu")["family"] == "apt"
    # A profile without a noble section keeps the shared apt list on noble.
    assert packages.resolve(policy, "gnome", manager="apt", os_id="ubuntu", noble=True)["family"] == "apt"


def test_each_apt_base_selects_exactly_its_own_tideforge_index_and_section():
    """Every repository is named `tideforge`, so a base matching two
    conditions would have its first source replaced by the second. A noble base
    (`ubuntu:noble`) takes ubuntu-noble and stingray (`ubuntu:rolling`) takes
    ubuntu-rolling; neither ever takes resolute's index."""
    installer = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
    noble = installer.split("\t_td_base_is_noble() {\n", 1)[1].split("\n\t}\n", 1)[0]
    matcher = installer.split("\t_td_apt_condition_matches() {\n", 1)[1].split("\n\t}\n", 1)[0]
    script = ("_td_base_is_noble() {\n" + noble + "\n}\n_td_apt_condition_matches() {\n" + matcher + "\n}\n"
              'for c in ubuntu ubuntu-rolling ubuntu-noble debian-sid debian-trixie; do '
              'if _td_apt_condition_matches "$c"; then echo "$c"; fi; done; '
              'if _td_base_is_noble; then echo section=noble; else echo section=apt; fi')
    bases = {
        "grouper": ("true", "false", "docker.io/library/ubuntu:resolute@sha256:" + "0" * 64, ["ubuntu", "section=apt"]),
        "stingray": ("true", "false", "docker.io/library/ubuntu:rolling@sha256:" + "0" * 64, ["ubuntu-rolling", "section=apt"]),
        "ubuntu-noble": ("true", "false", "docker.io/library/ubuntu:noble@sha256:" + "0" * 64, ["ubuntu-noble", "section=noble"]),
        "flounder": ("false", "true", "docker.io/library/debian:trixie@sha256:" + "0" * 64, ["debian-trixie", "section=apt"]),
        "flounder-sid": ("false", "true", "docker.io/library/debian:sid@sha256:" + "0" * 64, ["debian-sid", "section=apt"]),
    }
    for variant, (is_ubuntu, is_debian, base, expected) in bases.items():
        matched = subprocess.run(
            ["bash", "-c", script],
            env={"IS_UBUNTU": is_ubuntu, "IS_DEBIAN": is_debian, "BASE_IMAGE": base, "PATH": "/usr/bin:/bin"},
            capture_output=True, text=True, check=True,
        ).stdout.split()
        assert matched == expected, variant
    assert '.packages.${_TD_APT}.packages // [] | .[]' in installer


def test_zypper_cell_installs_the_pinned_beta_from_the_signed_factory_index():
    manifest = yaml.safe_load((ROOT / "manifests/desktops/tuna.yaml").read_text())
    section = manifest["packages"]["zypper"]
    assert section["display_manager"] == "gdm"
    assert "tuna-desktop-1.0.0~beta.3-1" in section["packages"]
    # dbus-update-activation-environment (tuna-os/tuna-desktop#691) and
    # Tumbleweed's emoji font name.
    for package in ("dbus-1-tools", "google-noto-coloremoji-fonts", "gdm", "xdg-desktop-portal-gnome", "xdg-desktop-portal-gtk", "gnome-keyring", "orca", "power-profiles-daemon"):
        assert package in section["packages"], package
    assert {"greetd", "greetd-gtkgreet", "gtkgreet", "cage"}.isdisjoint(section["packages"])
    (repo,) = section["repos"]
    assert repo["baseurl"] == "https://repo.tunaos.org/rpm/opensuse-tumbleweed/$basearch/"
    # No priority: Tumbleweed's newer GDM must win over the factory's.
    assert "priority" not in repo
    installer = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
    assert ".packages.zypper.repos[$i].baseurl" in installer
    assert 'echo "pkg_gpgcheck=1"' in installer
    containerfile = (ROOT / "Containerfile.opensuse").read_text()
    context = containerfile.split("FROM scratch AS context\n", 1)[1].split("FROM ", 1)[0]
    assert "COPY experiences/tuna /experiences/tuna" in context
    assert "\nFROM desktop AS tuna\n" in containerfile


def test_gentoo_cell_installs_the_pinned_signed_native_package_and_session_dependencies():
    manifest = yaml.safe_load((ROOT / "manifests/desktops/tuna.yaml").read_text())
    section = manifest["packages"]["emerge"]
    assert section["display_manager"] == "gdm"
    assert "=gui-wm/tuna-desktop-1.0.0_beta3::tunaos" in section["packages"]
    for package in (
        "gnome-base/gdm",
        "x11-base/xwayland",
        "app-i18n/ibus",
        "app-accessibility/orca",
        "gnome-base/gnome-shell",
        "gnome-base/gnome-settings-daemon",
        "gnome-base/gnome-control-center",
        "gnome-base/gnome-keyring",
        "gnome-extra/evolution-data-server",
        "sys-apps/xdg-desktop-portal-gnome",
        "sys-apps/xdg-desktop-portal-gtk",
        "media-video/pipewire",
        "media-video/wireplumber",
        "sys-power/power-profiles-daemon",
    ):
        assert package in section["packages"], package
    assert "source_repositories" not in section
    assert section["binrepos"] == [{
        "name": "tunaos",
        "priority": 10,
        "sync_uri": "https://repo.tunaos.org/gentoo/binpkgs/amd64",
        "verify_signature": True,
        "key": "experiences/tuna/tideforge-public.gpg",
        "fingerprint": "4E5CC9F8B3B521793D95266E629BE6EA45188366",
    }]
    assert "emerge_accept_keywords" not in manifest

    installer = (ROOT / "build_scripts/desktop/install-desktop.sh").read_text()
    for trust_step in (
        "getuto",
        "--quick-lsign-key",
        "--check-trustdb",
        'FEATURES="binpkg-request-signature"',
        "verify-signature = true",
    ):
        assert trust_step in installer
    assert ".packages.emerge.packages[]" in installer

    containerfile = (ROOT / "Containerfile.gentoo").read_text()
    context = containerfile.split("FROM scratch AS context\n", 1)[1].split("FROM ", 1)[0]
    assert "COPY experiences /experiences" in context
    assert "\nFROM desktop AS tuna\n" in containerfile


def test_gentoo_remote_desktop_enables_freerdp_server_before_desktop_emerge():
    # gnome-remote-desktop[rdp] needs freerdp[server]; without the flag the
    # respect-use=y desktop emerge cannot resolve (run 43631984997).
    manifest = yaml.safe_load((ROOT / "manifests/desktops/tuna.yaml").read_text())
    assert "net-misc/gnome-remote-desktop" in manifest["packages"]["emerge"]["packages"]
    containerfile = (ROOT / "Containerfile.gentoo").read_text()
    pins = containerfile.index("/etc/portage/package.use/tunaos-desktops")
    assert "\\nnet-misc/freerdp server\\n" in containerfile[containerfile.rindex("printf '", 0, pins):pins]
    assert pins < containerfile.index("/run/context/build_scripts/desktop/install-desktop.sh ${DESKTOP_FLAVOR}")


def test_gentoo_orca_enables_brltty_python_before_dependency_resolution():
    containerfile = (ROOT / "Containerfile.gentoo").read_text()
    use_flag = 'echo "app-accessibility/brltty python" >> /etc/portage/package.use/brltty'
    assert use_flag in containerfile
    assert containerfile.index(use_flag) < containerfile.index(
        "RUN emerge --verbose --deep --newuse @world"
    )


def test_gentoo_tuna_configures_wlroots_and_user_audio_services(tmp_path):
    import subprocess

    manifest = yaml.safe_load((ROOT / "manifests/desktops/tuna.yaml").read_text())
    assert "gentoo-pipewire-user-services.sh" in manifest["post_install"]
    containerfile = (ROOT / "Containerfile.gentoo").read_text()
    wlroots = 'echo "gui-libs/wlroots x11-backend" >> /etc/portage/package.use/wlroots'
    assert wlroots in containerfile
    assert containerfile.index(wlroots) < containerfile.index(
        "RUN emerge --verbose --deep --newuse @world"
    )

    record = tmp_path / "systemctl-args"
    systemctl = tmp_path / "systemctl"
    systemctl.write_text(
        "#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$TUNAOS_SYSTEMCTL_ARGS\"\n"
    )
    systemctl.chmod(0o755)
    env = {
        "PKG_MGR": "emerge",
        "PATH": f"{tmp_path}:/usr/bin:/bin",
        "TUNAOS_SYSTEMCTL_ARGS": str(record),
    }
    result = subprocess.run(
        ["bash", str(ROOT / "build_scripts/desktop/gentoo-pipewire-user-services.sh")],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert record.read_text().splitlines() == [
        "--global",
        "enable",
        "pipewire.socket",
        "pipewire-pulse.socket",
        "wireplumber.service",
    ]

    record.unlink()
    env["PKG_MGR"] = "dnf"
    result = subprocess.run(
        ["bash", str(ROOT / "build_scripts/desktop/gentoo-pipewire-user-services.sh")],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert not record.exists()

    # Hummingbird (dnf) ships the units disabled by its `disable *` user preset.
    env["IS_HUMMINGBIRD"] = "true"
    result = subprocess.run(
        ["bash", str(ROOT / "build_scripts/desktop/gentoo-pipewire-user-services.sh")],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert record.read_text().splitlines() == [
        "--global",
        "enable",
        "pipewire.socket",
        "pipewire-pulse.socket",
        "wireplumber.service",
    ]

    result = subprocess.run(
        ["/bin/bash", str(ROOT / "build_scripts/desktop/gentoo-pipewire-user-services.sh")],
        env={"PKG_MGR": "emerge", "PATH": str(tmp_path / "missing")},
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "requires systemctl" in result.stderr

def test_tuna_package_signatures_cannot_be_silently_disabled():
    key = (ROOT / "experiences/tuna/tideforge-public.gpg").read_bytes()
    assert hashlib.sha256(key).hexdigest() == "4de5dfede473d4d56d79719a23e7b0925336719adfc142ea638735118039a82e"
    containerfile = (ROOT / "Containerfile.arch").read_text()
    context = containerfile.split("FROM scratch AS context\n", 1)[1].split("FROM ", 1)[0]
    assert "COPY experiences /experiences" in context, "public key is missing from the mounted build context"
    stage = containerfile.split("FROM base-no-de AS tuna\n", 1)[1].split("FROM ", 1)[0]
    repo = (ROOT / "build_scripts/desktop/arch-tunaos-repo.sh").read_text()
    assert "arch-tunaos-repo.sh add" in stage
    assert "SigLevel = Required DatabaseOptional" in repo
    assert "pacman-key --lsign-key 4E5CC9F8B3B521793D95266E629BE6EA45188366" in repo
    assert "install-desktop.sh tuna" in stage
    assert "RUN bootc container lint" in stage


def test_gdm_migration_removes_tuna_specific_greetd_assets():
    assert not (ROOT / "experiences/tuna/files/etc/greetd/environments").exists()
    assert not (ROOT / "experiences/tuna/files/usr/bin/Tuna").exists()


def test_installed_portal_contract_rejects_missing_or_ambiguous_consent_routing(tmp_path):
    import subprocess

    script = (ROOT / "build_scripts/checks/verify-desktop-experience.sh").read_text()
    function = script.split("require_portal_preference() {", 1)[1].split("\nrequire_unit()", 1)[0]
    command = "require_portal_preference() {" + function + "\nrequire_portal_preference \"$1\" org.freedesktop.impl.portal.Access gtk"
    shipped = (ROOT / "experiences/tuna/files/usr/share/xdg-desktop-portal/tuna-portals.conf").read_text()
    for content, accepted in (
        (shipped, True),
        (shipped.replace("org.freedesktop.impl.portal.Access=gtk;\n", ""), False),
        (shipped.replace("Access=gtk;", "Access=gnome;"), False),
        (shipped.replace("Access=gtk;", "Access=gtk;gnome;"), False),
        (shipped + "org.freedesktop.impl.portal.Access=gnome;\n", False),
        (shipped.replace("[preferred]", "[unrelated]"), False),
    ):
        config = tmp_path / "tuna-portals.conf"
        config.write_text(content)
        result = subprocess.run(["bash", "-c", command, "portal-contract", str(config)], capture_output=True)
        assert (result.returncode == 0) is accepted, result.stderr.decode()


def test_dpkg_installed_names_keep_held_packages_and_drop_removed_ones(tmp_path):
    import subprocess

    script = (ROOT / "build_scripts/checks/verify-desktop-experience.sh").read_text()
    function = script.split("tuna_installed_package_names() {", 1)[1].split("\ntuna_installed_file_owner()", 1)[0]
    fake = tmp_path / "dpkg-query"
    fake.write_text(
        "#!/bin/sh\n"
        "printf 'ii  tuna-desktop\\nhi  power-profiles-daemon\\nrc  roost\\nun  absent\\n'\n"
    )
    fake.chmod(0o755)
    command = "tuna_installed_package_names() {" + function + "\ntuna_installed_package_names dpkg"
    result = subprocess.run(
        ["bash", "-c", command], capture_output=True, text=True,
        env={"PATH": f"{tmp_path}:/usr/bin:/bin"},
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["tuna-desktop", "power-profiles-daemon"]


def test_portage_backend_requires_an_installed_database_entry(tmp_path):
    import subprocess

    script = (ROOT / "build_scripts/checks/verify-desktop-experience.sh").read_text()
    function = script.split("tuna_package_backend() {", 1)[1].split(
        "\ntuna_installed_package_names()", 1
    )[0]
    database = tmp_path / "var/db/pkg"
    database.mkdir(parents=True)
    command = "tuna_package_backend() {" + function + "\ntuna_package_backend"
    env = {
        "PATH": str(tmp_path / "no-tools"),
        "TUNAOS_PORTAGE_DB": str(database),
    }

    empty = subprocess.run(
        ["/bin/bash", "-c", command], capture_output=True, text=True, env=env
    )
    assert empty.returncode != 0

    package = database / "gui-wm/tuna-desktop-1"
    package.mkdir(parents=True)
    (package / "PF").write_text("tuna-desktop-1\n")
    populated = subprocess.run(
        ["/bin/bash", "-c", command], capture_output=True, text=True, env=env
    )
    assert populated.returncode == 0, populated.stderr
    assert populated.stdout.strip() == "portage"

def test_portage_package_names_and_file_owners_use_the_installed_database(tmp_path):
    import subprocess

    script = (ROOT / "build_scripts/checks/verify-desktop-experience.sh").read_text()
    names = script.split("tuna_installed_package_names() {", 1)[1].split("\ntuna_installed_file_owner()", 1)[0]
    owners = script.split("tuna_installed_file_owner() {", 1)[1].split("\n# How many requirements", 1)[0]
    database = tmp_path / "var/db/pkg"
    tuna = database / "gui-wm/tuna-desktop-1.0.0_beta1-r1"
    power = database / "sys-power/power-profiles-daemon-0.30.0"
    tuna.mkdir(parents=True)
    power.mkdir(parents=True)
    (tuna / "PF").write_text("tuna-desktop-1.0.0_beta1-r1\n")
    (power / "PF").write_text("power-profiles-daemon-0.30.0\n")
    (tuna / "CONTENTS").write_text(
        "obj /usr/bin/tuna-session deadbeef 1\n"
        "obj /usr/bin/not-the-session deadbeef 1\n"
    )
    (power / "CONTENTS").write_text("obj /usr/bin/powerprofilesctl deadbeef 1\n")
    command = (
        "tuna_installed_package_names() {" + names
        + "\ntuna_installed_file_owner() {" + owners
        + "\ntuna_installed_package_names portage\n"
        + "tuna_installed_file_owner portage /usr/bin/tuna-session"
    )
    result = subprocess.run(
        ["bash", "-c", command], capture_output=True, text=True,
        env={
            "PATH": "/usr/bin:/bin",
            "TUNAOS_PORTAGE_DB": str(database),
        },
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == [
        "tuna-desktop",
        "power-profiles-daemon",
        "tuna-desktop",
    ]

def test_portage_file_owner_prefers_the_native_index(tmp_path):
    import subprocess

    script = (ROOT / "build_scripts/checks/verify-desktop-experience.sh").read_text()
    owners = script.split("tuna_installed_file_owner() {", 1)[1].split(
        "\n# How many requirements", 1
    )[0]
    portageq = tmp_path / "portageq"
    portageq.write_text(
        "#!/bin/sh\n"
        "[ \"$1\" = owners ] && [ \"$2\" = / ] && "
        "[ \"$3\" = /usr/bin/tuna-session ]\n"
        "printf '%s\\n' gui-wm/tuna-desktop-1.0.0_beta1-r1\n"
    )
    portageq.chmod(0o755)
    command = (
        "tuna_installed_file_owner() {" + owners
        + "\ntuna_installed_file_owner portage /usr/bin/tuna-session"
    )

    result = subprocess.run(
        ["/bin/bash", "-c", command],
        capture_output=True,
        text=True,
        env={"PATH": f"{tmp_path}:/usr/bin:/bin"},
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "tuna-desktop"



def test_nothing_in_the_image_still_requires_the_roost_package():
    """tuna-desktop provides roost; installing or asserting `roost` by name would
    pull the retired package (or fail once it is gone) instead of the rename."""
    manifest = yaml.safe_load((ROOT / "manifests/desktops/tuna.yaml").read_text())
    assert not any(p.split("/")[-1] == "roost" for p in manifest["packages"]["pacman"])
    containerfile = (ROOT / "Containerfile.arch").read_text()
    assert "AS roost\n" not in containerfile
    assert "experiences/roost/" not in containerfile
    assert not (ROOT / "manifests/desktops/roost.yaml").exists()
    assert not (ROOT / "experiences/roost").exists()


def test_upgrades_from_the_roost_flavor_are_covered():
    """Users of the roost flavor retain session compatibility after an explicit switch."""
    script = (ROOT / "build_scripts/checks/verify-desktop-experience.sh").read_text()
    case = script.split("\ntuna)\n", 1)[1].split("\n\t;;", 1)[0]
    for requirement in ("/usr/share/wayland-sessions/roost.desktop", "NoDisplay=true", "/etc/pam.d/roost-lock", '/usr/bin/roost-$name', "grep -qx 'tuna-desktop'"):
        assert requirement in case
    # beta.2 dropped the roost-* binary links (tuna-os/tuna-desktop#775); the
    # session entry and PAM bridge stay, and no old binary may remain.
    assert 'is still installed' in case
    assert 'require_glob "$compat_link"' not in case
    # pacman -Q resolves provides, so the old name must be compared exactly.
    assert "pacman -Q roost" not in case and "pacman -Qq roost" not in case
    config = yaml.safe_load((ROOT / ".github/build-config.yml").read_text())
    variant = next(v for v in config["variants"] if v["id"] == "marlin")
    flavor = next(f for f in variant["flavors"] if f["id"] == "tuna")
    assert not flavor.get("tag_aliases")
    assert not any(f["id"] == "roost" for f in variant["flavors"])


def greeter_contract(root: Path, owner: str = "tuna-desktop") -> subprocess.CompletedProcess:
    """Run tuna_greeter_contract on a scratch root with a fixed package owner."""
    script = (ROOT / "build_scripts/checks/verify-desktop-experience.sh").read_text()
    function = re.search(r"^tuna_greeter_contract\(\) \{\n.*?^\}$", script, re.M | re.S).group(0)
    body = f"set -euo pipefail\ntuna_installed_file_owner() {{ echo {owner}; }}\n{function}\ntuna_greeter_contract pacman '{root}' || exit 1"
    return subprocess.run(["bash", "-c", body], capture_output=True, text=True)


def greeter_root(tmp_path: Path, *binaries: str, unit: str | None = None) -> Path:
    """A root with these programs, and the unit as the beta.4 package has it."""
    (tmp_path / "usr/bin").mkdir(parents=True)
    (tmp_path / "usr/lib/systemd/user").mkdir(parents=True)
    for name in binaries:
        path = tmp_path / "usr/bin" / name
        path.write_text("#!/bin/sh\necho 1.0.0-beta.4\n")
        path.chmod(0o755)
    if unit:
        (tmp_path / "usr/lib/systemd/user/tuna-greeter.service").write_text(f"[Service]\nExecStart={unit}\n")
    return tmp_path


GDM_GREETER = "/usr/bin/tuna-compositor --greeter"


def test_the_tuna_contract_rejects_the_removed_greeter(tmp_path):
    """The greetd tuna-greeter left the package (tuna-os/tunaos-packages#950).
    It had no user unit; neither it nor its roost-greeter link may come back."""
    result = greeter_contract(greeter_root(tmp_path, "tuna-greeter"))
    assert result.returncode != 0
    script = (ROOT / "build_scripts/checks/verify-desktop-experience.sh").read_text()
    case = script.split("\ntuna)\n", 1)[1].split("\n\t;;", 1)[0]
    code = "\n".join(line for line in case.splitlines() if not line.lstrip().startswith("#"))
    assert 'tuna_greeter_contract "$tuna_backend" || exit 1' in code
    assert "for name in compositor session shell-host shell-gtk ibus-bridge greeter; do" in code
    assert 'tuna_programs="$(tuna_session_programs)" || {' in code
    assert "for binary in $tuna_programs; do" in code


OLDER = {"tuna-compositor", "tuna-session", "tuna-shell-gtk", "tuna-ibus-bridge", "tuna-wallpaper-svg"}


RUNA = {"runa-tuna", "tuna-settings"}


@pytest.mark.parametrize(
    "version,installed,wanted",
    [
        ("1.0.0-beta.3", ("tuna-shell-host",), {"tuna-shell-host"}),
        ("1.0.0-beta.4", (), {"tuna-shell-host"}),
        ("1.0.0-beta.5", (), set()),
        ("1.0.0-beta.5", ("runa-tuna", "tuna-settings"), RUNA),
        ("1.0.0-beta.5", ("runa-tuna",), RUNA),
        ("1.0.0-beta.5", ("tuna-settings",), RUNA),
        ("1.0.0-beta.40", (), set()),
        ("1.0.0", (), set()),
        ("1.0.0-rc.1", (), set()),
        # A version nobody can place keeps the stricter list.
        ("", (), {"tuna-shell-host"}),
        ("0.1.0", (), {"tuna-shell-host"}),
        ("1.0.0-beta.x", (), {"tuna-shell-host"}),
    ],
)
def test_the_tuna_contract_asks_for_the_shell_of_the_installed_release(tmp_path, version, installed, wanted):
    """beta.5 has no tuna-shell-host; its first package has no Runa either."""
    root = greeter_root(tmp_path, "tuna-compositor", *installed)
    (root / "usr/bin/tuna-compositor").write_text(f"#!/bin/sh\necho tuna-compositor {version}\n")
    result = session_programs(root)
    assert result.returncode == 0, result.stderr
    assert set(result.stdout.split()) == OLDER | wanted


def test_the_tuna_contract_rejects_a_compositor_that_does_not_run(tmp_path):
    assert session_programs(greeter_root(tmp_path, "tuna-settings")).returncode != 0


def session_programs(root):
    script = (ROOT / "build_scripts/checks/verify-desktop-experience.sh").read_text()
    function = re.search(r"^tuna_session_programs\(\) \{\n.*?^\}$", script, re.MULTILINE | re.DOTALL).group(0)
    return subprocess.run(
        ["bash", "-c", f'set -euo pipefail\n{function}\ntuna_session_programs "$1"', "programs", str(root)],
        capture_output=True, text=True,
    )


def test_the_tuna_contract_accepts_a_package_without_a_greeter(tmp_path):
    """beta.3, which the RPM and DEB indexes serve."""
    assert greeter_contract(greeter_root(tmp_path)).returncode == 0


def test_the_tuna_contract_accepts_the_inactive_gdm_login_screen(tmp_path):
    """beta.4 (tuna-os/tunaos-packages#1187); marlin:tuna, job 157916144691."""
    root = greeter_root(tmp_path, "tuna-greeter", "tuna-x11-frames", unit=GDM_GREETER)
    result = greeter_contract(root)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "binaries,unit,owner",
    [
        (("tuna-x11-frames",), GDM_GREETER, "tuna-desktop"),
        (("tuna-greeter",), GDM_GREETER, "tuna-desktop"),
        (("tuna-greeter", "tuna-x11-frames"), "/usr/bin/tuna-greeter", "tuna-desktop"),
        (("tuna-greeter", "tuna-x11-frames"), GDM_GREETER, "other"),
    ],
    ids=["no-greeter", "no-x11-frames", "not-the-gdm-unit", "wrong-owner"],
)
def test_the_tuna_contract_rejects_an_incomplete_login_screen(tmp_path, binaries, unit, owner):
    assert greeter_contract(greeter_root(tmp_path, *binaries, unit=unit), owner).returncode != 0


@pytest.mark.parametrize("how", ["file", "symlink", "wants"])
def test_the_tuna_contract_rejects_an_active_login_screen(tmp_path, how):
    root = greeter_root(tmp_path, "tuna-greeter", "tuna-x11-frames", unit=GDM_GREETER)
    shipped = root / "usr/share/tuna-desktop/greeter/gnome-login.session.conf"
    shipped.parent.mkdir(parents=True)
    shipped.write_text("[Unit]\nRequires=tuna-greeter.service\n")
    assert greeter_contract(root).returncode == 0
    if how == "wants":
        link = root / "etc/systemd/user/gnome-session.target.wants/tuna-greeter.service"
        link.parent.mkdir(parents=True)
        link.symlink_to("/usr/lib/systemd/user/tuna-greeter.service")
    else:
        drop_in = root / "etc/systemd/user/gnome-session@gnome-login.target.d/gnome-login.session.conf"
        drop_in.parent.mkdir(parents=True)
        if how == "file":
            drop_in.write_text(shipped.read_text())
        else:
            drop_in.symlink_to(shipped)
    assert greeter_contract(root).returncode != 0


def test_retired_roost_tags_cannot_be_promoted_by_the_rename():
    for name in ("build-variant.yml", "reusable-build-image.yml"):
        workflow = (ROOT / ".github/workflows" / name).read_text()
        assert "tag-aliases" not in workflow
        assert "tag_aliases" not in workflow
        assert "TAG_ALIASES" not in workflow


def test_retired_flavor_has_an_explicit_switch_and_recovery_procedure():
    guide = (ROOT / "experiences/tuna/README.md").read_text()
    assert "stop publishing" in guide
    assert "sudo bootc switch --enforce-container-sigpolicy ghcr.io/tuna-os/marlin:tuna" in guide
    assert "sudo bootc status" in guide
    assert "sudo bootc rollback" in guide
    assert "/var/home" in guide
    assert "must still prove" in guide
