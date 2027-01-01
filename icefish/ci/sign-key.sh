#!/usr/bin/env bash
# Add the key-based signature to a pushed Icefish image (#5491), next to the
# keyless one. An installed machine checks it from policy.json; see
# icefish.updatePolicy.publicKeyFile. Where keys/<image owner>.pub exists, a
# missing or non-matching private key fails the publish. For Icefish, whose
# machines require the signature, publish.sh then leaves the flavor tag where
# it was.
#
# The variant image workflow calls this too, before it moves any consumer tag
# (#4695): a failure there fails the run and no consumer tag moves. Installed
# variant systems do not check the signature yet.
#
# Usage: sign-key.sh IMAGE@DIGEST [sign flags]
# Env: COSIGN_PRIVATE_KEY and COSIGN_PASSWORD. Without the key and without a
# public key file (a fork), nothing is signed. cosign is taken from PATH or
# from an exported shell function, and must be logged in to the registry
# already.
set -euo pipefail

ref=${1:?usage: sign-key.sh IMAGE@DIGEST [sign flags]}
shift
owner=$(cut -d/ -f2 <<<"$ref")
pub="$(dirname "$0")/../keys/${owner}.pub"
# shellcheck source=.github/scripts/cosign-retry.sh
source "$(dirname "$0")/../../.github/scripts/cosign-retry.sh"

if [ -z "${COSIGN_PRIVATE_KEY:-}" ]; then
	if [ -f "$pub" ]; then
		echo "::error::No COSIGN_PRIVATE_KEY: ${ref} gets no release-key signature, so the publish stops."
		exit 1
	fi
	echo "::notice::No COSIGN_PRIVATE_KEY: skipped the key signature of ${ref}."
	exit 0
fi

# The attached .sig form: containers/image reads it, not the sigstore bundle
# (flake.nix check update-signature-policy).
cosign_retry cosign sign --yes --key env://COSIGN_PRIVATE_KEY \
	--new-bundle-format=false --use-signing-config=false "$@" "$ref"

if [ -f "$pub" ]; then
	cosign_retry cosign verify --key "$pub" --new-bundle-format=false "$ref" >/dev/null
fi
