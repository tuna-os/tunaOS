#!/usr/bin/env bash
# Verify the exact bootc toolchain artifact an apt image build will pull.
#
# Containerfile.debian and Containerfile.ubuntu install bootc from the
# ghcr.io/tuna-os/bootc-toolchain-<base>:<version>-<arch> OCI artifacts that
# build-toolchain.yml publishes. A pin bump reaches image builds as soon as
# it merges; the toolchain artifact reaches GHCR only when that workflow has
# built it. PR image jobs therefore used to fail deep inside `oras pull` with
#
#   failed to resolve v1.16.11-amd64: ...: not found
#
# after burning build minutes, and the message named neither the pin nor the
# workflow that publishes it (tunaOS#4843, PR #4990).
#
# This check runs in seconds, before the build, and names both. It reads the
# same per-family pin build-image-inner.sh passes as BOOTC_VERSION, so the
# tag cannot drift from the one the Containerfile pulls.
#
# Usage: check-bootc-toolchain.sh <containerfile> <platform>
# Exits non-zero when the artifact is missing or cannot be resolved.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
VERSIONS_FILE="${TUNAOS_IMAGE_VERSIONS:-${ROOT}/image-versions.yaml}"
YQ="${YQ:-yq}"
REGISTRY="${TUNAOS_TOOLCHAIN_REGISTRY:-ghcr.io/tuna-os}"

containerfile="${1:?usage: check-bootc-toolchain.sh <Containerfile.debian|Containerfile.ubuntu> <linux/arch>}"
platform="${2:?usage: check-bootc-toolchain.sh <containerfile> <linux/arch>}"

case "${containerfile}" in
Containerfile.debian)
	# Containerfile.debian chooses its toolchain from the BASE_IMAGE it gets.
	# Trixie carries the source libostree; sid uses the packaged one.
	case "${BASE_IMAGE:?BASE_IMAGE is required to select the Debian toolchain}" in
	*sid*) toolchain_base=sid ;;
	*) toolchain_base=trixie ;;
	esac
	;;
Containerfile.ubuntu)
	# Containerfile.ubuntu always consumes the sid toolchain.
	toolchain_base=sid
	;;
*)
	echo "check-bootc-toolchain: ${containerfile} does not pull the bootc toolchain" >&2
	exit 0
	;;
esac

arch="${platform#linux/}"
case "${arch}" in
amd64 | arm64) ;;
*) echo "check-bootc-toolchain: unsupported platform ${platform}" >&2; exit 2 ;;
esac

if ! command -v "${YQ}" >/dev/null 2>&1; then
	echo "::error::yq executable not found ('${YQ}'); cannot resolve the bootc toolchain pin" >&2
	exit 1
fi
version="$("${YQ}" -r '.downloads.bootc_apt // ""' "${VERSIONS_FILE}")"
if [[ -z "${version}" || "${version}" == "null" ]]; then
	echo "::error::.downloads.bootc_apt is missing from ${VERSIONS_FILE}" >&2
	exit 1
fi

registry_host="${REGISTRY%%/*}"
repo_path="${REGISTRY#*/}/bootc-toolchain-${toolchain_base}"
repo="${REGISTRY}/bootc-toolchain-${toolchain_base}"
ref="${repo}:${version}-${arch}"

# Ask the registry for an anonymous pull token. A public package needs one;
# a private or deleted package fails here with a non-zero exit and a clear
# message rather than an opaque `oras pull` later.
token=""
if [[ "${REGISTRY}" == ghcr.io/* ]]; then
	token="$(curl -fsSL --max-time 20 \
		"https://ghcr.io/token?scope=repository:${repo_path}:pull" 2>/dev/null |
		python3 -c 'import json,sys; print(json.load(sys.stdin).get("token",""))' 2>/dev/null || true)"
fi
headers=()
if [[ -n "${token}" ]]; then
	headers=(-H "Authorization: Bearer ${token}")
fi
code="$(curl -fsSL -o /dev/null -w '%{http_code}' --max-time 30 \
	"${headers[@]}" \
	-H 'Accept: application/vnd.oci.image.manifest.v1+json,application/vnd.oci.image.index.v1+json,application/vnd.docker.distribution.manifest.v2+json,application/vnd.docker.distribution.manifest.list.v2+json' \
	"https://${registry_host}/v2/${repo_path}/manifests/${version}-${arch}" 2>/dev/null)" || true
[[ "${code}" =~ ^[0-9]{3}$ ]] || code=000

if [[ "${code}" == "200" ]]; then
	echo "ok    ${code}  ${ref}"
	exit 0
fi

echo "FAIL  ${code}  ${ref}" >&2
if [[ "${code}" == 404 ]]; then
	echo "::error::bootc toolchain artifact is not published: ${ref} (HTTP ${code}). build-toolchain.yml must build and push it before apt image builds can consume .downloads.bootc_apt=${version}. Run build-toolchain on main after merging the pin, or from a ref the workflow is allowed to publish, then re-run this job." >&2
else
	echo "::error::could not resolve bootc toolchain artifact ${ref} (HTTP ${code}). If the tag is missing, build-toolchain.yml must publish it before apt images can consume .downloads.bootc_apt=${version}; otherwise this is a registry/network failure." >&2
fi
exit 1
