#!/usr/bin/env bash
# resolve-image.sh — Single entry point for all image reference lookups.
#
# Consolidates three sources of image metadata:
#   - .github/build-config.yml  (base_image per variant)
#   - image-versions.yaml       (digest pins for common/brew/zirconium)
#   - registry-map.yaml         (mirror overrides via _registry.sh)
#
# Usage:
#   ./scripts/resolve-image.sh <variant> <role>
#
# Roles:
#   base       — the OS base image for a variant (from build-config.yml)
#   common     — projectbluefin/common with pinned digest
#   brew       — ublue-os/brew with pinned digest
#   zirconium  — zirconium-dev/zirconium with pinned digest
#   utah-packages — projectbluefin/utah-packages (Hummingbird GNOME repo) with pinned digest
#   gnome50-el10-packages — tuna-os/tunaos-packages (EL10 GNOME 50 repo) with pinned digest
#   gnome50-el10-packages-aarch64 — the same repository built for aarch64
#   nvidia-driver-selinux-el10 — tuna-os/tunaos-packages (one negativo17 RPM, EL10) with pinned digest
#   nvidia-driver-selinux-fc44 — the same RPM for Fedora 44 (bonito) with pinned digest
#   wolfi-packages — tuna-os/tunaos-packages wolfi/ (wolffish apk repo) with pinned digest
#   akmods     — ublue-os akmods registry base (with mirror support)
#   akmods-nvidia-open-<stream> — kernel and NVIDIA modules with pinned digest
#
# Output: fully-qualified image reference (image@sha256:... or image:tag)

set -euo pipefail

VARIANT="${1:?Usage: resolve-image.sh <variant> <role>}"
ROLE="${2:?Usage: resolve-image.sh <variant> <role>}"
YQ="${YQ:-yq}"

# Source registry mirror support
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/_registry.sh" 2>/dev/null || true
# shellcheck source=lib/build-config.sh
source "${SCRIPT_DIR}/lib/build-config.sh"
BUILD_CONFIG="$(tunaos_build_config)"

# Drop a :tag from the last path segment only, so a registry host:port
# (localhost:5000/common) survives; the pinned digest replaces the tag.
strip_tag() {
	local ref="$1"
	if [[ "${ref##*/}" == *:* ]]; then
		ref="${ref%:*}"
	fi
	printf '%s' "${ref}"
}

case "${ROLE}" in
base)
	# Base image from build-config.yml
	$YQ -r ".variants[] | select(.id == \"${VARIANT}\") | .base_image" "$BUILD_CONFIG"
	;;
common)
	IMAGE="${COMMON_IMAGE:-ghcr.io/projectbluefin/common}"
	DIGEST=$($YQ -r '.images[] | select(.name == "common") | .digest' image-versions.yaml)
	echo "$(strip_tag "${IMAGE}")@${DIGEST}"
	;;
brew)
	IMAGE="${BREW_IMAGE:-ghcr.io/ublue-os/brew}"
	DIGEST=$($YQ -r '.images[] | select(.name == "brew") | .digest' image-versions.yaml)
	echo "$(strip_tag "${IMAGE}")@${DIGEST}"
	;;
zirconium)
	DIGEST=$($YQ -r '.images[] | select(.name == "zirconium") | .digest' image-versions.yaml)
	echo "ghcr.io/zirconium-dev/zirconium@${DIGEST}"
	;;
utah-packages)
	IMAGE="${UTAH_PACKAGES_IMAGE:-ghcr.io/projectbluefin/utah-packages}"
	DIGEST=$($YQ -r '.images[] | select(.name == "utah-packages") | .digest' image-versions.yaml)
	echo "$(strip_tag "${IMAGE}")@${DIGEST}"
	;;
gnome50-el10-packages | gnome50-el10-packages-aarch64)
	IMAGE="${GNOME50_EL10_PACKAGES_IMAGE:-ghcr.io/tuna-os/tunaos-packages}"
	# ROLE is one of the two literals matched above, so it is safe to expand here.
	DIGEST=$($YQ -r ".images[] | select(.name == \"${ROLE}\") | .digest // \"\"" image-versions.yaml)
	[[ "$DIGEST" == sha256:* ]] || {
		echo "ERROR: ${ROLE} is not pinned in image-versions.yaml" >&2
		exit 1
	}
	echo "$(strip_tag "${IMAGE}")@${DIGEST}"
	;;
nvidia-driver-selinux-el10 | nvidia-driver-selinux-fc44)
	IMAGE="${NVIDIA_DRIVER_SELINUX_IMAGE:-ghcr.io/tuna-os/tunaos-packages}"
	# ROLE is one of the two literals matched above, so it is safe to expand here.
	DIGEST=$($YQ -r ".images[] | select(.name == \"${ROLE}\") | .digest // \"\"" image-versions.yaml)
	[[ "$DIGEST" == sha256:* ]] || {
		echo "ERROR: ${ROLE} is not pinned in image-versions.yaml" >&2
		exit 1
	}
	echo "$(strip_tag "${IMAGE}")@${DIGEST}"
	;;
wolfi-packages)
	# tunaos-packages wolfi/ (tunaOS#5346). A missing digest means it is unpinned:
	# fail instead of printing "image@" or "image@null".
	IMAGE="${WOLFI_PACKAGES_IMAGE:-ghcr.io/tuna-os/tunaos-packages}"
	DIGEST=$($YQ -r '.images[] | select(.name == "wolfi-packages") | .digest // ""' image-versions.yaml)
	[[ "$DIGEST" == sha256:* ]] || {
		echo "ERROR: wolfi-packages is not pinned in image-versions.yaml" >&2
		exit 1
	}
	echo "$(strip_tag "${IMAGE}")@${DIGEST}"
	;;
akmods)
	AKMODS_ORG=$($YQ -r ".variants[] | select(.id == \"${VARIANT}\") | .akmods // \"ublue-os\"" "$BUILD_CONFIG")
	registry_ref akmods 2>/dev/null || echo "ghcr.io/${AKMODS_ORG}"
	;;
akmods-nvidia-open-*)
	# The *-nvidia kernel is installed without an RPM signature check, so a
	# stream without a digest fails here (tunaOS#4697).
	REF="$(registry_ref "${ROLE}")" && [[ "${REF}" == *@sha256:* ]] || {
		echo "ERROR: ${ROLE} has no digest in registry-map.yaml" >&2
		exit 1
	}
	echo "${REF}"
	;;
*)
	echo "ERROR: unknown role '${ROLE}'. Valid: base, common, brew, zirconium, utah-packages, gnome50-el10-packages, gnome50-el10-packages-aarch64, nvidia-driver-selinux-el10, nvidia-driver-selinux-fc44, wolfi-packages, akmods, akmods-nvidia-open-<stream>" >&2
	exit 1
	;;
esac
