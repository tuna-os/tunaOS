#!/bin/bash
# TunaOS System helper: the root service behind the "TunaOS System" app
# (github.com/tuna-os/tuna-system, docs/SYSTEM-GUI.md).
#
# The app is a Flatpak. It cannot run bootc, so it asks this helper over D-Bus.
# polkit decides each request. D-Bus starts the helper on demand and it quits
# after 60 s idle, so there is no unit to enable here.
#
# The helper is a static musl binary, so one release file runs on every base.
# Like install-remora.sh, this is its own script because some bases do not run
# 26-packages-post.sh.
#
# Renovate bumps TUNA_SYSTEM_VERSION and cannot bump the checksums.
# scripts/check-download-checksums.py compares them with the release, and its
# --fix option rewrites them.

set -xeuo pipefail

# renovate: datasource=github-releases depName=tuna-os/tuna-system
TUNA_SYSTEM_VERSION="v0.1.0"
TUNA_SYSTEM_ARCH="$(uname -m)"
# The zeros are not a checksum. v0.1.0 is not released, so no build can pass this
# file until `scripts/check-download-checksums.py --fix` fills in the real ones.
case "${TUNA_SYSTEM_ARCH}" in
x86_64) TUNA_SYSTEM_SHA256="0000000000000000000000000000000000000000000000000000000000000000" ;;
aarch64) TUNA_SYSTEM_SHA256="0000000000000000000000000000000000000000000000000000000000000000" ;;
*)
	echo "ERROR: unsupported TunaOS System architecture: ${TUNA_SYSTEM_ARCH}" >&2
	exit 1
	;;
esac

# Every file the app needs on the host. A file that is not on this list fails the
# build, so a new release cannot add a root file to the image without a review.
TUNA_SYSTEM_FILES=(
	usr/lib/systemd/system/tuna-system-helper.service
	usr/libexec/tuna-system-helper
	usr/share/dbus-1/system-services/org.tunaos.System1.service
	usr/share/dbus-1/system.d/org.tunaos.System1.conf
	usr/share/polkit-1/actions/org.tunaos.System1.policy
)

TUNA_SYSTEM_ROOT="${TUNA_SYSTEM_ROOT:-}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

curl --retry 3 --fail -L \
	"https://github.com/tuna-os/tuna-system/releases/download/${TUNA_SYSTEM_VERSION}/tuna-system-helper-${TUNA_SYSTEM_VERSION#v}-${TUNA_SYSTEM_ARCH}.tar.gz" \
	-o "$work/helper.tar.gz"
printf '%s  %s\n' "${TUNA_SYSTEM_SHA256}" "$work/helper.tar.gz" | sha256sum --check --strict

mkdir "$work/files"
tar -xzf "$work/helper.tar.gz" -C "$work/files" --no-same-owner
diff <(printf '%s\n' "${TUNA_SYSTEM_FILES[@]}") \
	<(cd "$work/files" && find . ! -type d -printf '%P\n' | LC_ALL=C sort)

# Set each mode here. The build's umask must not decide if D-Bus can read a file.
for file in "${TUNA_SYSTEM_FILES[@]}"; do
	mode=0644
	[[ $file == usr/libexec/* ]] && mode=0755
	install -Dm"$mode" "$work/files/$file" "${TUNA_SYSTEM_ROOT}/$file"
done
