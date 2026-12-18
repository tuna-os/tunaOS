#!/usr/bin/env bash
# Fetch the installer Flatpak OCI image pinned in image-versions.yaml
# (installer_image_digest.<desktop>.<arch>) from GHCR by manifest digest, and
# write it as an OCI image layout that `flatpak build-import-bundle --oci`
# imports. The KDE, Niri, COSMIC and XFCE live media build their installer in
# this way: no Flatpak remote is involved (TunaOS uses no tuna-os remote). The
# manifest and every blob are checked against their sha256 digests, so the
# registry cannot return other bytes than the reviewed pin names.
#
# Only curl, sha256sum and python3 are needed: the customize container of a
# live image has no skopeo. The images are the ones
# tuna-os/installer's publish-oci.yml pushes to ghcr.io/tuna-os/bootc-installer;
# installer-medium/frontends/*/pin.env pins the same artifact.
set -euo pipefail

usage="usage: fetch-installer-image.sh VERSIONS_FILE INSTALLER_APP OUTPUT_DIR [ARCH]"
VERSIONS_FILE="${1:?$usage}"
APP="${2:?$usage}"
OUT="${3:?$usage}"
ARCH="${4:-$(uname -m)}"
REGISTRY="${TUNAOS_INSTALLER_REGISTRY:-https://ghcr.io}"
REPOSITORY="${TUNAOS_INSTALLER_REPOSITORY:-tuna-os/bootc-installer}"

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
x86_64 | aarch64) ;;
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

fetch() {
	# --retry-all-errors: curl exit 6 (could not resolve host) inside the
	# customize container is not retried by --retry alone (fetch-installer-bundle.sh).
	curl --retry 5 --retry-all-errors --retry-delay 10 --fail --location --max-time 300 "$@"
}

# GHCR serves public images to an anonymous pull token.
TOKEN="$(fetch -sS "${REGISTRY}/token?scope=repository:${REPOSITORY}:pull" |
	python3 -I -c 'import json, sys; print(json.load(sys.stdin)["token"])')"
auth=(-H "Authorization: Bearer ${TOKEN}")

rm -rf "$OUT"
mkdir -p "${OUT}/blobs/sha256"

# Download one object to blobs/sha256/<hex> and refuse it unless its bytes hash
# to the digest that names it.
get() {
	local kind="$1" digest="$2" accept="${3:-}" hex path
	hex="${digest#sha256:}"
	path="${OUT}/blobs/sha256/${hex}"
	if [[ -n "$accept" ]]; then
		fetch -sS "${auth[@]}" -H "Accept: ${accept}" -o "$path" "${REGISTRY}/v2/${REPOSITORY}/${kind}/${digest}"
	else
		fetch -sS "${auth[@]}" -o "$path" "${REGISTRY}/v2/${REPOSITORY}/${kind}/${digest}"
	fi
	printf '%s  %s\n' "$hex" "$path" | sha256sum --check --strict --quiet
}

get manifests "$PIN" "application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json"
manifest="${OUT}/blobs/sha256/${PIN#sha256:}"
while read -r digest; do
	get blobs "$digest"
done < <(python3 -I -c '
import json, re, sys
m = json.load(open(sys.argv[1]))
for d in [m["config"], *m["layers"]]:
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", d["digest"]):
        sys.exit("unexpected digest " + d["digest"])
    print(d["digest"])
' "$manifest")

# The layout flatpak build-import-bundle --oci reads: one manifest, named by
# the Flatpak ref as skopeo names it (installer-medium frontend-common.sh).
python3 -I -c '
import json, os, sys
out, digest, ref = sys.argv[1:4]
manifest = os.path.join(out, "blobs/sha256", digest.split(":", 1)[1])
media = json.load(open(manifest)).get("mediaType", "application/vnd.oci.image.manifest.v1+json")
json.dump({"imageLayoutVersion": "1.0.0"}, open(os.path.join(out, "oci-layout"), "w"))
json.dump({"schemaVersion": 2, "manifests": [{
    "mediaType": media, "digest": digest, "size": os.path.getsize(manifest),
    "annotations": {"org.opencontainers.image.ref.name": ref}}]},
    open(os.path.join(out, "index.json"), "w"))
' "$OUT" "$PIN" "app/${APP}/${ARCH}/master"

echo "Fetched ${APP} (${ARCH}) image ${PIN}"
