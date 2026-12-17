#!/usr/bin/env bash
# tunaos-sigpolicy.sh — make an installed system require the project-key
# signature on this project's own images, when cosign-image-policy.env says so
# (tuna-os/tunaOS#4695).
#
# WHY
#
# /etc/containers/policy.json comes from projectbluefin/common. Its
# transports.docker block has scopes for Red Hat, toolbx and ghcr.io/ublue-os,
# then `"": insecureAcceptAnything` (tests/fixtures/ublue-common-policy.json).
# Nothing matches ghcr.io/tuna-os, so the catch-all decides every update pull:
# `bootc upgrade` and `bootc switch --enforce-container-sigpolicy` accept an
# image nobody signed. The flag accepts it because the policy's `default` is
# `reject`; the flag checks only the default, not the scope that matches.
#
# WHY A KEY AND NOT THE KEYLESS SIGNATURE
#
# CI already signs keylessly with the workflow's OIDC identity. containers/
# image cannot check that identity: its `fulcio` block matches a certificate by
# `subjectEmail` only (signature/fulcio_cert.go), and a GitHub Actions
# certificate carries a URI SAN and no email. A `sigstoreSigned` requirement
# with `keyPath` works on every base, so CI adds a key signature as well
# (.github/scripts/cosign-key-sign.sh) and the image carries the public key.
#
# WHAT IT WRITES (only when TUNAOS_SIGPOLICY_ENFORCE=1)
#
#   /usr/lib/pki/containers/<vendor>.pub        the public key
#   policy.json transports.docker["<registry>/<vendor>"]
#       = [{sigstoreSigned, keyPath: <that file>, signedIdentity: matchRepository}]
#   /etc/containers/registries.d/<vendor>.yaml  use-sigstore-attachments: true
#   /usr/share/tunaos/signature-scope           the scope, for containers-policy.sh
#                                               and verify-sigpolicy.sh
#
# The scope is the namespace 90-image-info.sh writes into image-ref, from the
# same IMAGE_REGISTRY and IMAGE_VENDOR, so the scope covers what the system
# pulls. `matchRepository` because bootc pulls by tag and cosign's signature
# names the repository without the tag; the default identity check
# (matchRepoDigestOrExact) would reject every tag pull. `keyPath` (singular)
# because the plural `keyPaths` needs containers/image 5.28, which Ubuntu
# noble's skopeo 1.13 does not have (containers-policy.sh).
#
# With the flag at 0 the script changes nothing.
#
# USAGE
#   tunaos-sigpolicy.sh        (90-image-info.sh runs it on every base)
#
# TUNAOS_SYSROOT prefixes every written path (tests). TUNAOS_SIGPOLICY_CONF
# and TUNAOS_SIGPOLICY_PUBKEY override the flag file and key (tests).
# TUNAOS_SKOPEO names the binary used to prove the result loads.

set -euo pipefail
printf "::group:: === signature policy for this project's images ===\n"

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONF="${TUNAOS_SIGPOLICY_CONF:-${HERE}/cosign-image-policy.env}"
PUB="${TUNAOS_SIGPOLICY_PUBKEY:-${HERE}/cosign-image-policy.pub}"
R="${TUNAOS_SYSROOT:-}"
SKOPEO="${TUNAOS_SKOPEO:-skopeo}"

die() {
	echo "ERROR: $*" >&2
	exit 1
}

[[ -r "$CONF" ]] || die "${CONF} is missing; it decides whether images enforce signatures"
# shellcheck source=cosign-image-policy.env
source "$CONF"
case "${TUNAOS_SIGPOLICY_ENFORCE:-}" in
0)
	echo "TUNAOS_SIGPOLICY_ENFORCE=0: no policy scope for this project's images."
	echo "Their pulls fall to the common policy's catch-all (no signature check)."
	printf "::endgroup::\n"
	exit 0
	;;
1) ;;
*) die "TUNAOS_SIGPOLICY_ENFORCE must be 0 or 1 in ${CONF}, not '${TUNAOS_SIGPOLICY_ENFORCE:-}'" ;;
esac

[[ -n "${IMAGE_VENDOR:-}" ]] || die "IMAGE_VENDOR is unset; the policy scope is <registry>/<vendor>"
grep -q -- '-----BEGIN PUBLIC KEY-----' "$PUB" 2>/dev/null ||
	die "TUNAOS_SIGPOLICY_ENFORCE=1 but ${PUB} is not a PEM public key. An image that requires a key it does not carry rejects every update."
command -v jq >/dev/null 2>&1 || die "jq is needed to add the scope to policy.json"

VENDOR="${IMAGE_VENDOR,,}"
SCOPE="${IMAGE_REGISTRY:-ghcr.io}/${VENDOR}"
SCOPE="${SCOPE,,}"
KEY_PATH="/usr/lib/pki/containers/${VENDOR}.pub"
POLICY="${R}/etc/containers/policy.json"
REGISTRIES_D="${R}/etc/containers/registries.d/${VENDOR}.yaml"

install -Dm0644 "$PUB" "${R}${KEY_PATH}"

if [[ ! -s "$POLICY" ]]; then
	# Same permissive default containers-policy.sh writes for a base without a
	# policy, plus the scope below: strictly more checking than no file.
	echo "no ${POLICY} — starting from a permissive default"
	mkdir -p "$(dirname "$POLICY")"
	printf '{ "default": [ { "type": "insecureAcceptAnything" } ] }\n' >"$POLICY"
fi

tmp="$(mktemp)"
jq --arg scope "$SCOPE" --arg key "$KEY_PATH" '
	.transports.docker[$scope] = [{
		"type": "sigstoreSigned",
		"keyPath": $key,
		"signedIdentity": {"type": "matchRepository"}
	}]' "$POLICY" >"$tmp"
cat "$tmp" >"$POLICY"
rm -f "$tmp"

mkdir -p "$(dirname "$REGISTRIES_D")"
cat >"$REGISTRIES_D" <<EOF
# Written by build_scripts/bootc/tunaos-sigpolicy.sh. containers/image reads
# cosign signatures from the <digest>.sig tag only when this is set.
docker:
  ${SCOPE}:
    use-sigstore-attachments: true
EOF

install -d "${R}/usr/share/tunaos"
printf '%s\n' "$SCOPE" >"${R}/usr/share/tunaos/signature-scope"

# Prove this image's containers/image loads the result, the same offline probe
# containers-policy.sh uses: `copy` reads the policy before either end.
if command -v "$SKOPEO" >/dev/null 2>&1; then
	out="$("$SKOPEO" copy "dir:${R}/nonexistent-policy-probe-src" \
		"dir:${R}/nonexistent-policy-probe-dst" 2>&1 || true)"
	if grep -q 'Error loading trust policy' <<<"$out"; then
		echo "$out" >&2
		die "${POLICY} with the ${SCOPE} scope does not load in this image's skopeo"
	fi
fi

echo "${SCOPE}: sigstoreSigned, keyPath ${KEY_PATH}, matchRepository"
printf "::endgroup::\n"
