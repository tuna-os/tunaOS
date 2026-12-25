#!/usr/bin/env bash
# Add the key-based signature to a pushed Icefish image (#5491), next to the
# keyless one. An installed machine can check a key from policy.json; see
# icefish.updatePolicy.publicKeyFile.
#
# Usage: sign-key.sh IMAGE@DIGEST
# Env: COSIGN_PRIVATE_KEY and COSIGN_PASSWORD. Without the key, nothing is
# signed. cosign is taken from PATH or from an exported shell function, and
# must be logged in to the registry already.
set -euo pipefail

ref=${1:?usage: sign-key.sh IMAGE@DIGEST}

if [ -z "${COSIGN_PRIVATE_KEY:-}" ]; then
	echo "::notice::No COSIGN_PRIVATE_KEY: skipped the key signature of ${ref}."
	exit 0
fi

# The attached .sig form: containers/image reads it, not the sigstore bundle
# (flake.nix check update-signature-policy).
cosign sign --yes --key env://COSIGN_PRIVATE_KEY \
	--new-bundle-format=false --use-signing-config=false "$ref"
