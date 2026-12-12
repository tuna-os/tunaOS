#!/usr/bin/env bash
# cosign-key-sign.sh — add the project-key signature that installed systems
# check, next to the keyless one (tuna-os/tunaOS#4695).
#
#   cosign-key-sign.sh <repo>@sha256:<digest> [...]
#
# Why a key at all: containers/image, which bootc pulls through, matches a
# Fulcio certificate by email only, and the GitHub Actions certificate of the
# keyless signature has a URI SAN and no email. So the device policy
# (build_scripts/bootc/tunaos-sigpolicy.sh) checks a public key instead.
#
# Why the legacy format: containers/image reads the `<repo>:sha256-<digest>.sig`
# tag (registries.d `use-sigstore-attachments`). cosign v3 writes a Sigstore
# bundle as an OCI referrer by default and no .sig tag; a device then finds no
# signature. Measured with cosign v3.1.4 against a local registry: the default
# `sign --key` pushed `sha256-<digest>` and no .sig, and `verify
# --new-bundle-format=false` said "no signatures found"; with
# `--new-bundle-format=false --use-signing-config=false` it pushed
# `sha256-<digest>.sig` with the simplesigning layer. Both flags are deprecated
# in v3 and still accepted by v3.1.4, the version the workflows pin.
#
# The signature still goes to Rekor (cosign's default), so every use of the key
# is public and a signature nobody expected can be found.
#
# The verify uses --new-bundle-format=false so it finds ONLY the .sig tag: it
# proves the attachment a device reads, against the public key the images ship.
#
# Inputs:
#   COSIGN_PRIVATE_KEY, COSIGN_PASSWORD   the repository secrets
#   build_scripts/bootc/cosign-image-policy.env   TUNAOS_SIGPOLICY_ENFORCE
#   build_scripts/bootc/cosign-image-policy.pub   the public key
# With enforcement off, a missing key or public key is a notice and nothing is
# signed. With it on, either one missing fails the job: images that require a
# signature must not be promoted without one.

set -euo pipefail

ROOT="${GITHUB_WORKSPACE:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
CONF="${TUNAOS_SIGPOLICY_CONF:-${ROOT}/build_scripts/bootc/cosign-image-policy.env}"
PUB="${TUNAOS_SIGPOLICY_PUBKEY:-${ROOT}/build_scripts/bootc/cosign-image-policy.pub}"

[[ "$#" -gt 0 ]] || {
	echo "::error::usage: $0 <repo>@sha256:<digest> [...]" >&2
	exit 2
}
for ref in "$@"; do
	[[ "$ref" =~ ^[^@[:space:]]+@sha256:[0-9a-f]{64}$ ]] || {
		echo "::error::refusing to key-sign '${ref}': not <repo>@sha256:<digest>" >&2
		exit 2
	}
done

[[ -r "$CONF" ]] || {
	echo "::error::${CONF} is missing" >&2
	exit 1
}
# shellcheck source=../../build_scripts/bootc/cosign-image-policy.env
source "$CONF"
case "${TUNAOS_SIGPOLICY_ENFORCE:-}" in
0 | 1) ;;
*)
	echo "::error::TUNAOS_SIGPOLICY_ENFORCE must be 0 or 1 in ${CONF}" >&2
	exit 1
	;;
esac

missing=()
[[ -n "${COSIGN_PRIVATE_KEY:-}" ]] || missing+=("the COSIGN_PRIVATE_KEY secret")
grep -q -- '-----BEGIN PUBLIC KEY-----' "$PUB" 2>/dev/null || missing+=("${PUB#"${ROOT}"/}")
if [[ "${#missing[@]}" -gt 0 ]]; then
	if [[ "$TUNAOS_SIGPOLICY_ENFORCE" == 1 ]]; then
		echo "::error::installed systems require the key signature (TUNAOS_SIGPOLICY_ENFORCE=1), but ${missing[*]} is missing. Not promoting images they would reject." >&2
		exit 1
	fi
	echo "::notice::no project-key signature: ${missing[*]} missing. Enforcement is off, so devices do not check it yet (runbooks/enable-image-signature-enforcement.md)."
	exit 0
fi

# shellcheck source=cosign-retry.sh
source "${ROOT}/.github/scripts/cosign-retry.sh"

for ref in "$@"; do
	cosign_retry cosign sign --yes --key env://COSIGN_PRIVATE_KEY \
		--new-bundle-format=false --use-signing-config=false "$ref"
	cosign_retry cosign verify --key "$PUB" --new-bundle-format=false "$ref" >/dev/null
done
echo "Key-signed and verified ${#} reference(s) with ${PUB#"${ROOT}"/}."
