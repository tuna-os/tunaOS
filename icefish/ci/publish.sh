#!/usr/bin/env bash
# Hosted flavors and the GPU-tested Niri flavor publish the same way.
set -euo pipefail

flavor=${1:?flavor required}
public_key=icefish/tunaos-update.pub
if [[ -f "$public_key" ]]; then
	: "${COSIGN_PRIVATE_KEY:?Icefish public key is present, but COSIGN_PRIVATE_KEY is missing}"
	if [[ ! -s "$public_key" ]]; then
		echo "::error::Icefish public key $public_key is empty."
		exit 1
	fi
fi

printf '%s\n' "$REGISTRY_TOKEN" | skopeo login ghcr.io -u "$REGISTRY_USER" --password-stdin
printf '%s\n' "$REGISTRY_TOKEN" | cosign login ghcr.io -u "$REGISTRY_USER" --password-stdin

# Keep the live tags on the previous image until the new digest is signed.
if ! skopeo copy --preserve-digests --digestfile digest oci:image:latest "docker://${IMAGE}:candidate-${flavor}" 2>push.err; then
	cat push.err >&2
	if grep -q write_package push.err; then
		echo "::error::${IMAGE} does not let ${GITHUB_REPOSITORY:-the workflow repository} write." \
			"In the package settings, Manage Actions access: add ${GITHUB_REPOSITORY} with the Write role."
	fi
	exit 1
fi
ref="${IMAGE}@$(<digest)"
cosign sign --yes "$ref"
if [[ -f "$public_key" ]]; then
	bash icefish/ci/sign-update.sh "$ref" "$public_key"
fi

# Preserve the signed manifest digest under both release tags.
stamp=$(date -u +%Y%m%d)
skopeo copy --preserve-digests oci:image:latest "docker://${IMAGE}:${flavor}-${stamp}"
skopeo copy --preserve-digests oci:image:latest "docker://${IMAGE}:${flavor}"
printf -v published '%s:%s %s %s\n' "$IMAGE" "$flavor" "$stamp" "$(<digest)"
printf '%s' "$published"
if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
	printf '%s' "$published" >>"$GITHUB_STEP_SUMMARY"
fi
