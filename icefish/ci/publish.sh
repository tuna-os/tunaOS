#!/usr/bin/env bash
# Publish the built Icefish image (./image) as IMAGE:FLAVOR. Installed
# machines follow that tag and refuse an image without the key signature
# (#5491), so it moves last: push the dated tag, sign and verify its digest,
# then copy that digest to IMAGE:FLAVOR. A failure leaves the previous image
# under IMAGE:FLAVOR.
#
# An SPDX SBOM of the image is then attested to the digest (keyless). It is
# best-effort: the image is already signed and published, so a failure there
# is a warning and not a failed publish.
#
# Usage: publish.sh IMAGE FLAVOR
# Env: what sign-key.sh reads, and what keyless cosign needs. skopeo and
# cosign are taken from PATH or from exported shell functions, and must be
# logged in to the registry already. syft is SYFT_CMD, else syft from PATH or
# from an exported function; the SBOM trim needs jq.
set -euo pipefail

image=${1:?usage: publish.sh IMAGE FLAVOR}
flavor=${2:?usage: publish.sh IMAGE FLAVOR}
here=$(dirname "$0")
# shellcheck source=.github/scripts/cosign-retry.sh
source "$here/../../.github/scripts/cosign-retry.sh"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
dated="${image}:${flavor}-$(date -u +%Y%m%d)"

# A package that another repository created (ghcr.io/<owner>/icefish came
# from tuna-os/icefish) refuses this repository's token until its settings
# grant this repository write access: "denied: permission_denied:
# write_package" (run 47042401351). Say so.
if ! skopeo copy --digestfile "$tmp/digest" oci:image:latest "docker://${dated}" 2>"$tmp/push.err"; then
	cat "$tmp/push.err" >&2
	if grep -q write_package "$tmp/push.err"; then
		echo "::error::${image} does not let ${GITHUB_REPOSITORY:-this repository} write." \
			"In the package settings, Manage Actions access: add ${GITHUB_REPOSITORY:-it} with the Write role."
	fi
	exit 1
fi
digest=$(cat "$tmp/digest")

cosign_retry cosign sign --yes "${image}@${digest}"
bash "$here/sign-key.sh" "${image}@${digest}"

skopeo copy --preserve-digests --digestfile "$tmp/promoted" \
	"docker://${image}@${digest}" "docker://${image}:${flavor}"
promoted=$(cat "$tmp/promoted")
if [ "$promoted" != "$digest" ]; then
	echo "::error::${image}:${flavor} is ${promoted}, not the signed ${digest}."
	exit 1
fi
echo "${image}:${flavor} ${dated##*-} ${digest}" >>"${GITHUB_STEP_SUMMARY:-/dev/null}"

# Every command is checked here: under `set -e` an unchecked one would fail a
# publish that has already happened.
attest_sbom() {
	"${SYFT_CMD:-syft}" scan oci-dir:image -o "spdx-json=$tmp/sbom.spdx.json" || return 1
	bash "$here/../../.github/scripts/sbom-for-rekor.sh" \
		"$tmp/sbom.spdx.json" "$tmp/sbom.rekor.spdx.json" || return 1
	# The 10 minutes that attest-sbom.yml gives an attestation, not 40.
	SIGN_DEADLINE_MINUTES=10 cosign_retry cosign attest --yes --type spdxjson \
		--predicate "$tmp/sbom.rekor.spdx.json" "${image}@${digest}" || return 1
}
if ! attest_sbom; then
	echo "::warning::${image}@${digest} is published and signed, but has no SBOM attestation."
fi
