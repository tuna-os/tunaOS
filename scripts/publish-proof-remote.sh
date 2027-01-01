#!/usr/bin/env bash
# Prove the non-owner publish path against a hosted registry with a real
# credential (#6678, RFC 016; #3801 proved the same path on a throwaway registry).
#
# Step environment (publish-proof-remote.yml sets these):
#   TUNAOS_PUBLISH_MODE  registry-secret, from scripts/publish-credential.py
#   TUNAOS_PUBLISH_SCOPE the resolved destination, <registry>/<namespace>
#   REGISTRY_AUTH_FILE   podman auth store, logged in by an earlier step
#   DOCKER_CONFIG        cosign auth store, logged in by an earlier step
#
# This script holds no credential: the workflow's login steps are the only
# ones that receive the `publish` environment secrets (RFC 016). It needs
# podman and cosign. It pushes one tiny image under <scope>/publish-proof,
# pulls it by digest and verifies its keyless signature. It moves no
# production image: the repository name is fixed and is not a TunaOS variant.
set -euo pipefail

scope="${TUNAOS_PUBLISH_SCOPE:-}"

die() {
	printf '::error::remote publish proof: %s\n' "$1" >&2
	exit 1
}

[[ -n "$scope" ]] || die "TUNAOS_PUBLISH_SCOPE is not set"
case "$scope" in
localhost* | 127.* | "[::1]"*) die "${scope} is not a hosted registry; use publish-proof-local.sh" ;;
esac

[[ "${TUNAOS_PUBLISH_MODE:-}" == registry-secret ]] ||
	die "expected TUNAOS_PUBLISH_MODE=registry-secret, got '${TUNAOS_PUBLISH_MODE:-}'"
[[ -n "${REGISTRY_AUTH_FILE:-}" && -n "${DOCKER_CONFIG:-}" ]] ||
	die "REGISTRY_AUTH_FILE and DOCKER_CONFIG must name the logged-in auth stores"

work="$(mktemp -d)"
[[ "$work" == /*/* ]] || die "mktemp returned '${work}'"
image="${scope}/publish-proof"
cleanup() {
	podman rmi -f "${image}:proof" >/dev/null 2>&1 || true
	rm -rf -- "$work"
}
trap cleanup EXIT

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
