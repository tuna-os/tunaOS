#!/usr/bin/env bash
# Decide whether every platform a flavor declares published a digest.
#
# Moved from the `Check Platform Completeness` step of the manifest job in
# .github/workflows/reusable-build-image.yml (#3061). Behaviour is unchanged.
# tests/bats/test_manifest_platforms.bats runs this file against fixture
# digest maps and pins that the step calls it.
#
# Required environment:
#   DIGESTS_JSON   {"<os>-<arch>[-<variant>]": "sha256:...", ...} from Load Outputs
#   PLATFORMS      comma-separated platforms this flavor declares (inputs.platforms)
#   IMAGE_VARIANT  variant id, used only when PLATFORMS is empty
#   GITHUB_OUTPUT  file that receives all_platforms_built=true|false
# Optional:
#   BUILD_CONFIG   generated build config (default .github/build-config.yml)
#
# A missing platform is not an error here: the manifest is still assembled
# from the platforms that did publish, and Promote reads
# all_platforms_built=false to keep the bare :<flavor> tag at its last good
# version (tuna-os/tunaOS#1729).
set -euo pipefail

: "${DIGESTS_JSON:?}" "${GITHUB_OUTPUT:?}"
BUILD_CONFIG="${BUILD_CONFIG:-.github/build-config.yml}"

# Expected platforms = what this flavor actually declares. The build matrix
# resolves per-flavor platform overrides into inputs.platforms (gnome-asahi is
# arm64-only; judging it against the variant's amd64+arm64 list made Promote
# silently skip forever). Fall back to the variant list only if the input is
# somehow empty. PR builds force amd64 here but never promote.
DEFAULT_PLATFORMS="${PLATFORMS:-}"
if [ -z "$DEFAULT_PLATFORMS" ]; then
	# Use strenv() for robust environment variable access in yq
	DEFAULT_PLATFORMS=$(IMAGE_VARIANT="${IMAGE_VARIANT:-}" yq -r '.variants[] | select(.id == strenv(IMAGE_VARIANT)) | .platforms | join(",")' "$BUILD_CONFIG")
fi
if [ -z "$DEFAULT_PLATFORMS" ]; then
	echo "Unknown variant: ${IMAGE_VARIANT:-}"
	DEFAULT_PLATFORMS="linux/arm64,linux/amd64"
fi

echo "Variant: ${IMAGE_VARIANT:-}"
echo "Default platforms for this variant: ${DEFAULT_PLATFORMS}"

expected_platforms=()
IFS=',' read -r -a expected_platforms <<<"${DEFAULT_PLATFORMS}"

all_platforms_built="true"
for platform_original in "${expected_platforms[@]}"; do
	platform_key="${platform_original//\//-}"
	digest="$(jq -r --arg key "${platform_key}" '.[$key]' <<<"${DIGESTS_JSON}")"

	if [ "$digest" == "null" ] || [ -z "$digest" ]; then
		echo "Missing platform: ${platform_original} (key: ${platform_key})"
		all_platforms_built="false"
	else
		echo "Found platform: ${platform_original} (key: ${platform_key})"
	fi
done

echo "All default platforms built: ${all_platforms_built}"
echo "all_platforms_built=${all_platforms_built}" >>"${GITHUB_OUTPUT}"
