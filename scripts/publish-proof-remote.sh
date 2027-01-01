#!/usr/bin/env bash
# Prove the non-owner publish path against a hosted registry with a real
# credential (#6678, RFC 016; #3801 proved the same path on a throwaway registry).
#
# Step environment (publish-proof-remote.yml sets these):
#   TUNAOS_PUBLISH_SCOPE     the approved destination, <registry>/<namespace>
#   TUNAOS_PUBLISH_USERNAME  secret of the `publish` environment
#   TUNAOS_PUBLISH_PASSWORD  secret of the `publish` environment
#
# Needs podman and cosign. Pushes one tiny image under <scope>/publish-proof,
# pulls it by digest and verifies its keyless signature. It moves no production
# image: the repository name is fixed and is not a TunaOS variant.
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
scope="${TUNAOS_PUBLISH_SCOPE:-}"

die() {
	printf '::error::remote publish proof: %s\n' "$1" >&2
	exit 1
}

[[ -n "$scope" ]] || die "TUNAOS_PUBLISH_SCOPE is not set"
case "$scope" in
localhost* | 127.* | "[::1]"*) die "${scope} is not a hosted registry; use publish-proof-local.sh" ;;
esac

selection="$(
	env -u TUNAOS_PUBLISH_USERNAME -u TUNAOS_PUBLISH_PASSWORD \
		TUNAOS_PUBLISH_DESTINATION="$scope" TUNAOS_PUBLISH=true \
		GITHUB_REPOSITORY_OWNER="${GITHUB_REPOSITORY_OWNER:-tuna-os}" \
		TUNAOS_PUBLISH_EVENT="${TUNAOS_PUBLISH_EVENT:-workflow_dispatch}" \
		TUNAOS_HAS_PUBLISH_USERNAME="$([[ -n "${TUNAOS_PUBLISH_USERNAME:-}" ]] && echo true || echo false)" \
		TUNAOS_HAS_PUBLISH_PASSWORD="$([[ -n "${TUNAOS_PUBLISH_PASSWORD:-}" ]] && echo true || echo false)" \
		python3 "${script_dir}/publish-credential.py"
)" || die "the resolver refused ${scope}"
grep -qx 'mode=registry-secret' <<<"$selection" || die "expected mode=registry-secret, got: ${selection}"

work="$(mktemp -d)"
[[ "$work" == /*/* ]] || die "mktemp returned '${work}'"
image="${scope}/publish-proof"
cleanup() {
	podman rmi -f "${image}:proof" >/dev/null 2>&1 || true
	rm -rf -- "$work"
}
trap cleanup EXIT
export TUNAOS_PUBLISH_MODE=registry-secret
export REGISTRY_AUTH_FILE="${work}/auth.json" DOCKER_CONFIG="${work}/docker"
mkdir "$DOCKER_CONFIG"
echo '{}' >"$REGISTRY_AUTH_FILE"
echo '{}' >"${DOCKER_CONFIG}/config.json"

"${script_dir}/publish-registry-login.sh" podman "$scope"
"${script_dir}/publish-registry-login.sh" cosign "$scope"

run_id="${GITHUB_RUN_ID:-$(date -u +%Y%m%dT%H%M%SZ)}"
echo "remote publish proof ${run_id}" >"${work}/proof.txt"
tar -C "$work" -cf - proof.txt | podman import - "${image}:proof" >/dev/null
podman push --digestfile="${work}/digest" "${image}:proof"
digest="$(<"${work}/digest")"
[[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || die "push returned no digest: '${digest}'"
reference="${image}@${digest}"

# Pull by digest from the registry, not from local storage.
podman rmi -f "${image}:proof" >/dev/null
podman pull "$reference" >/dev/null

cosign sign --yes "$reference"
cosign verify "$reference" \
	--certificate-oidc-issuer=https://token.actions.githubusercontent.com \
	--certificate-identity-regexp="^https://github.com/${GITHUB_REPOSITORY:-tuna-os/tunaos}/\.github/workflows/publish-proof-remote\.yml@" >/dev/null

echo "run: ${run_id}"
echo "image: ${image}"
echo "image digest: ${digest}"
echo "remote publish proof passed: login, push, pull by digest, sign and verify on ${scope}"
