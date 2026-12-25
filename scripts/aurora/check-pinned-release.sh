#!/usr/bin/env bash
# Run the dependency closure check on the Aurora release that
# build_scripts/asahi/install-aurora-stack.sh pins, cut to its allowlist. The
# build installs only a part of the allowlist; this covers all of it.
#
# Run it inside a disposable Fedora container of the release of the image.
# usage: check-pinned-release.sh
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
installer=$here/../../build_scripts/asahi/install-aurora-stack.sh

# Read the pins from the build script, so there is one place to change them.
AURORA_RELEASE=$(sed -n 's/^AURORA_RELEASE=//p' "$installer")
ARCHIVE_SHA256=$(sed -n 's/^ARCHIVE_SHA256=//p' "$installer")
eval "$(sed -n '/^ALLOWED=(/,/^)/p' "$installer")"
if [[ -z $AURORA_RELEASE || -z $ARCHIVE_SHA256 || -z ${ALLOWED[*]-} ]]; then
	echo "ERROR: cannot read the release, its sha256 or the allowlist from $installer" >&2
	exit 1
fi

work=$(mktemp -d)
trap 'rm -rf "${work:?}"' EXIT
archive=repository-metadata-${AURORA_RELEASE}.tar.gz
curl -fsSL --retry 3 -o "$work/$archive" \
	"https://github.com/aurora-silicon/fedora-aurora/releases/download/${AURORA_RELEASE}/${archive}"
# The pinned sha256 fixes the bytes. The build also checks the signature.
echo "${ARCHIVE_SHA256}  $work/$archive" | sha256sum --check --quiet -
command -v tar >/dev/null || dnf install -y tar >/dev/null
mkdir "$work/repo"
tar -xzf "$work/$archive" -C "$work/repo" --no-same-owner

echo "Aurora release ${AURORA_RELEASE}, ${#ALLOWED[@]} allowlisted packages"
allow=$(
	IFS=,
	echo "${ALLOWED[*]}"
)
bash "$here/check-repository-closure.sh" "$work/repo/45/testing/aarch64" "$allow"
