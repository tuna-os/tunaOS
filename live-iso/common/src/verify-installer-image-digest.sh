#!/usr/bin/env bash
# Check that the tuna-os Flatpak index serves the installer image digest pinned
# in image-versions.yaml (installer_image_digest.<desktop>.<arch>), before
# `flatpak install` pulls it. The tuna-os remote has no GPG key, so this pin is
# the integrity gate for the KDE, Niri, COSMIC and XFCE live media (tunaOS#4754).
set -euo pipefail

usage="usage: verify-installer-image-digest.sh VERSIONS_FILE INSTALLER_APP [ARCH]"
VERSIONS_FILE="${1:?$usage}"
APP="${2:?$usage}"
ARCH="${3:-$(uname -m)}"
INDEX_BASE="${TUNAOS_FLATPAK_INDEX_URL:-https://tunaos.org/flatpak/index/static}"

case "$APP" in
org.tunaos.InstallerKde) DESKTOP=kde ;;
org.tunaos.InstallerNiri) DESKTOP=niri ;;
org.tunaos.InstallerCosmic) DESKTOP=cosmic ;;
org.tunaos.InstallerXfce) DESKTOP=xfce ;;
*)
	echo "ERROR: no installer image pin applies to ${APP}" >&2
	exit 1
	;;
esac
case "$ARCH" in
x86_64) OCI_ARCH=amd64 ;;
aarch64) OCI_ARCH=arm64 ;;
*)
	echo "ERROR: no installer image pin for architecture ${ARCH}" >&2
	exit 1
	;;
esac

PIN="$(sed -n "/^  installer_image_digest:\$/,/^  [[:alnum:]_][[:alnum:]_]*:/ {
	/^    ${DESKTOP}:\$/,/^    [[:alnum:]_]*:\$/ {
		s/^      ${ARCH}:[[:space:]]*\"\(sha256:[0-9a-f]\{64\}\)\"[[:space:]]*\$/\1/p
	}
}" "$VERSIONS_FILE" | head -1)"
if [[ ! "$PIN" =~ ^sha256:[0-9a-f]{64}$ ]]; then
	echo "ERROR: installer_image_digest.${DESKTOP}.${ARCH} is missing or invalid in ${VERSIONS_FILE}" >&2
	exit 1
fi

INDEX="$(curl --retry 5 --retry-all-errors --retry-delay 10 --fail --location --max-time 120 \
	"${INDEX_BASE}?tag=${DESKTOP}")"
SERVED="$(python3 -I -c '
import json, sys
app, arch, tag = sys.argv[1:4]
want = f"app/{app}/"
for repo in json.load(sys.stdin).get("Results", []):
    for img in repo.get("Images", []):
        if (img.get("Architecture") == arch and tag in (img.get("Tags") or [])
                and (img.get("Labels") or {}).get("org.flatpak.ref", "").startswith(want)):
            print(img.get("Digest", ""))
' "$APP" "$OCI_ARCH" "$DESKTOP" <<<"$INDEX")"

if [[ "$SERVED" != "$PIN" ]]; then
	echo "ERROR: the tuna-os Flatpak index serves '${SERVED:-nothing}' for ${APP} (${ARCH}), pinned ${PIN}" >&2
	echo "ERROR: review the new installer image, then update installer_image_digest in image-versions.yaml" >&2
	exit 1
fi
echo "Verified ${APP} (${ARCH}) image ${PIN}"
