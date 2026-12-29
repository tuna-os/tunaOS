#!/usr/bin/env bash
# Push the multi-arch manifest under each -candidate tag and output the digest
# the registry serves for it: the "Push Manifest" step of the `manifest` job in
# .github/workflows/reusable-build-image.yml. Moved out of the workflow
# unchanged in behaviour (tunaOS#3061).
#
# Required environment:
#   MANIFEST        local manifest name created by `Create Manifest`
#   TAGS            newline-separated tags, without the -candidate suffix
#   IMAGE_REGISTRY  registry and owner, e.g. ghcr.io/tuna-os
#   IMAGE_NAME      image repository
#   DEFAULT_TAG     flavor tag whose -candidate digest is read back (job env)
#   GITHUB_OUTPUT   receives DIGEST and IMAGE
set -euo pipefail

# Push every tag under a -candidate suffix (RFC 018). The testing ring
# (:<flavor>-testing) and the bare tags users pull are only written
# by the promote job after the gates pass — a broken image can land
# in GHCR as :<flavor>-candidate but never as :<flavor>-testing or
# :<flavor>.
while IFS= read -r tag; do
	# GHCR does not support multi-range blob requests (returns 501),
	# which makes zstd:chunked pulls hard-fail on podman versions
	# that lack a fallback path (tuna-os/tunaos#579).
	podman manifest push --all=false --digestfile=/tmp/digestfile \
		--compression-format=zstd \
		--compression-level=3 \
		--force-compression \
		"$MANIFEST" "$IMAGE_REGISTRY/$IMAGE_NAME:${tag}-candidate"
done <<<"$TAGS"

# Output the digest GHCR serves for the -candidate tag pushed above:
# that is the index the gates test and Promote copies. Read the
# pushed tag, never :<tag>-testing -- only Promote writes the testing
# ring, so before Promote it still names the PREVIOUS promotion.
# Build Marlin run 44720498099 (tuna, 2026-11-20) read -testing back
# as sha256:f99f966b..., yesterday's index, and Sign re-signed it
# while the candidate it had just pushed, sha256:cc3ed762..., was
# left unsigned (tunaOS#4831). The digest the bare tag ends up with
# differs again (skopeo copy --all adds annotations); Promote signs
# that one itself.
#
# Hash the raw index (--raw + manifest-digest), not `inspect
# --format '{{.Digest}}'`: without --raw skopeo first picks the
# instance for the runner's platform, and an index with no
# linux/amd64 entry has none, so every arm64-only flavor failed here
# ("no image found in image index for architecture amd64";
# bonito:gnome-x13s, Build Bonito run 44786342148).
DIGEST=""
served_index="$(mktemp)"
for attempt in 1 2 3; do
	skopeo inspect --raw \
		"docker://${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}-candidate" >"$served_index" 2>/dev/null &&
		DIGEST="$(skopeo manifest-digest "$served_index")" &&
		[[ "$DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]] && break
	DIGEST=""
	[ "$attempt" -lt 3 ] && sleep $((attempt * 5))
done
[[ "$DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]] || {
	echo "::error::could not resolve the pushed ${DEFAULT_TAG}-candidate digest from ${IMAGE_REGISTRY}; refusing to output the local digestfile digest, which Sign would sign instead of the published bytes."
	exit 1
}
if [ "$(cat /tmp/digestfile)" != "$DIGEST" ]; then
	echo "::warning::served ${DEFAULT_TAG}-candidate digest $DIGEST differs from local digestfile digest $(cat /tmp/digestfile); signing the served bytes."
fi
echo "DIGEST=$DIGEST" >>"$GITHUB_OUTPUT"
echo "IMAGE=$IMAGE_REGISTRY/$IMAGE_NAME" >>"$GITHUB_OUTPUT"
