#!/usr/bin/env bash
# Decide whether every platform the flavor declares produced a digest: the
# "Check Platform Completeness" step (id `check_platforms`) of the `manifest`
# job in .github/workflows/reusable-build-image.yml. Moved out of the workflow
# unchanged in behaviour (tunaOS#3061, plan item 3).
#
# Required environment:
#   DIGESTS_JSON    JSON object of platform key (linux-amd64) -> digest
#   IMAGE_VARIANT   variant id, used only when PLATFORMS is empty
#   GITHUB_OUTPUT   file that receives all_platforms_built=true|false
# Optional environment:
#   PLATFORMS       comma-separated platforms the flavor declares
set -e

# Expected platforms = what this flavor actually declares. The
# build matrix resolves per-flavor platform overrides into
# inputs.platforms (gnome-asahi is arm64-only; judging it against
# the variant's amd64+arm64 list made Promote silently skip
# forever). Fall back to the variant list only if the input is
# somehow empty. PR builds force amd64 here but never promote.
DEFAULT_PLATFORMS="${PLATFORMS}"
if [ -z "$DEFAULT_PLATFORMS" ]; then
  # Use strenv() for robust environment variable access in yq
  DEFAULT_PLATFORMS=$(yq -r '.variants[] | select(.id == strenv(IMAGE_VARIANT)) | .platforms | join(",")' .github/build-config.yml)
fi
if [ -z "$DEFAULT_PLATFORMS" ]; then
  echo "Unknown variant: ${IMAGE_VARIANT}"
  DEFAULT_PLATFORMS="linux/arm64,linux/amd64"
fi

echo "Variant: ${IMAGE_VARIANT}"
echo "Default platforms for this variant: ${DEFAULT_PLATFORMS}"

# Parse expected platforms (use default platforms, not input platforms)
expected_platforms=()
IFS=',' read -r -a expected_platforms <<< "${DEFAULT_PLATFORMS}"

# Check if all expected platforms have digests
all_platforms_built="true"
for platform_original in "${expected_platforms[@]}"; do
  platform_key="${platform_original//\//-}"
  digest="$(echo "${DIGESTS_JSON}" | jq -r --arg key "${platform_key}" '.[$key]')"

  if [ "$digest" == "null" ] || [ -z "$digest" ]; then
    echo "Missing platform: ${platform_original} (key: ${platform_key})"
    all_platforms_built="false"
  else
    echo "Found platform: ${platform_original} (key: ${platform_key})"
  fi
done

echo "All default platforms built: ${all_platforms_built}"
echo "all_platforms_built=${all_platforms_built}" >> "${GITHUB_OUTPUT}"
