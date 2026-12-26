#!/usr/bin/env bash
# Promote the verified -candidate index of a variant: the "Pull Image and
# Apply Tags" step of the Promote job (`tag-image`) in
# .github/workflows/reusable-build-image.yml. Moved out of the workflow
# unchanged in behaviour (tunaOS#3061, plan item 2) so that
# tests/bats/test_promote_tags.bats and the pytest files that cover Promote
# run the code CI runs.
#
# Required environment:
#   IMAGE_REGISTRY      registry and owner, e.g. ghcr.io/tuna-os
#   IMAGE_NAME          image repository
#   DEFAULT_TAG         flavor tag
#   IMAGE_ALIASES       comma-separated alias repositories (may be empty)
#   INPUT_PLATFORMS     comma-separated platforms, e.g. linux/amd64,linux/arm64
#   ALL_PLATFORMS_BUILT "true" when every default platform built
#   CANDIDATE_DIGEST    sha256 index digest of the -candidate this run pushed
#   MAX_RETRIES         attempts per registry call
#   GITHUB_OUTPUT       file that receives the step outputs
#
# Outputs (GITHUB_OUTPUT): testing_promoted, testing_index_digest, promoted,
# index_digest, published_refs, tag.
set -ex
# Promote the verified -candidate manifest to the testing ring
# (:<flavor>-testing) and the dated soak/rollback tags. This is the
# ONLY place :<flavor>-testing and the dated tags are written.
#
# RFC 018 phase 3: the bare tags (:<flavor>, :<flavor>-<arch> and
# <alias>:<flavor>) are the stable ring. promote-stable.yml moves
# them to a dated tag once it has soaked. Promote writes them only
# to bootstrap a cell whose bare :<flavor> tag does not exist yet,
# so a new cell can be installed before its first soak ends.
[[ "${CANDIDATE_DIGEST}" =~ ^sha256:[0-9a-f]{64}$ ]] || {
	echo "::error::the Manifest job gave no index digest; refusing to promote a tag."
	exit 1
}
SOURCE_IMAGE="${IMAGE_REGISTRY}/${IMAGE_NAME}@${CANDIDATE_DIGEST}"

DATE_TAG="$(date +%Y%m%d)"

# Every promotion below is a blob-for-blob re-upload to GHCR, and
# GHCR drops upload sessions under load: run 31891742138 (gurnard)
# failed the whole Promote job on
#   writing blob: uploading layer to https://ghcr.io/v2/tuna-os/elementary/
#   blobs/upload/2.fbd191d4-...: blob upload unknown
# on the *sixth* copy, after five had already succeeded. Under
# `set -e` that leaves the flavor half-promoted -- the canonical
# tags written, one alias missing -- and the run red for a fault
# that clears on the next attempt.
#
# The rest of this workflow already retries the two other network
# legs (base pull, GHCR push); the promotion copies were the one
# bare path left. skopeo copy to the same destination is idempotent,
# so a retry after a partial upload is safe: blobs that landed are
# skipped by digest and only the failed one is re-sent.
# Every copy records the index digest it wrote in ${PUBLISHED_DIR}:
# copy --all rewrites the index (see "Sign the promoted index"), so
# the signing step signs each recorded <repo>@<digest>, never the
# -candidate digest. A fresh directory, not a mktemp file: Ubuntu
# 24.04 sets fs.protected_regular=2, so root (sudo skopeo) may not
# open a runner-owned file in sticky /tmp, fails "Failed to write
# digest ... permission denied" after the tag is already written,
# and copy_retry fails Promote.
PUBLISHED_DIR="$(mktemp -d)"
COPIES=0
COPIED_DIGEST=""
copy_retry() {
	local dest="$1" i digestfile
	COPIES=$((COPIES + 1))
	digestfile="${PUBLISHED_DIR}/${COPIES}.digest"
	for i in $(seq "${MAX_RETRIES}"); do
		if sudo skopeo copy --all --digestfile "${digestfile}" "docker://${SOURCE_IMAGE}" "docker://${dest}"; then
			COPIED_DIGEST="$(sudo cat "${digestfile}")"
			if [[ ! "${COPIED_DIGEST}" =~ ^sha256:[0-9a-f]{64}$ ]]; then
				echo "::error::promotion copy to ${dest} recorded no index digest."
				return 1
			fi
			echo "${dest%:*}@${COPIED_DIGEST}" >>"${PUBLISHED_DIR}/refs"
			return 0
		fi
		if [ "$i" -lt "${MAX_RETRIES}" ]; then
			echo "::warning::promotion copy to ${dest} failed (attempt ${i}/${MAX_RETRIES}); retrying in $((i * 15))s..."
			sleep $((i * 15))
		fi
	done
	echo "::error::promotion copy to ${dest} failed after ${MAX_RETRIES} attempts."
	return 1
}

# Exit 0 when the bare tag is absent from the registry, 1 when it
# exists. A read that keeps failing for any other reason also
# returns 1: an unreadable stable tag is never overwritten.
bare_tag_missing() {
	local ref="$1" i err
	for i in $(seq "${MAX_RETRIES}"); do
		if err="$(sudo skopeo inspect --raw "docker://${ref}" 2>&1 >/dev/null)"; then
			return 1
		fi
		if grep -qiE 'manifest unknown|not found' <<<"${err}"; then
			return 0
		fi
		if [ "$i" -lt "${MAX_RETRIES}" ]; then
			sleep $((i * 15))
		fi
	done
	echo "::warning::cannot read ${ref} after ${MAX_RETRIES} attempts; the stable tags are not bootstrapped."
	return 1
}

if [ "${ALL_PLATFORMS_BUILT}" = "true" ]; then
	echo "All default platforms built and boot gate passed - promoting to :testing"

	BOOTSTRAP=false
	if bare_tag_missing "${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}"; then
		BOOTSTRAP=true
		echo "::notice::${IMAGE_NAME}:${DEFAULT_TAG} does not exist yet; bootstrapping the stable tags with this image (RFC 018)."
	fi

	# Testing ring + flavor-date: the date records when this digest
	# entered :testing and is the stable-promotion soak clock.
	copy_retry "${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}-testing"
	echo "testing_index_digest=${COPIED_DIGEST}" >>"$GITHUB_OUTPUT"
	echo "testing_promoted=true" >>"$GITHUB_OUTPUT"
	copy_retry "${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}-${DATE_TAG}"
	if [ "${BOOTSTRAP}" = "true" ]; then
		# The digest it recorded is the index the live overlay must
		# bind to; the tag itself can move again before anyone reads it.
		copy_retry "${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}"
		echo "index_digest=${COPIED_DIGEST}" >>"$GITHUB_OUTPUT"
		echo "promoted=true" >>"$GITHUB_OUTPUT"
	fi

	# Tag each platform with flavor-arch and flavor-arch-date
	IFS=',' read -r -a PLATFORMS <<<"${INPUT_PLATFORMS}"
	for platform in "${PLATFORMS[@]}"; do
		arch="${platform#linux/}"
		arch="${arch//\//-}"
		copy_retry "${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}-${arch}-${DATE_TAG}"
		if [ "${BOOTSTRAP}" = "true" ]; then
			copy_retry "${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}-${arch}"
		fi
	done

	# Friendly aliases: the same digest under a name users can guess
	# without knowing the fish names (grouper -> ubuntu, and so on).
	# Deliberately inside the ALL_PLATFORMS_BUILT branch and after the
	# canonical tags: an alias must never be the reason an unverified
	# image looks published, and must never be the only tag written.
	if [ -n "${IMAGE_ALIASES}" ]; then
		IFS=',' read -r -a ALIASES <<<"${IMAGE_ALIASES}"
		for alias_name in "${ALIASES[@]}"; do
			alias_name="$(echo "${alias_name}" | tr -d '[:space:]')"
			[ -n "${alias_name}" ] || continue
			echo "Publishing alias ${alias_name}:${DEFAULT_TAG}-${DATE_TAG}"
			copy_retry "${IMAGE_REGISTRY}/${alias_name}:${DEFAULT_TAG}-${DATE_TAG}"
			if [ "${BOOTSTRAP}" = "true" ]; then
				copy_retry "${IMAGE_REGISTRY}/${alias_name}:${DEFAULT_TAG}"
			fi
		done
	fi

	# One line per distinct <repo>@<digest> any copy above wrote.
	{
		echo "published_refs<<PUBLISHED_REFS_EOF"
		sort -u "${PUBLISHED_DIR}/refs"
		echo "PUBLISHED_REFS_EOF"
	} >>"$GITHUB_OUTPUT"
	echo "tag=${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}" >>"$GITHUB_OUTPUT"
else
	echo "Not all default platforms built - nothing promoted to :testing"
	echo "tag=${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}" >>"$GITHUB_OUTPUT"
fi
