#!/usr/bin/env bash
# Sign a digest in the attachment format read by skopeo and bootc.
set -euo pipefail

image=${1:?image digest required}
key=${2:?public key path required}
: "${COSIGN_PRIVATE_KEY:?COSIGN_PRIVATE_KEY is required to sign Icefish updates}"
export COSIGN_PASSWORD=${COSIGN_PASSWORD:-}

# Keyless signatures use the transparency log independently. containers/image
# reads the legacy .sig attachment, not the current Cosign bundle format.
cosign sign --yes --key env://COSIGN_PRIVATE_KEY --tlog-upload=false \
	--new-bundle-format=false --use-signing-config=false "$image"
cosign verify --key "$key" --new-bundle-format=false --insecure-ignore-tlog=true "$image"
