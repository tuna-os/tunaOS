#!/usr/bin/env bash
# sigpolicy.sh — require the TunaOS release-key signature on the device for
# each variant image repository (#4695). Off unless TUNAOS_ENFORCE_SIGPOLICY=1.
# SECURITY.md lists what must happen before a publish turns it on.
#
# It adds one scope per repository, not ghcr.io/tuna-os: that namespace also
# holds images with no key signature, which would then be refused. The default
# and every other scope stay as they are. Run it after every writer of
# policy.json; running it again changes nothing.
#
# USAGE
#   sigpolicy.sh
#
# TUNAOS_SYSROOT prefixes every installed path (tests); TUNAOS_SKOPEO names the
# binary; TUNAOS_SIGPOLICY_KEY and TUNAOS_SIGPOLICY_REPOS name the inputs.

set -euo pipefail

case "${TUNAOS_ENFORCE_SIGPOLICY:-0}" in
0) exit 0 ;;
1) ;;
*)
	echo "ERROR: TUNAOS_ENFORCE_SIGPOLICY must be 0 or 1, not '${TUNAOS_ENFORCE_SIGPOLICY}'" >&2
	exit 2
	;;
esac

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
R="${TUNAOS_SYSROOT:-}"
SKOPEO="${TUNAOS_SKOPEO:-skopeo}"
KEY="${TUNAOS_SIGPOLICY_KEY:-${here}/../../icefish/keys/tuna-os.pub}"
REPOS="${TUNAOS_SIGPOLICY_REPOS:-${here}/../lib/published-repositories.tsv}"
POLICY="${R}/etc/containers/policy.json"
REGISTRIES="${R}/etc/containers/registries.d/tunaos-sigstore.yaml"
INSTALLED_KEY=/etc/pki/containers/tuna-os.pub

# No invented default: an image without a policy is a broken input.
[[ -s "$POLICY" ]] || {
	echo "ERROR: no ${POLICY} to add the signature scopes to" >&2
	exit 1
}

scopes="$(sed -e '/^#/d' -e '/^$/d' -e 's|^|ghcr.io/tuna-os/|' "$REPOS")"
[[ -n "$scopes" ]] || {
	echo "ERROR: no repository in ${REPOS}" >&2
	exit 1
}

install -Dm0644 "$KEY" "${R}${INSTALLED_KEY}"

tmp="$(mktemp)"
jq --arg key "$INSTALLED_KEY" --arg scopes "$scopes" '
	reduce ($scopes | split("\n")[]) as $scope (.;
		.transports.docker[$scope] = [{
			type: "sigstoreSigned",
			keyPath: $key,
			signedIdentity: {type: "matchRepository"}
		}])' "$POLICY" >"$tmp"
# Keep the mode and owner of the policy.
cat "$tmp" >"$POLICY"
rm -f "$tmp"

mkdir -p "$(dirname "$REGISTRIES")"
{
	echo "docker:"
	while read -r scope; do
		printf '  %s:\n    use-sigstore-attachments: true\n' "$scope"
	done <<<"$scopes"
} >"$REGISTRIES"
chmod 0644 "$REGISTRIES"

# A policy that skopeo cannot parse fails every pull, and containers-policy.sh
# is not there to repair it after this point. Stop the build instead.
if command -v "$SKOPEO" >/dev/null 2>&1; then
	out="$("$SKOPEO" copy "dir:${R}/nonexistent-policy-probe-src" \
		"dir:${R}/nonexistent-policy-probe-dst" 2>&1 || true)"
	if grep -q 'Error loading trust policy' <<<"$out"; then
		echo "ERROR: this image's skopeo cannot load the signature policy:" >&2
		echo "$out" >&2
		exit 1
	fi
fi
echo "signature policy: $(wc -l <<<"$scopes") repositories require the release-key signature"
