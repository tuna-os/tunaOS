#!/usr/bin/env bash
# Add each published platform image to the local manifest list and annotate
# the index with the OCI labels.
#
# Moved from the `Populate Manifest` step of the manifest job in
# .github/workflows/reusable-build-image.yml (#3061). Behaviour is unchanged.
# tests/test_manifest_platform_variant.py and
# tests/bats/test_manifest_platforms.bats run this file against a stub podman.
#
# Required environment:
#   MANIFEST        local manifest list (from `podman manifest create`)
#   IMAGE_REGISTRY  registry that holds the per-platform images
#   IMAGE_NAME      image name
#   DIGESTS_JSON    {"<os>-<arch>[-<variant>]": "sha256:...", ...} from Load Outputs
#   PLATFORMS       comma-separated platforms this flavor declares
#   LABELS          newline-separated key=value index annotations
set -euo pipefail

: "${MANIFEST:?}" "${IMAGE_REGISTRY:?}" "${IMAGE_NAME:?}" "${DIGESTS_JSON:?}" "${PLATFORMS:?}"

platforms=()
IFS=',' read -r -a platforms <<<"${PLATFORMS}"

for platform_original in "${platforms[@]}"; do
	platform_key_for_lookup="${platform_original//\//-}"

	digest="$(jq -r --arg key "${platform_key_for_lookup}" '.[$key]' <<<"${DIGESTS_JSON}")"

	# A platform with no digest means that leg failed. Skip it rather than
	# aborting: the manifest is still useful to every stage that builds on the
	# platforms that DID publish, and the bare tag is withheld anyway because
	# scripts/check-platform-completeness.sh has already set
	# all_platforms_built=false (tuna-os/tunaOS#1729).
	if [ "$digest" == "null" ] || [ -z "$digest" ]; then
		echo "::warning::No digest for platform ${platform_original} (key: ${platform_key_for_lookup}); omitting it from the manifest. The bare tag will not be promoted."
		continue
	fi

	# os/arch[/variant] -> OCI platform fields, parsed as
	# scripts/lib/platform-digest.sh does. linux/amd64/v2 must land as
	# architecture amd64 + variant v2: passing "amd64/v2" as --arch published
	# an architecture no spec-following client can match, and the v2 image
	# config carries no variant for podman to copy.
	IFS=/ read -r platform_os platform_arch platform_variant <<<"${platform_original}"
	platform_flags=(--os "${platform_os}" --arch "${platform_arch}")
	[[ -z "${platform_variant}" ]] || platform_flags+=(--variant "${platform_variant}")
	podman manifest add "${MANIFEST}" "docker://${IMAGE_REGISTRY}/${IMAGE_NAME}@${digest}" "${platform_flags[@]}"
done

# Apply the labels to the manifest (separated by newlines)
while IFS= read -r label; do
	echo "Applying label ${label} to manifest"
	podman manifest annotate --index --annotation "$label" "${MANIFEST}"
done <<<"${LABELS:-}"
