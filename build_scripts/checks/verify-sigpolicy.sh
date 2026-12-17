#!/usr/bin/env bash
# verify-sigpolicy.sh — on the FINAL image, assert that updates of this
# project's images need the project-key signature, when
# cosign-image-policy.env enforces it (tuna-os/tunaOS#4695).
#
# tunaos-sigpolicy.sh writes the scope from 90-image-info.sh, and other writers
# run after it: containers-policy.sh on the apt and openSUSE bases, the
# overlay's re-copy of common's payload, any later COPY of a policy file. So
# the check reads the built image, not the script's output.
#
# The scope it expects is derived from image-ref, the reference the installed
# system updates from, not from the writer's inputs: a writer that used the
# wrong namespace fails here.
#
# USAGE
#   TUNAOS_SYSROOT=<mounted image root> verify-sigpolicy.sh
#
# TUNAOS_SIGPOLICY_CONF and TUNAOS_SIGPOLICY_PUBKEY default to the files in
# build_scripts/bootc/ of this checkout.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONF="${TUNAOS_SIGPOLICY_CONF:-${HERE}/../bootc/cosign-image-policy.env}"
PUB="${TUNAOS_SIGPOLICY_PUBKEY:-${HERE}/../bootc/cosign-image-policy.pub}"
R="${TUNAOS_SYSROOT:-}"

fail() {
	echo "TUNAOS_SIGPOLICY_FAIL $*" >&2
	exit 1
}

[[ -r "$CONF" ]] || fail "no ${CONF}"
# shellcheck source=../bootc/cosign-image-policy.env
source "$CONF"
case "${TUNAOS_SIGPOLICY_ENFORCE:-}" in
0)
	echo "TUNAOS_SIGPOLICY_OFF enforcement is off (cosign-image-policy.env); nothing to assert"
	exit 0
	;;
1) ;;
*) fail "TUNAOS_SIGPOLICY_ENFORCE must be 0 or 1, not '${TUNAOS_SIGPOLICY_ENFORCE:-}'" ;;
esac

info="${R}/usr/share/ublue-os/image-info.json"
[[ -r "$info" ]] || fail "no ${info}"
ref="$(jq -r '."image-ref" // empty' "$info")"
# ostree-unverified-registry: would skip the policy whatever it says.
[[ "$ref" == ostree-image-signed:docker://*/*/* ]] ||
	fail "image-ref '${ref}' is not ostree-image-signed:docker://<registry>/<vendor>/<name>"
ref="${ref#ostree-image-signed:docker://}"
scope="${ref%/*}"
scope="${scope,,}"

recorded="$(cat "${R}/usr/share/tunaos/signature-scope" 2>/dev/null || true)"
[[ "$recorded" == "$scope" ]] ||
	fail "signature-scope '${recorded}' is not the image-ref namespace '${scope}'"

policy="${R}/etc/containers/policy.json"
[[ -r "$policy" ]] || fail "no ${policy}"
reqs="$(jq -c --arg s "$scope" '.transports.docker[$s] // []' "$policy")"
[[ "$(jq 'length' <<<"$reqs")" -gt 0 ]] || fail "policy.json has no ${scope} scope"
# Requirements of one scope are ANDed; every one must be the key check. An
# insecureAcceptAnything beside it would still need the signature, but any
# other type here means a writer we do not know about changed the scope.
[[ "$(jq '[.[] | select(.type != "sigstoreSigned")] | length' <<<"$reqs")" -eq 0 ]] ||
	fail "${scope} scope has a requirement other than sigstoreSigned: ${reqs}"
[[ "$(jq -r '[.[].signedIdentity.type] | unique | join(",")' <<<"$reqs")" == matchRepository ]] ||
	fail "${scope} scope does not use signedIdentity matchRepository: ${reqs}"
# A more specific scope wins over this one for the images under it.
nested="$(jq -r --arg s "$scope/" '.transports.docker | keys[] | select(startswith($s))' "$policy")"
[[ -z "$nested" ]] || fail "policy.json has scopes under ${scope} that override it: ${nested}"

while IFS= read -r key; do
	[[ -n "$key" ]] || fail "${scope} requirement has no keyPath (keyPaths needs containers/image 5.28)"
	[[ -s "${R}${key}" ]] || fail "${scope} requires ${key}, which the image does not carry"
	cmp -s "${R}${key}" "$PUB" || fail "${key} in the image is not ${PUB}"
done < <(jq -r '.[] | .keyPath // ""' <<<"$reqs")

# containers/image reads the <digest>.sig attachment only for a namespace
# that sets use-sigstore-attachments. The same namespace in two files is a
# load error for every pull.
regd="${R}/etc/containers/registries.d"
mapfile -t defining < <(grep -l -E "^[[:space:]]+${scope//./\\.}:[[:space:]]*$" "$regd"/*.yaml 2>/dev/null || true)
[[ "${#defining[@]}" -eq 1 ]] ||
	fail "registries.d must define ${scope} exactly once, found ${#defining[@]}: ${defining[*]:-none}"
awk -v s="$scope" '
	$1 == s":" { in_scope = 1; next }
	in_scope && /^(  )?[^ ]/ { in_scope = 0 }
	in_scope && $1 == "use-sigstore-attachments:" && $2 == "true" { found = 1 }
	END { exit !found }' "${defining[0]}" ||
	fail "${defining[0]} does not set use-sigstore-attachments: true for ${scope}"

echo "TUNAOS_SIGPOLICY_OK ${scope} requires the key signature ($(jq -r '.[0].keyPath' <<<"$reqs"))"
