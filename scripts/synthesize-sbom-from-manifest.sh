#!/usr/bin/env bash
# Synthesize an SPDX SBOM from the published package manifest when Syft did
# not complete: the "Synthesize SBOM from the package manifest" step
# (`id: sbom_fallback`) of `build_push` in
# .github/workflows/reusable-build-image.yml (tunaOS#3061).
#
# Required environment:
#   IMAGE_REGISTRY  registry host for the image
#   IMAGE_NAME      image name
#   DEFAULT_TAG     tag prefix
#   SAFE_PLATFORM   platform suffix, e.g. linux-amd64
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}-${SAFE_PLATFORM}"
OUT="sbom-${IMAGE_NAME}-${DEFAULT_TAG}-${SAFE_PLATFORM}.spdx.json"
MANIFEST="packages-${IMAGE_NAME}-${DEFAULT_TAG}-${SAFE_PLATFORM}.txt"

# `Publish package manifest` is itself continue-on-error, and an
# image with no package database publishes only a marker. Either
# way there is nothing to fall back to, and saying so beats
# emitting a document that claims the image is empty.
if [ ! -s "$MANIFEST" ]; then
	echo "::warning::no package manifest for ${IMAGE} -- cannot synthesize an SBOM"
	exit 1
fi

# The document names its organization and namespace from tunaos.toml
# [project] (name, website), through the generated identity adapter.
# shellcheck source=build_scripts/lib/identity.env
source "${ROOT}/build_scripts/lib/identity.env"
python3 "${ROOT}/scripts/packages_to_spdx.py" \
	--manifest "$MANIFEST" --output "$OUT" --image "$IMAGE" \
	--organization "${TUNAOS_PROJECT_NAME}" \
	--namespace-base "${TUNAOS_WEBSITE}/spdxdocs"

# Same two checks the scan path is held to: a consumer cannot tell
# which path produced the file, so neither can ship a weaker one.
jq -e '.spdxVersion | startswith("SPDX-")' "$OUT" >/dev/null
jq -e '(.packages // []) | length > 0' "$OUT" >/dev/null

echo "::notice::SBOM for ${IMAGE} derived from the package manifest ($(jq '.packages | length' "$OUT") packages); syft did not complete."
