#!/usr/bin/env bash
# Add each published platform to the multi-arch manifest and annotate it: the
# "Populate Manifest" step of the `manifest` job in
# .github/workflows/reusable-build-image.yml. Moved out of the workflow
# unchanged in behaviour (tunaOS#3061, plan item 3).
#
# Required environment:
#   MANIFEST        local manifest name created by `Create Manifest`
#   DIGESTS_JSON    JSON object of platform key (linux-amd64) -> digest
#   PLATFORMS       comma-separated platforms, e.g. linux/amd64,linux/arm64
#   IMAGE_REGISTRY  registry and owner, e.g. ghcr.io/tuna-os
#   IMAGE_NAME      image repository
# Optional environment:
#   LABELS          newline-separated annotations for the index
set -e # Ensure script exits on error

# Turn the comma separated inputs.platforms string into a list
platforms=()
# PLATFORMS is the step's input env var, not a misspelling of `platforms`.
# shellcheck disable=SC2153
IFS=',' read -r -a platforms <<<"${PLATFORMS}"

for platform_original in "${platforms[@]}"; do
	platform_key_for_lookup="${platform_original//\//-}"

	digest="$(echo "${DIGESTS_JSON}" | jq -r --arg key "${platform_key_for_lookup}" '.[$key]')"

	# A platform with no digest means that leg failed. Skip it rather
	# than aborting: the manifest is still useful to every stage that
	# builds on the platforms that DID publish, and the bare tag is
	# withheld anyway because `Check Platform Completeness` has already
	# set all_platforms_built=false (tuna-os/tunaOS#1729).
	if [ "$digest" == "null" ] || [ -z "$digest" ]; then
		echo "::warning::No digest for platform ${platform_original} (key: ${platform_key_for_lookup}); omitting it from the manifest. The bare tag will not be promoted."
		continue
	fi

	# os/arch[/variant] -> OCI platform fields, parsed as
	# scripts/lib/platform-digest.sh does. linux/amd64/v2 must land as
	# architecture amd64 + variant v2: passing "amd64/v2" as --arch
	# published an architecture no spec-following client can match,
	# and the v2 image config carries no variant for podman to copy.
	IFS=/ read -r platform_os platform_arch platform_variant <<<"${platform_original}"
	platform_flags=(--os "${platform_os}" --arch "${platform_arch}")
	[[ -z "${platform_variant}" ]] || platform_flags+=(--variant "${platform_variant}")
	podman manifest add "${MANIFEST}" "docker://${IMAGE_REGISTRY}/${IMAGE_NAME}@${digest}" "${platform_flags[@]}"
done

# Apply the labels to the manifest (separated by newlines)
while IFS= read -r label; do
	echo "Applying label ${label} to manifest"
	podman manifest annotate --index --annotation "$label" "${MANIFEST}"
done <<<"${LABELS}"
