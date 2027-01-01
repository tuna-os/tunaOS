#!/usr/bin/env bash
# Promote the verified -candidate index of a variant, for the Promote job
# (`tag-image`) in .github/workflows/reusable-build-image.yml. Moved out of the
# workflow (tunaOS#3061, plan item 2) so that tests/bats/test_promote_tags.bats
# and the pytest files that cover Promote run the code CI runs.
#
# No consumer tag moves before its signature exists (#4695), so the job runs
# this script twice, with "Sign the promoted index" in between:
#
#   promote-tags.sh stage  copies the candidate to <flavor>-signing, a tag no
#                          device follows, in the image and alias repositories.
#   promote-tags.sh        ("Pull Image and Apply Tags") copies each signed
#                          <repo>@<digest> to the consumer tags, digest kept.
#
# Required environment:
#   IMAGE_REGISTRY      registry and owner, e.g. ghcr.io/tuna-os
#   IMAGE_NAME          image repository
#   DEFAULT_TAG         flavor tag
#   IMAGE_ALIASES       comma-separated alias repositories (may be empty)
#   INPUT_PLATFORMS     comma-separated platforms, e.g. linux/amd64,linux/arm64
#   ALL_PLATFORMS_BUILT "true" when every default platform built
#   CANDIDATE_DIGEST    sha256 index digest of the -candidate this run pushed
#   STAGED_REFS         (second run) published_refs of the stage run
#   MAX_RETRIES         attempts per registry call
#   GITHUB_OUTPUT       file that receives the step outputs
#
# Outputs (GITHUB_OUTPUT): stage writes published_refs (the references to
# sign). The second run writes testing_promoted, testing_index_digest,
# promoted, index_digest, published_refs, tag.
set -ex
PHASE="${1:-publish}"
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
# the signing step signs each <repo>@<digest> the staging copies recorded,
# never the -candidate digest, and the consumer copies keep that digest
# (--preserve-digests). A fresh directory, not a mktemp file: Ubuntu
# 24.04 sets fs.protected_regular=2, so root (sudo skopeo) may not
# open a runner-owned file in sticky /tmp, fails "Failed to write
# digest ... permission denied" after the tag is already written,
# and copy_retry fails Promote.
PUBLISHED_DIR="$(mktemp -d)"
COPIES=0
COPIED_DIGEST=""
# copy_retry <dest> [<signed repo>@<digest>]: without a second argument the
# source is the candidate.
copy_retry() {
	local dest="$1" signed="${2:-}" i digestfile
	local source="${signed:-${SOURCE_IMAGE}}" preserve=()
	[[ -z "${signed}" ]] || preserve=(--preserve-digests)
	COPIES=$((COPIES + 1))
	digestfile="${PUBLISHED_DIR}/${COPIES}.digest"
	for i in $(seq "${MAX_RETRIES}"); do
		if sudo skopeo copy --all "${preserve[@]}" --digestfile "${digestfile}" "docker://${source}" "docker://${dest}"; then
			COPIED_DIGEST="$(sudo cat "${digestfile}")"
			if [[ ! "${COPIED_DIGEST}" =~ ^sha256:[0-9a-f]{64}$ ]]; then
				echo "::error::promotion copy to ${dest} recorded no index digest."
				return 1
			fi
			if [[ -n "${signed}" && "${COPIED_DIGEST}" != "${signed##*@}" ]]; then
				echo "::error::${dest} was written as ${COPIED_DIGEST}, not the signed ${signed##*@}."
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

# The image repository first, then each alias.
REPOS=("${IMAGE_NAME}")
IFS=',' read -r -a ALIASES <<<"${IMAGE_ALIASES}"
for alias_name in "${ALIASES[@]}"; do
	alias_name="$(echo "${alias_name}" | tr -d '[:space:]')"
	[ -z "${alias_name}" ] || REPOS+=("${alias_name}")
done

# One line per distinct <repo>@<digest> any copy above wrote.
output_published_refs() {
	{
		echo "published_refs<<PUBLISHED_REFS_EOF"
		sort -u "${PUBLISHED_DIR}/refs"
		echo "PUBLISHED_REFS_EOF"
	} >>"$GITHUB_OUTPUT"
}

if [ "${PHASE}" = "stage" ]; then
	if [ "${ALL_PLATFORMS_BUILT}" = "true" ]; then
		for repo in "${REPOS[@]}"; do
			copy_retry "${IMAGE_REGISTRY}/${repo}:${DEFAULT_TAG}-signing"
		done
		output_published_refs
	fi
	exit 0
fi

# The signed <repo>@<digest> of one repository.
signed_ref() {
	local ref
	ref="$(grep -m1 -E "^${IMAGE_REGISTRY}/$1@sha256:[0-9a-f]{64}$" <<<"${STAGED_REFS:-}")" || {
		echo "::error::no signed digest for ${IMAGE_REGISTRY}/$1; refusing to promote a tag." >&2
		return 1
	}
	echo "${ref}"
}

if [ "${ALL_PLATFORMS_BUILT}" = "true" ]; then
	echo "All default platforms built and boot gate passed - promoting to :testing"

	# Every repository needs its signed digest before any consumer tag moves.
	declare -A SIGNED=()
	for repo in "${REPOS[@]}"; do
		SIGNED["${repo}"]="$(signed_ref "${repo}")"
	done
	MAIN="${SIGNED[${IMAGE_NAME}]}"

	BOOTSTRAP=false
	if bare_tag_missing "${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}"; then
		BOOTSTRAP=true
		echo "::notice::${IMAGE_NAME}:${DEFAULT_TAG} does not exist yet; bootstrapping the stable tags with this image (RFC 018)."
	fi

	# Testing ring + flavor-date: the date records when this digest
	# entered :testing and is the stable-promotion soak clock.
	copy_retry "${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}-testing" "${MAIN}"
	echo "testing_index_digest=${COPIED_DIGEST}" >>"$GITHUB_OUTPUT"
	echo "testing_promoted=true" >>"$GITHUB_OUTPUT"
	copy_retry "${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}-${DATE_TAG}" "${MAIN}"
	if [ "${BOOTSTRAP}" = "true" ]; then
		# The digest it recorded is the index the live overlay must
		# bind to; the tag itself can move again before anyone reads it.
		copy_retry "${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}" "${MAIN}"
		echo "index_digest=${COPIED_DIGEST}" >>"$GITHUB_OUTPUT"
		echo "promoted=true" >>"$GITHUB_OUTPUT"
	fi

	# Tag each platform with flavor-arch and flavor-arch-date
	IFS=',' read -r -a PLATFORMS <<<"${INPUT_PLATFORMS}"
	for platform in "${PLATFORMS[@]}"; do
		arch="${platform#linux/}"
		arch="${arch//\//-}"
		copy_retry "${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}-${arch}-${DATE_TAG}" "${MAIN}"
		if [ "${BOOTSTRAP}" = "true" ]; then
			copy_retry "${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}-${arch}" "${MAIN}"
		fi
	done

	# Friendly aliases: the same digest under a name users can guess
	# without knowing the fish names (grouper -> ubuntu, and so on).
	# Deliberately inside the ALL_PLATFORMS_BUILT branch and after the
	# canonical tags: an alias must never be the reason an unverified
	# image looks published, and must never be the only tag written.
	for alias_name in "${REPOS[@]:1}"; do
		echo "Publishing alias ${alias_name}:${DEFAULT_TAG}-${DATE_TAG}"
		copy_retry "${IMAGE_REGISTRY}/${alias_name}:${DEFAULT_TAG}-${DATE_TAG}" "${SIGNED[${alias_name}]}"
		if [ "${BOOTSTRAP}" = "true" ]; then
			copy_retry "${IMAGE_REGISTRY}/${alias_name}:${DEFAULT_TAG}" "${SIGNED[${alias_name}]}"
		fi
	done

	output_published_refs
	echo "tag=${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}" >>"$GITHUB_OUTPUT"
else
	echo "Not all default platforms built - nothing promoted to :testing"
	echo "tag=${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}" >>"$GITHUB_OUTPUT"
fi
