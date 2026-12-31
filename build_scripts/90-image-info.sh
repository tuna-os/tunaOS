#!/usr/bin/env bash

set -xeuo pipefail
printf "::group:: === 90 Image Info ===\n"

source /run/context/build_scripts/lib.sh

# Name, URLs, codenames and CPE come from tunaos.toml through this generated
# adapter (scripts/config.py generate-identity), for TunaOS and forks alike.
# There is deliberately no built-in fallback: a missing file is a broken
# build context, not a reason to stamp stock TunaOS identity on a fork.
DEFAULT_IDENTITY_ENV=/run/context/build_scripts/lib/identity.env
if [[ -n "${TUNAOS_IDENTITY_ENV:-}" && "${TUNAOS_IDENTITY_TEST_OVERRIDE:-}" != 1 ]]; then
	echo "ERROR: TUNAOS_IDENTITY_ENV is test-only; build identity must use ${DEFAULT_IDENTITY_ENV}" >&2
	exit 1
fi
IDENTITY_ENV="${TUNAOS_IDENTITY_ENV:-${DEFAULT_IDENTITY_ENV}}"
if [[ ! -f "${IDENTITY_ENV}" || ! -r "${IDENTITY_ENV}" ]]; then
	echo "ERROR: ${IDENTITY_ENV} is missing or unreadable; run scripts/config.py generate-identity" >&2
	exit 1
fi
# shellcheck source=lib/identity.env
if ! source "${IDENTITY_ENV}"; then
	echo "ERROR: ${IDENTITY_ENV} could not be sourced; run scripts/config.py generate-identity" >&2
	exit 1
fi

# Fold a friendly alias tag onto the canonical variant id it belongs to.
#
# The table is generated from each variant's `aliases` in tunaos.toml
# (scripts/config.py generate-variant-aliases). An alias is only a second tag
# for the same digest, so it must never become the image's identity
# (VARIANT_ID/hostname) and it is not a valid key for the codename table below.
VARIANT_ALIASES="${TUNAOS_VARIANT_ALIASES:-/run/context/build_scripts/lib/variant-aliases.tsv}"
if [[ ! -f "${VARIANT_ALIASES}" ]]; then
	echo "ERROR: ${VARIANT_ALIASES} is missing; run scripts/config.py generate-variant-aliases" >&2
	exit 1
fi
canonical_variant() {
	local owner
	owner="$(awk -F'\t' -v alias="$1" '$1 == alias { print $2 }' "${VARIANT_ALIASES}")"
	echo "${owner:-$1}"
}

# lib.sh derives IMAGE_NAME from the detected base whenever the Containerfile
# does not pin it, and that derivation hands back the distro alias (sailfin
# builds arrive here as "opensuse" and guppy as "gentoo"), which would brand the
# image with the alias and abort the codename lookup below. Canonicalize first.
IMAGE_NAME="$(canonical_variant "${IMAGE_NAME:-${IMAGE_NAME_VARIANT:-}}")"

IMAGE_REF="ostree-image-signed:docker://${IMAGE_REGISTRY:-ghcr.io}/${IMAGE_VENDOR}/${IMAGE_NAME}"
IMAGE_INFO="/usr/share/ublue-os/image-info.json"
IMAGE_FLAVOR="${DESKTOP_FLAVOR:-gnome}"
IMAGE_PRETTY_NAME="${IMAGE_NAME^}"

# /usr/share/ublue-os ships with UB/Fedora base images but not Ubuntu.
mkdir -p "$(dirname "$IMAGE_INFO")"

cat >$IMAGE_INFO <<EOF
  {
    "image-name": "${IMAGE_NAME}",
    "image-ref": "${IMAGE_REF}",
    "image-flavor": "${IMAGE_FLAVOR}",
    "image-vendor": "${IMAGE_VENDOR}",
    "image-tag": "latest",
    "major-version": "${MAJOR_VERSION_NUMBER}",
    "sha": "${SHA_HEAD_SHORT:-testing}",
    "base-image": "${BASE_IMAGE}"
  }
EOF

# verify-branding.sh runs here at build time and again inside the booted image,
# where no build environment exists. Persist the namespace this script just
# stamped (resolved from tunaos.toml [build.publish], the operator override or
# the repository owner by scripts/lib/publish-destination.sh) so the verifier
# expects the same namespace instead of a hardcoded tuna-os.
install -d /usr/share/tunaos
printf '%s\n' "${IMAGE_VENDOR}" >/usr/share/tunaos/image-vendor
# The installed verifier runs after the build context is gone. Persist the
# generated identity policy beside the runtime image identity on every path
# that invokes this shared writer, including manifest-driven desktops and
# overlays.
install -Dm0644 "${IDENTITY_ENV}" /usr/share/tunaos/identity-config.env

# Every variant shipped these two pointing at projectbluefin.io, inherited
# verbatim from the bluefin-lts script this one started as, while SUPPORT_URL
# and BUG_REPORT_URL were already ours. A user running `gnome-control-center
# info-overview` on any TunaOS image was sent to another project's front page.
# The contract missed it because it only asserted the two URLs that were
# already correct; verify-branding.sh now checks all four.
HOME_URL="${TUNAOS_HOME_URL}"
DOCUMENTATION_URL="${TUNAOS_DOCUMENTATION_URL}"
SUPPORT_URL="${TUNAOS_SUPPORT_URL}"
BUG_REPORT_URL="${TUNAOS_BUG_REPORT_URL}"

# Files in system_files that name the project write @TUNAOS_<NAME>@ where the
# value belongs, <NAME> being a variable of the identity adapter sourced above
# (tunaos.toml [project] and [defaults.branding]). Render them here, in every
# build path that runs this script, so a fork never edits a TunaOS literal and
# the stock project name and URLs land byte for byte where they always did.
# Idempotent: an overlay re-copies system_files and runs this script again.
# The values are validated plain words and https URLs; only sed's `&`, `\` and
# the `|` delimiter need escaping.
tunaos_render_tokens() {
	local file name value replacement
	for file in "$@"; do
		[[ -f "${file}" ]] || continue
		for name in TUNAOS_PROJECT_NAME TUNAOS_HOME_URL TUNAOS_COUNTME_METRICS_URL; do
			value="${!name}"
			replacement="$(printf '%s' "${value}" | sed 's/[\\&|]/\\&/g')"
			sed -i "s|@${name}@|${replacement}|g" "${file}"
		done
		if grep -q '@TUNAOS_[A-Z_]*@' "${file}"; then
			echo "ERROR: ${file} still has an identity token no adapter value fills: $(grep -o '@TUNAOS_[A-Z_]*@' "${file}" | sort -u | tr '\n' ' ')" >&2
			exit 1
		fi
	done
}
tunaos_render_tokens \
	/usr/share/plasma/look-and-feel/org.tunaos.desktop/metadata.json \
	/usr/share/plasma/look-and-feel/org.tunaos.light.desktop/metadata.json \
	/usr/share/wallpapers/TunaOS/metadata.json \
	/usr/lib/systemd/system/tunaos-live-ready.service \
	/usr/lib/systemd/system/tunaos-countme.service \
	/usr/lib/systemd/system/tunaos-countme.timer \
	/etc/systemd/system/bootc-image-factory-build.service \
	/etc/bootc-installer/recipe.json \
	/usr/share/bootc-installer/credits.json \
	/usr/share/plymouth/themes/*/*.plymouth

# TunaOS variants are named for fish. Keep VERSION_CODENAME tied to that
# identity instead of inheriting the unrelated legacy dinosaur codename.
# Each variant's codename is declared in tunaos.toml.
#
# Keyed on the canonical variant id, not on IMAGE_NAME: IMAGE_NAME carries the
# *publish* name (`bonito` for bonito-rawhide, `flounder` for flounder-sid) and,
# on bases where the Containerfile does not pin it, whatever lib.sh derived from
# the base image. IMAGE_NAME_VARIANT is the variant id build-image-inner.sh
# passes verbatim, so prefer it and fall back to the canonicalized IMAGE_NAME.
VARIANT_KEY="$(canonical_variant "${IMAGE_NAME_VARIANT:-${IMAGE_NAME}}")"
CODE_NAME="${TUNAOS_CODENAMES["${VARIANT_KEY}"]:-}"
if [[ -z "${CODE_NAME}" ]]; then
	echo "ERROR: no codename defined in tunaos.toml for variant: ${VARIANT_KEY}" \
		"(IMAGE_NAME_VARIANT=${IMAGE_NAME_VARIANT:-unset}, IMAGE_NAME=${IMAGE_NAME})" >&2
	exit 1
fi

chmod 644 $IMAGE_INFO

# Which os-release files to write.
#
# /usr/lib/os-release is the canonical one, but writing ONLY it is not enough:
# a base can ship a second, *real* /etc/os-release rather than the conventional
# symlink into /usr/lib. Arch is exactly that case — its `filesystem` package
# installs only usr/lib/os-release (verified against filesystem-2025.10.12),
# and the archlinux container image adds an independent /etc copy on top.
#
# Everything that asks "what OS is this" — systemd, GNOME About, GDM,
# fastfetch, and build_scripts/checks/verify-branding.sh:61 — looks at
# /etc/os-release first. So marlin's /usr/lib/os-release said "Marlin" while
# the file every reader consulted still said Arch Linux, with Arch's support
# URLs and archlinux-logo. Run 31013418173 reported all ten branding fields as
# upstream for exactly this reason, while image-info.json (a separate file,
# written by this same script) was correct — which is what made it look like
# the script had not run at all.
#
# `-ef` compares device+inode through symlinks, so the conventional
# /etc/os-release -> ../usr/lib/os-release layout adds nothing here and is
# left as a symlink. Only a genuinely separate file gets written twice.
#
# The two paths are overridable for tests only, the same way
# verify-branding.sh takes TUNAOS_OS_RELEASE; builds never set them.
OS_RELEASE_USR="${TUNAOS_OS_RELEASE_USR:-/usr/lib/os-release}"
OS_RELEASE_ETC="${TUNAOS_OS_RELEASE_ETC:-/etc/os-release}"
OS_RELEASE_FILES=("$OS_RELEASE_USR")
if [[ -e "$OS_RELEASE_ETC" ]] && ! [[ "$OS_RELEASE_ETC" -ef "$OS_RELEASE_USR" ]]; then
	OS_RELEASE_FILES+=("$OS_RELEASE_ETC")
fi

# Replace-or-append, never blind append, and never substitute-only.
#
# These used to be written two different wrong ways.
#
# `tee -a` is only correct when the base does not already define the key.
# Ubuntu DOES define SUPPORT_URL, so grouper shipped os-release containing BOTH
#
#   SUPPORT_URL="https://help.ubuntu.com/"          <- upstream, line 1
#   SUPPORT_URL="https://github.com/tuna-os/..."    <- ours, appended
#
# and which one wins depends entirely on the reader. Shell sourcing takes the
# last; every `grep ... | head -1` parser — including
# build_scripts/checks/verify-branding.sh — takes the FIRST, i.e. Ubuntu's. So
# the field was never "lost": it was set correctly and then out-voted by the
# copy already there. A duplicate key is worse than a missing one, because both
# readings are defensible and the file looks right to whoever greps it the way
# that agrees with them.
#
# A bare `sed s|^KEY=.*|...|` has the mirror-image flaw: it is only correct
# when the base ALREADY defines the key, and silently does nothing when it
# does not. No RPM base defines VERSION_CODENAME and Arch defines neither it
# nor VARIANT_ID, so the fish codename never landed on yellowfin, skipjack,
# albacore (#1007) or marlin (#1015) — the substitution matched no line and
# exited 0.
osr_set() {
	local key="$1" value="$2" file replacement
	# The value is a sed REPLACEMENT: `&` there means "the matched text", and
	# `\` and the `|` delimiter end or alter it. A configured URL such as
	# https://x.example/?a=1&b=2 is valid, so escape all three; unescaped, the
	# `&` pasted the old KEY=... line into the field.
	replacement="$(printf '%s' "$value" | sed 's/[\\&|]/\\&/g')"
	for file in "${OS_RELEASE_FILES[@]}"; do
		if grep -q "^${key}=" "$file"; then
			# `|` delimiter rather than `/`: values may contain slashes (URLs).
			sed -i "s|^${key}=.*|${key}=\"${replacement}\"|" "$file"
		else
			echo "${key}=\"${value}\"" >>"$file"
		fi
	done
}

# OS Release File (changed in order with upstream)
osr_set NAME "${IMAGE_PRETTY_NAME}"
osr_set VERSION_CODENAME "${CODE_NAME}"
# Rolling bases (Debian sid, Arch) ship no VERSION_ID. bootc names the GRUB BLS
# entries from it and falls back to the deployment digest, so the default entry
# order after `bootc upgrade` is arbitrary (bootc-dev/bootc#2669,
# tuna-os/tunaos#4843). bootc v1.16.11 sorts entry files by version before the
# priority suffix, and rollback only changes the suffix. A per-build value
# would keep the newer entry first after rollback, so stamp one constant:
# the suffix then decides the order. Bases that define a VERSION_ID (trixie,
# Ubuntu, EL, Fedora) keep theirs.
VERSION_ID_FALLBACK="1"
for _osr in "${OS_RELEASE_FILES[@]}"; do
	if ! grep -q '^VERSION_ID=' "$_osr"; then
		echo "VERSION_ID=\"${VERSION_ID_FALLBACK}\"" >>"$_osr"
	fi
done
osr_set VARIANT_ID "${IMAGE_NAME}"
osr_set PRETTY_NAME "${IMAGE_PRETTY_NAME}"
osr_set HOME_URL "${HOME_URL}"
osr_set BUG_REPORT_URL "${BUG_REPORT_URL}"
# The product part is IMAGE_NAME, the publish name (bonito for bonito-rawhide),
# as TunaOS has always written it; VERSION_CODENAME carries the variant key.
osr_set CPE_NAME "cpe:/o:${TUNAOS_CPE_VENDOR}:${IMAGE_NAME}-${TUNAOS_PROJECT_ID}"

# Dynamically interpolate the specific variant name and logo path in the installer recipe.json
RECIPE_FILE="/etc/bootc-installer/recipe.json"
if [[ -f "${RECIPE_FILE}" ]]; then
	BASE_OS_NAME="Enterprise Linux"
	if [[ "$IS_FEDORA" == true ]]; then BASE_OS_NAME="Fedora"; fi
	if [[ "$IS_HUMMINGBIRD" == true ]]; then BASE_OS_NAME="Fedora Hummingbird"; fi
	if [[ "${IS_ELN:-false}" == true ]]; then BASE_OS_NAME="Fedora ELN"; fi
	if [[ "$IS_ALMALINUX" == true ]]; then BASE_OS_NAME="AlmaLinux"; fi
	if [[ "$IS_ALMALINUXKITTEN" == true ]]; then BASE_OS_NAME="AlmaLinux Kitten"; fi
	if [[ "$IS_CENTOS" == true ]]; then BASE_OS_NAME="CentOS Stream"; fi
	if [[ "$IS_UBUNTU" == true ]]; then BASE_OS_NAME="Ubuntu"; fi
	if [[ "$IS_DEBIAN" == true ]]; then BASE_OS_NAME="Debian"; fi
	if [[ "$IS_ARCH" == true ]]; then BASE_OS_NAME="Arch Linux"; fi
	if [[ "$IS_OPENSUSE" == true ]]; then BASE_OS_NAME="openSUSE Tumbleweed"; fi
	if [[ "$IS_GENTOO" == true ]]; then BASE_OS_NAME="Gentoo Linux"; fi
	if [[ "${IS_WOLFI:-false}" == true ]]; then BASE_OS_NAME="Wolfi"; fi

	DESKTOP_PRETTY_NAME="GNOME"
	if [[ "${IMAGE_FLAVOR}" == "kde" || "${IMAGE_FLAVOR}" == *"kde"* ]]; then DESKTOP_PRETTY_NAME="KDE Plasma"; fi
	if [[ "${IMAGE_FLAVOR}" == "cosmic" || "${IMAGE_FLAVOR}" == *"cosmic"* ]]; then DESKTOP_PRETTY_NAME="COSMIC"; fi
	if [[ "${IMAGE_FLAVOR}" == "niri" || "${IMAGE_FLAVOR}" == *"niri"* ]]; then DESKTOP_PRETTY_NAME="Niri"; fi
	if [[ "${IMAGE_FLAVOR}" == "xfce" || "${IMAGE_FLAVOR}" == *"xfce"* ]]; then DESKTOP_PRETTY_NAME="XFCE"; fi
	if [[ "${IMAGE_FLAVOR}" == "pantheon" || "${IMAGE_FLAVOR}" == *"pantheon"* ]]; then DESKTOP_PRETTY_NAME="Pantheon"; fi

	# The installer shows the mark this image already carries: the variant's
	# emoji from tunaos.toml (scripts/branding/make-logos.py), installed as
	# /usr/share/pixmaps/tunaos.svg below, or the generic mark for a name with
	# none. bootc-installer reads an absolute path as a file and maps /usr/
	# to /run/host/usr/ in its Flatpak, so every variant and every fork gets
	# its own mark. The installer's bundled GResource held marks for only five
	# TunaOS names (tunaos, bonito, skipjack, albacore, yellowfin); the rest
	# showed the TunaOS fish (tuna-os/tunaOS#1056, #3668).
	DISTRO_LOGO_RES="/usr/share/pixmaps/tunaos.svg"

	# The build engine resolves the canonical TOML published ref in the host
	# context and passes that exact value through TUNAOS_PUBLISHED_IMAGE_REF.
	RECIPE_IMGREF="${TUNAOS_PUBLISHED_IMAGE_REF:?missing canonical published image ref}"

	# Who makes the first account. The Rune installers (tuna-os/installer) show
	# the account page only for a recipe with a `user` step. Without one, an
	# install of a desktop with no first-boot setup has nobody to sign in as
	# (tunaOS#6510). GNOME, Tuna and Pantheon make the account at the first boot
	# (gnome-initial-setup, io.elementary.initial-setup). A flavor that names no
	# desktop, such as `base` or an overlay, keeps the step list it has.
	RECIPE_ACCOUNT="keep"
	case "${IMAGE_FLAVOR}" in
	gnome* | tuna* | pantheon*) RECIPE_ACCOUNT="first-boot" ;;
	kde* | cosmic* | niri* | xfce*) RECIPE_ACCOUNT="installer" ;;
	esac

	python3 - "${RECIPE_FILE}" "${IMAGE_PRETTY_NAME}" "${DISTRO_LOGO_RES}" "${BASE_OS_NAME}" "${DESKTOP_PRETTY_NAME}" "${RECIPE_IMGREF}" "${TUNAOS_PROJECT_NAME}" "${RECIPE_ACCOUNT}" <<'PYEOF'
import json
import sys

path, pretty_name, distro_logo, base_os, desktop_name, imgref, project_name, account = sys.argv[1:9]
with open(path, "r") as f:
    recipe = json.load(f)

recipe["distro_name"] = pretty_name
recipe["welcome_title"] = f"Welcome to {pretty_name}"
recipe["distro_logo"] = distro_logo
if "tour" in recipe and "welcome" in recipe["tour"]:
    recipe["tour"]["welcome"]["title"] = f"Welcome to {pretty_name}"
    recipe["tour"]["welcome"]["description"] = (
        f"{pretty_name} is an immutable, container-native Linux operating system "
        "built for enterprise workstations and developers."
    )

tour = recipe.get("tour", {})
new_tour = {}
if "welcome" in tour:
    new_tour["welcome"] = tour["welcome"]
if "features" in tour:
    new_tour["features"] = tour["features"]

new_tour["distro"] = {
    "image": "/run/host/usr/share/bootc-installer/images/tunaos-install.png",
    "title": f"Built on {base_os}",
    "description": (
        f"{pretty_name} leverages the solid foundation of stable {base_os} packages "
        "to ensure maximum compatibility and package availability."
    ),
}

new_tour["desktop"] = {
    "image": "/run/host/usr/share/bootc-installer/images/tunaos-install.png",
    "title": f"{desktop_name} Desktop",
    "description": (
        f"Enjoy a custom-integrated, modern {desktop_name} workspace configured for "
        "performance, accessibility, and style."
    ),
}

if "community" in tour:
    new_tour["community"] = tour["community"]
if "completed" in tour:
    new_tour["completed"] = tour["completed"]

recipe["tour"] = new_tour

if account == "installer":
    recipe["steps"]["user"] = {"template": "user"}
elif account == "first-boot":
    recipe["steps"].pop("user", None)

recipe["imgref"] = imgref
recipe["local_imgref"] = f"containers-storage:{imgref}"

import re
# Unmodified shipped slides use the template project token. A fork may also
# supply slides using its configured name. Rename display text only; preserve
# paths, URI data and image refs verbatim.
project_names = sorted({'TunaOS', '@TUNAOS_PROJECT_NAME@', project_name}, key=len, reverse=True)
project = re.compile(r'(?<![A-Za-z0-9_@/.:-])(?:' + '|'.join(re.escape(name) for name in project_names) + r')(?![.]?[A-Za-z0-9_@/-])')
uri = re.compile(r'<[^>]*>|(?<=\]\()[^)\s]+|(?:[A-Za-z][A-Za-z0-9+.-]*://|mailto:|(?<![A-Za-z0-9])(?:/|\./|\.\./))[^\s<>' + chr(34) + chr(39) + r']+')
def rename(text):
    result, start = [], 0
    for match in uri.finditer(text):
        result.extend((project.sub(lambda _: pretty_name, text[start:match.start()]), match.group()))
        start = match.end()
    result.append(project.sub(lambda _: pretty_name, text[start:]))
    return ''.join(result)
for slide in recipe.get('tour', {}).values():
    for key in ('title', 'description'):
        if isinstance(slide.get(key), str):
            slide[key] = rename(slide[key])

with open(path, "w") as f:
    json.dump(recipe, f, indent=2)
PYEOF
	if ! grep -qF "\"imgref\": \"${RECIPE_IMGREF}\"" "${RECIPE_FILE}"; then
		echo "ERROR: ${RECIPE_FILE} does not name ${RECIPE_IMGREF}; installer target ref is inconsistent" >&2
		exit 1
	fi

	# The installer's image list (tunaOS#4858, #5887). Every frontend reads
	# /etc/bootc-installer/images.json first. Without it, they fall back to the
	# catalog bundled from fisherman, which lists other projects' images: the
	# Bonito Installer offered "Aurora > Aurora DX > Fedora 43". This catalog
	# lists this image only. A custom image reference still reaches any other.
	# fallback_flatpaks is required: bootc-installer v2026.10.31-23e47c51 (the
	# image-versions.yaml pin) indexes it at import and exits with KeyError.
	# The installer now defaults omitted filesystems to btrfs, so every leaf
	# names its root filesystem explicitly using the same rule as
	# scripts/lib/installer_medium.py and installer-medium/evidence/images.json:
	# xfs on EL10 and ELN bases, ext4 when declared/measured on a composefs cell, and
	# btrfs on every other base.
	CATALOG_IS_EL10=false
	if [[ "${IS_ALMALINUX:-false}" == true || "${IS_ALMALINUXKITTEN:-false}" == true || "${IS_CENTOS:-false}" == true || "${IS_RHEL:-false}" == true ]] && [[ "${IS_HUMMINGBIRD:-false}" != true ]] || [[ "${IS_ELN:-false}" == true ]]; then
		CATALOG_IS_EL10=true
	fi
	python3 - "${RECIPE_FILE%/*}/images.json" "${IMAGE_PRETTY_NAME}" "${RECIPE_IMGREF}" "/run/context" "${VARIANT_KEY}:${TUNAOS_IMAGE_FLAVOR:-${IMAGE_FLAVOR}}" "${CATALOG_IS_EL10}" "${BASE_IMAGE}" <<'PYEOF'
import importlib.util
import json
from pathlib import Path
import sys

path, name, imgref, context_dir, cell, env_is_el10, base_image = sys.argv[1:8]


def resolve_filesystem():
    root = Path(context_dir)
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
        evidence_path = root / "installer-medium/evidence/images.json"
        evidence = med_mod.load_evidence(evidence_path) if evidence_path.is_file() else {}
        variant_name = med_mod.canonical(cell).partition(":")[0]
        if variant_name in primary.get("variants", {}) or any(
            med_mod.canonical(e.get("cell", "")) == med_mod.canonical(cell)
            for e in primary.get("installer_medium", {}).get("cells", [])
        ):
            return med_mod.cell_filesystem(primary, cell, evidence=evidence)
        if env_is_el10 == "true" or med_mod.is_el10(base_image):
            return "xfs"
        return "btrfs"
    if env_is_el10 == "true" or any(tok in base_image.lower() for tok in ("almalinux", "centos-bootc")):
        return "xfs"
    return "btrfs"


filesystem = resolve_filesystem()
with open(path, "w") as f:
    json.dump({"images": [{"name": name, "imgref": imgref, "filesystem": filesystem}], "fallback_flatpaks": []}, f, indent=2)
    f.write("\n")
PYEOF
	IS_ELN="${IS_ELN:-false}" /run/context/build_scripts/checks/verify-installer-catalog.sh
fi

osr_set DOCUMENTATION_URL "${DOCUMENTATION_URL}"
osr_set SUPPORT_URL "${SUPPORT_URL}"
osr_set DEFAULT_HOSTNAME "${IMAGE_NAME}"
osr_set BUILD_ID "${SHA_HEAD_SHORT:-testing}"

# The image names no host. systemd uses DEFAULT_HOSTNAME only while
# /etc/hostname is absent or empty, and the installer writes that file for an
# installed system. docker.io/library/ubuntu:resolute ships it containing
# "localhost.localdomain", so every grouper booted with that name (Gate
# hostname FAIL, run 44926166422). During a RUN step the builder bind-mounts
# its own /etc/hostname over the image's, and rm fails there with EBUSY.
# scripts/build-image-inner.sh builds with --no-hostname, so this step sees
# and removes the image's own file, and verify-image-hostname.sh then checks
# the built image.
if ! grep -qs ' /etc/hostname ' /proc/self/mountinfo; then
	rm -f /etc/hostname
fi

# systemd applies DEFAULT_HOSTNAME only when the kernel has no hostname yet.
# Arch's kernel is built with CONFIG_DEFAULT_HOSTNAME="archlinux", so PID 1
# finds a name already set and keeps it ("No hostname configured, leaving
# existing hostname in place"). Every marlin boots as "archlinux", although
# its initrd-release and os-release both say DEFAULT_HOSTNAME=marlin
# (tunaOS#5509; strict run 47568465089). This unit applies DEFAULT_HOSTNAME
# early in the real root, but only when nothing configured a hostname: no
# /etc/hostname, no systemd.hostname= and no system.hostname credential.
# Where the kernel default is unset (Fedora, Debian, Ubuntu), PID 1 has
# already applied DEFAULT_HOSTNAME and the unit changes nothing. It is
# enabled by a static wants link under /usr, because 00-copy-files.sh and the
# presets do not run on every base.
install -Dm0755 /dev/stdin /usr/libexec/tunaos-default-hostname <<'EOF'
#!/bin/sh
# Apply os-release DEFAULT_HOSTNAME when nothing configured a hostname
# (tunaOS#5509). Installed by build_scripts/90-image-info.sh.
set -eu
configured() {
	if [ -s /etc/hostname ] && sed -e 's/#.*//' /etc/hostname | grep -q '[^[:space:]]'; then
		return 0
	fi
	grep -qE '(^| )systemd\.hostname=' /proc/cmdline || [ -e /run/credentials/@system/system.hostname ]
}
want=""
for f in /etc/os-release /usr/lib/os-release; do
	[ -r "$f" ] || continue
	want="$(sed -n 's/^DEFAULT_HOSTNAME=//p' "$f" | tail -n 1 | tr -d "\"'")"
	break
done
if ! configured && [ -n "$want" ] && [ "$(cat /proc/sys/kernel/hostname)" != "$want" ]; then
	printf '%s' "$want" >/proc/sys/kernel/hostname
	echo "tunaos-default-hostname: hostname set to DEFAULT_HOSTNAME=${want}"
fi
EOF
install -Dm0644 /dev/stdin /usr/lib/systemd/system/tunaos-default-hostname.service <<'EOF'
[Unit]
Description=Apply the image's DEFAULT_HOSTNAME over the kernel's built-in hostname
Documentation=https://github.com/tuna-os/tunaOS/issues/5509
DefaultDependencies=no
After=systemd-remount-fs.service
Before=sysinit.target systemd-hostnamed.service network-pre.target
Wants=network-pre.target
ConditionPathExists=!/etc/initrd-release

[Service]
Type=oneshot
ExecStart=/usr/libexec/tunaos-default-hostname

[Install]
WantedBy=sysinit.target
EOF
mkdir -p /usr/lib/systemd/system/sysinit.target.wants
ln -sf ../tunaos-default-hostname.service \
	/usr/lib/systemd/system/sysinit.target.wants/tunaos-default-hostname.service

# ublue's terminal banner (umotd / uwelcome from projectbluefin/common) linked
# Bluefin's issues, docs and "Ask Bluefin" in every interactive shell. This
# script runs after every Containerfile lays common down, so it is the last
# writer of those files.
DOCUMENTATION_URL="${DOCUMENTATION_URL}" BUG_REPORT_URL="${BUG_REPORT_URL}" \
	/run/context/build_scripts/tunaos-login-banner.sh

# Set by bluefin and read by desktop UIs, bootc and fastfetch to name the
# system; we set none of them, so those surfaces fell back to the upstream
# identity. IMAGE_VERSION carries the flavor as well as the build, because a
# grouper:kde and a grouper:gnome from the same commit are not interchangeable
# and "which image is this" is the question the field exists to answer.
osr_set VARIANT "${IMAGE_PRETTY_NAME} ${IMAGE_FLAVOR}"
osr_set IMAGE_ID "${IMAGE_NAME}"
osr_set IMAGE_VERSION "${IMAGE_FLAVOR}-${SHA_HEAD_SHORT:-testing}"

# LOGO names the distro icon read by GNOME About, GDM, KDE and fastfetch. It is
# the project id from tunaos.toml; the icon files of that name are installed
# below, after the variant mark, so the verify-branding.sh asset check passes.
osr_set LOGO "${TUNAOS_PROJECT_ID}"

# The UEFI boot entry `bootc install` creates is named from /etc/system-release
# (bootupd), and shim's fallback entry from the payload CSV. Both named the
# base ("AlmaLinux Kitten", "Fedora"). Rename them to NAME and fail the build
# if either label is not the variant (tunaOS#4864).
/run/context/build_scripts/efi-boot-label.sh
/run/context/build_scripts/checks/verify-efi-boot-label.sh

# Each variant wears its own Noto Emoji (the ones in .github/build-config.yml:
# marlin 🚀, yellowfin 🐠, ...), not one generic fish. system_files ships them
# all under /usr/share/tunaos/logos; install this variant's over the tunaos
# icon every consumer already points at (os-release LOGO, the GDM logo key,
# the KDE splash), so none of those paths change. Runs after system_files is
# laid down in every Containerfile, including the overlay re-copy. A variant
# with no mark keeps the 🐟 that system_files ships as tunaos.svg.
VARIANT_LOGO="/usr/share/tunaos/logos/${VARIANT_KEY}.svg"
if [[ -f "${VARIANT_LOGO}" ]]; then
	install -Dm0644 "${VARIANT_LOGO}" /usr/share/pixmaps/tunaos.svg
	install -Dm0644 "${VARIANT_LOGO}" /usr/share/icons/hicolor/scalable/apps/tunaos.svg
	echo "Variant logo: ${VARIANT_LOGO}"
else
	echo "No variant logo for ${VARIANT_KEY}; keeping the generic mark"
fi
# The same mark under the icon name os-release LOGO gives: the project id.
# The tunaos.svg paths stay, because the GDM logo key, the KDE splash and the
# installer recipe name them.
for icon_dir in /usr/share/pixmaps /usr/share/icons/hicolor/scalable/apps; do
	if [[ -f "${icon_dir}/tunaos.svg" && ! "${icon_dir}/${TUNAOS_PROJECT_ID}.svg" -ef "${icon_dir}/tunaos.svg" ]]; then
		install -Dm0644 "${icon_dir}/tunaos.svg" "${icon_dir}/${TUNAOS_PROJECT_ID}.svg"
	fi
done

# GNOME Settings > About ignores LOGO on the RPM bases: gnome-control-center
# loads paths compiled into it (EL: fedora-logo.png, system-logo-white.png;
# Fedora: *_med.png). The GNOME stage copies projectbluefin/common's Bluefin art
# over them, so yellowfin's About showed the Bluefin logo (#4103, run
# 52655278304). GTK reads the format from the bytes, so the SVG mark serves under
# the .png name. Only existing paths are replaced.
# >>> distributor logo
if [[ -f "/usr/share/tunaos/logos/${VARIANT_KEY}.svg" ]]; then
	for name in fedora-logo system-logo-white fedora_logo_med fedora_whitelogo_med; do
		if [[ -e "/usr/share/pixmaps/${name}.png" ]]; then
			install -m0644 "/usr/share/tunaos/logos/${VARIANT_KEY}.svg" "/usr/share/pixmaps/${name}.png"
		fi
	done
fi
# <<< distributor logo

# projectbluefin/common's shared layer aliases fastfetch, neofetch and
# neowofetch to ublue-fastfetch, which runs Bluefin's config, logos and colour
# theme with --config, ignoring ~/.config/fastfetch. Measured in
# ghcr.io/tuna-os/bonito (main 69f7e8a): an interactive bash ran our config
# only because zz-tunaos-fastfetch.sh sorted later. Every Containerfile copies
# that layer before this script runs, so delete the aliases and their only
# target here. Plain fastfetch then reads ~/.config/fastfetch, then /etc/xdg.
rm -f /etc/profile.d/ublue-fastfetch.sh \
	/usr/share/fish/vendor_conf.d/ublue-fastfetch.fish \
	/usr/bin/ublue-fastfetch

# ── Variant identity: TunaOS first, with a nod to the base ──────────────────
#
# build_scripts/lib/variant-identity.tsv gives each variant one accent colour
# borrowed from its base distro (Arch blue, Ubuntu orange, openSUSE green...).
# Everything below spends it: os-release ANSI_COLOR (systemd's "Welcome to
# Marlin!" at boot), the console
# login banner and fastfetch. The desktop hooks (gnome-set-branding.sh,
# kde-set-look-and-feel.sh, cosmic-set-branding.sh) read the identity file
# written here, because on most bases they run after this script and after
# the desktop's own packages, which would overwrite anything set this early.
IDENTITY_TSV="/run/context/build_scripts/lib/variant-identity.tsv"
IDENTITY_ROW=""
if [[ -f "${IDENTITY_TSV}" ]]; then
	IDENTITY_ROW="$(awk -F'\t' -v id="${VARIANT_KEY}" '$1 == id' "${IDENTITY_TSV}")"
fi
if [[ -n "${IDENTITY_ROW}" ]]; then
	IFS=$'\t' read -r _ ACCENT GNOME_ACCENT BASE_LABEL HOMAGE _ <<<"${IDENTITY_ROW}"
	ACCENT_HEX="${ACCENT#\#}"
	ACCENT_R=$((16#${ACCENT_HEX:0:2}))
	ACCENT_G=$((16#${ACCENT_HEX:2:2}))
	ACCENT_B=$((16#${ACCENT_HEX:4:2}))

	osr_set ANSI_COLOR "38;2;${ACCENT_R};${ACCENT_G};${ACCENT_B}"

	install -d /usr/share/tunaos
	cat >/usr/share/tunaos/identity.env <<EOF
# Written by build_scripts/90-image-info.sh from variant-identity.tsv.
TUNAOS_VARIANT='${VARIANT_KEY}'
TUNAOS_ACCENT='${ACCENT}'
TUNAOS_ACCENT_RGB='${ACCENT_R},${ACCENT_G},${ACCENT_B}'
TUNAOS_GNOME_ACCENT='${GNOME_ACCENT}'
TUNAOS_BASE='${BASE_LABEL}'
TUNAOS_HOMAGE='${HOMAGE}'
TUNAOS_PROJECT_NAME='${TUNAOS_PROJECT_NAME}'
EOF

	# RPM, Gentoo and overlay stages run this after desktop setup or re-copy
	# system_files, which resets tunaos-default.jpg to the generic copy.
	# Reapply the same selector: it copies the variant's anime wallpaper (or a
	# desktop override) and fails when the variant has none. The original
	# flavor retains the desktop for overlay targets whose DESKTOP_FLAVOR is
	# only "desktop" (PR #3465).
	/run/context/build_scripts/desktop/select-wallpaper.sh "${TUNAOS_IMAGE_FLAVOR:-${DESKTOP_FLAVOR:-base}}"

	# The lettermark (scripts/branding/make-lettermarks.py): the variant's
	# emoji and name. The variant is the brand, so this is what the login
	# screen and the Plasma splash show, never "TunaOS".
	LETTERMARK="/usr/share/tunaos/lettermarks/${VARIANT_KEY}.svg"
	if [[ -f "${LETTERMARK}" ]]; then
		install -m0644 "${LETTERMARK}" /usr/share/pixmaps/tunaos-lettermark.svg
		install -m0644 "${LETTERMARK%.svg}-dark.svg" /usr/share/pixmaps/tunaos-lettermark-dark.svg
		for splash in /usr/share/plasma/look-and-feel/org.tunaos*.desktop/contents/splash/images/tunaos_logo.svgz; do
			[[ -f "${splash}" ]] && gzip -9nc "${LETTERMARK}" >"${splash}"
		done
	fi

	# Only the plugin's display name is ours to specialize. Authors, URLs,
	# IDs and custom labels are data, not project-name substitution targets.
	# Accept unmodified shipped templates as well as fork-authored names.
	for meta in /usr/share/plasma/look-and-feel/org.tunaos.desktop/metadata.json \
		/usr/share/plasma/look-and-feel/org.tunaos.light.desktop/metadata.json \
		/usr/share/wallpapers/TunaOS/metadata.json; do
		[[ -f "${meta}" ]] || continue
		python3 - "${meta}" "${TUNAOS_PROJECT_NAME}" "${IMAGE_PRETTY_NAME}" <<'METADATA'
import json
from pathlib import Path
import sys

path, project, variant = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
original = path.read_text(encoding='utf-8')
metadata = json.loads(original)
plugin = metadata.get('KPlugin', {})
name = plugin.get('Name')
replacements = {base + suffix: variant + suffix
                for base in ('TunaOS', project) for suffix in ('', ' Light')}
if isinstance(name, str) and name in replacements and name != replacements[name]:
    plugin['Name'] = replacements[name]
    path.write_text(json.dumps(metadata, indent=4, ensure_ascii=False) + '\n', encoding='utf-8')
METADATA
	done

	# Console login banner. Upstream's names the upstream distro ("Ubuntu
	# 26.04 LTS \n \l", "Arch Linux \r (\l)"); \S{PRETTY_NAME} is agetty's
	# own os-release lookup, so this stays right if the name ever changes.
	ESC=$'\e'
	printf '%s\n' \
		"${ESC}[1;38;2;${ACCENT_R};${ACCENT_G};${ACCENT_B}m\\S{PRETTY_NAME}${ESC}[0m - built on ${BASE_LABEL}" \
		"\\r (\\l)" \
		"" >/etc/issue

	# fastfetch, in the spirit of Bluefin's and Bazzite's: the variant's emoji
	# as ASCII art over its name (scripts/branding/make-fastfetch-logos.py),
	# with the system grouped beside it. The art is at most 35 columns and the
	# text about 22 lines, so all of it shows in an 80x24 terminal. A longer
	# line is cut (disableLinewrap): fastfetch wraps by default since 2.65, and a
	# wrapped line runs through the art. This is one of the two places TunaOS
	# is named at all (the other is the About page); everywhere else the
	# variant is the brand. No alias points here: fastfetch finds /etc/xdg
	# itself, after the user's own config.
	BUILD_DATE="$(date -u '+%b %d %Y')"
	FF_ACCENT="38;2;${ACCENT_R};${ACCENT_G};${ACCENT_B}"
	FF_LOGO="/usr/share/tunaos/fastfetch/${VARIANT_KEY}.logo.json"
	[[ -f "${FF_LOGO}" ]] || FF_LOGO="/usr/share/tunaos/fastfetch/albacore.logo.json"
	FF_LOGO_CONFIG="$(cat "${FF_LOGO}")"
	install -d /etc/xdg/fastfetch
	cat >/etc/xdg/fastfetch/config.jsonc <<EOF
// Written by build_scripts/90-image-info.sh for ${VARIANT_KEY} (${HOMAGE}).
{
  "\$schema": "https://github.com/fastfetch-cli/fastfetch/raw/dev/doc/json_schema.json",
  "logo": ${FF_LOGO_CONFIG},
  "display": {
    "separator": "  ",
    "disableLinewrap": true,
    "color": { "keys": "${FF_ACCENT}", "title": "${FF_ACCENT}" }
  },
  "modules": [
    "title",
    { "type": "os", "key": "system  ", "format": "{pretty-name}  ·  part of ${TUNAOS_PROJECT_NAME}" },
    { "type": "custom", "key": "built on", "format": "${BASE_LABEL}" },
    { "type": "command", "key": "image   ", "text": "/usr/libexec/tunaos/fetch-image", "shell": "/bin/sh" },
    { "type": "custom", "key": "forged  ", "format": "${BUILD_DATE}" },
    { "type": "kernel", "key": "kernel  ", "format": "{release}" },
    { "type": "uptime", "key": "uptime  " },
    "break",
    { "type": "de", "key": "desktop " },
    { "type": "wm", "key": "wm      " },
    { "type": "shell", "key": "shell   " },
    { "type": "terminal", "key": "terminal" },
    { "type": "packages", "key": "packages" },
    "break",
    { "type": "host", "key": "host    " },
    { "type": "cpu", "key": "cpu     " },
    { "type": "gpu", "key": "gpu     " },
    { "type": "memory", "key": "memory  " },
    { "type": "disk", "key": "disk    ", "hideFS": "overlay" },
    { "type": "battery", "key": "battery " },
    "break",
    { "type": "colors", "symbol": "circle" }
  ]
}
EOF
	# Run fastfetch the way a user does, in each installed shell, and stop the
	# build if it does not print this config or a user config cannot win.
	install -Dm0755 /run/context/build_scripts/checks/verify-fastfetch.sh \
		/usr/libexec/tunaos/verify-fastfetch
	/usr/libexec/tunaos/verify-fastfetch
	echo "Variant identity: ${VARIANT_KEY} accent=${ACCENT} (${HOMAGE})"
else
	echo "No identity row for ${VARIANT_KEY} in variant-identity.tsv; generic look"
fi

IMAGE_NAME_VARIANT="${VARIANT_KEY}" /run/context/build_scripts/install-countme.sh

# Runtime branding contract, on every base and flavor (install-branding-contract.sh
# says why it is installed from here and not from 40-services.sh).
/run/context/build_scripts/install-branding-contract.sh

printf "::endgroup::\n"
