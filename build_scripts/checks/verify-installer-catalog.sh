#!/usr/bin/env bash
# Build gate (tunaOS#4858): the installer's image list names this project's
# images only.
#
# Every installer frontend reads /etc/bootc-installer/images.json before the
# catalog it bundles from fisherman. That bundled catalog lists other
# projects' images: the Bonito Installer offered "Aurora > Aurora DX > Fedora
# 43" (ghcr.io/ublue-os/aurora-dx:43). 90-image-info.sh writes the system
# catalog; this check reads it back from the image and fails the build when:
#
#   - the catalog is missing, or is not a JSON object with a non-empty
#     `images` list (a frontend then falls back to the bundled catalog);
#   - the catalog has no `fallback_flatpaks` list (bootc-installer needs it);
#   - a leaf names an image outside the registry and namespace of the
#     recipe's imgref. That ref is the configured publish destination
#     (scripts/published-image-ref.sh: [build.publish] in tunaos.toml);
#   - no leaf names the recipe's imgref, the image this installer installs;
#   - a leaf has no `filesystem` key, an invalid `filesystem`, an EL10 leaf
#     does not set it to `xfs`, or a non-EL leaf sets it to `xfs`
#     (tunaOS#5887; the installer defaults omitted filesystems to btrfs).
#
# A leaf's references are `imgref`, `registry` + `tag` (the registry comes
# from the nearest node that sets it) and `nvidia_imgref`, the same rules as
# bootc-installer's shared/catalog/README.md.
#
# TUNAOS_INSTALLER_ETC points the check at a fixture directory.
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
context_root="$(cd "${script_dir}/../.." && pwd)"
etc_dir="${TUNAOS_INSTALLER_ETC:-/etc/bootc-installer}"
env_is_el10=false
if [[ "${IS_ALMALINUX:-false}" == true || "${IS_ALMALINUXKITTEN:-false}" == true || "${IS_CENTOS:-false}" == true || "${IS_RHEL:-false}" == true ]] && [[ "${IS_HUMMINGBIRD:-false}" != true && "${IS_ELN:-false}" != true ]]; then
	env_is_el10=true
fi
env_is_non_el=false
if [[ "${env_is_el10}" != true ]]; then
	if [[ "${IS_FEDORA:-false}" == true || "${IS_HUMMINGBIRD:-false}" == true || "${IS_ELN:-false}" == true || "${IS_UBUNTU:-false}" == true || "${IS_DEBIAN:-false}" == true || "${IS_ARCH:-false}" == true || "${IS_OPENSUSE:-false}" == true || "${IS_GENTOO:-false}" == true || "${IS_WOLFI:-false}" == true ]]; then
		env_is_non_el=true
	fi
fi

python3 - "${etc_dir}/recipe.json" "${etc_dir}/images.json" "${context_root}" "${env_is_el10}" "${env_is_non_el}" "${BASE_IMAGE:-}" <<'PYEOF'
import importlib.util
import json
from pathlib import Path
import sys

recipe_path, catalog_path, context_root, env_is_el10, env_is_non_el, base_image = sys.argv[1:7]
ALLOWED_FILESYSTEMS = ("xfs", "btrfs", "ext4")


def fail(message):
    print(f"ERROR: verify-installer-catalog: {message}", file=sys.stderr)
    print("TUNAOS_INSTALLER_CATALOG_FAIL")
    sys.exit(1)


def load_el10_policy():
    root = Path(context_root)
    config_path = root / "tunaos.toml"
    lib_dir = root / "scripts/lib"
    medium_path = lib_dir / "installer_medium.py"
    cfg_mod_path = lib_dir / "tunaos_config.py"
    if config_path.is_file() and medium_path.is_file() and cfg_mod_path.is_file():
        cfg_spec = importlib.util.spec_from_file_location("_tunaos_config", cfg_mod_path)
        cfg_mod = importlib.util.module_from_spec(cfg_spec)
        cfg_spec.loader.exec_module(cfg_mod)
        med_spec = importlib.util.spec_from_file_location("_installer_medium", medium_path)
        med_mod = importlib.util.module_from_spec(med_spec)
        med_spec.loader.exec_module(med_mod)
        primary = cfg_mod.parse(config_path.read_bytes(), str(config_path))
        return med_mod.known_image_names(primary), med_mod.el10_image_names(primary), med_mod.is_el10
    return set(), set(), None


known_variants, el10_variants, el10_base_fn = load_el10_policy()


def is_el10_base(base):
    if el10_base_fn is not None:
        return el10_base_fn(base)
    return any(tok in (base or "").lower() for tok in ("almalinux", "centos-bootc"))


try:
    with open(recipe_path) as f:
        imgref = json.load(f).get("imgref") or ""
except (OSError, ValueError) as error:
    fail(f"cannot read {recipe_path}: {error}")
if "/" not in imgref:
    fail(f"{recipe_path} has no published imgref (got {imgref!r})")
prefix = imgref.rsplit("/", 1)[0] + "/"

try:
    with open(catalog_path) as f:
        catalog = json.load(f)
except (OSError, ValueError) as error:
    fail(f"cannot read {catalog_path}: {error}; the installer would list its bundled catalog")
images = catalog.get("images") if isinstance(catalog, dict) else None
if not isinstance(images, list) or not images:
    fail(f"{catalog_path} has no non-empty `images` list; the installer would list its bundled catalog")
if not isinstance(catalog.get("fallback_flatpaks"), list):
    fail(f"{catalog_path} has no `fallback_flatpaks` list; bootc-installer exits with KeyError at start")

refs = []
leaves = []


def walk(nodes, registry, trail):
    for node in nodes:
        if not isinstance(node, dict):
            fail(f"{catalog_path}: entry under {trail or 'the root'} is not an object")
        name = trail + " > " + str(node.get("name", "?")) if trail else str(node.get("name", "?"))
        node_registry = node.get("registry") or registry
        if node.get("children"):
            walk(node["children"], node_registry, name)
            continue
        leaf = []
        if node.get("imgref"):
            leaf.append(node["imgref"])
        elif node.get("tag") and node_registry:
            leaf.append(f"{node_registry}:{node['tag']}")
        if node.get("nvidia_imgref"):
            leaf.append(node["nvidia_imgref"])
        if not leaf:
            fail(f"{catalog_path}: {name} names no image")
        refs.extend((name, ref) for ref in leaf)
        leaves.append((name, leaf, node.get("filesystem")))


def ref_image_name(ref):
    tail = ref.rsplit("/", 1)[-1]
    return tail.split("@", 1)[0].split(":", 1)[0]


walk(images, "", "")
foreign = [f"{name} ({ref})" for name, ref in refs if not ref.startswith(prefix)]
if foreign:
    fail(f"{catalog_path} lists images outside {prefix}: " + "; ".join(foreign))
if imgref not in (ref for _, ref in refs):
    fail(f"{catalog_path} does not list this image, {imgref}")
for name, leaf_refs, fs in leaves:
    if not isinstance(fs, str) or not fs.strip():
        fail(f"{catalog_path}: {name} has no `filesystem`; installer falls back to btrfs")
    if fs not in ALLOWED_FILESYSTEMS:
        fail(f"{catalog_path}: {name} has invalid `filesystem` {fs!r}; expected one of {list(ALLOWED_FILESYSTEMS)}")
    image_names = [ref_image_name(ref) for ref in leaf_refs]
    is_el10_leaf = any(image_name in el10_variants for image_name in image_names)
    is_non_el_leaf = any(
        image_name in known_variants and image_name not in el10_variants
        for image_name in image_names
    )
    if not is_el10_leaf and not is_non_el_leaf and imgref in leaf_refs:
        if env_is_el10 == "true" or is_el10_base(base_image):
            is_el10_leaf = True
        elif env_is_non_el == "true" or bool(base_image.strip()):
            is_non_el_leaf = True
    if is_el10_leaf and fs != "xfs":
        fail(f"{catalog_path}: EL10 leaf {name} must set `filesystem` to 'xfs' (got {fs!r})")
    if is_non_el_leaf and fs == "xfs":
        fail(f"{catalog_path}: non-EL leaf {name} must not set `filesystem` to 'xfs' (expected 'btrfs' or 'ext4')")
print(f"TUNAOS_INSTALLER_CATALOG_OK leaves={len(refs)} prefix={prefix} "
      + " ".join(ref for _, ref in refs))
PYEOF
