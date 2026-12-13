#!/bin/bash
# rpak — parallel extra-data Flatpak CLI wrapper (github.com/flatpark/rpak).
#
# MIT licensed (flatpark/rpak#1 resolved in commit 34a4f7d / v0.1.1).
# Installed alongside the real Flatpak engine (/usr/bin/flatpak stays intact
# for GUI stores, system services, offline builds, and rpak itself).
#
# The binary is static Go (CGO_ENABLED=0) and works on every base
# (dnf/zypper/pacman/apt/portage/apk), so there is nothing distro-specific to
# guard here.
#
# The version is pinned to an immutable release tag (never /latest) for
# reproducible image builds, and the binary is checked against a pinned sha256
# before installation. scripts/check-download-checksums.py verifies these
# checksums against the pinned release's published SHA256SUMS on PRs and on
# the nightly schedule, and renovate.json holds flatpark/rpak with
# automerge=false.

set -xeuo pipefail

# renovate: datasource=github-releases depName=flatpark/rpak
RPAK_VERSION="v0.5.2"
RPAK_ARCH="$(uname -m | sed 's/x86_64/amd64/;s/aarch64/arm64/')"
case "${RPAK_ARCH}" in
amd64) RPAK_SHA256="bd64ab4a82271483bc5adba8c077e85b9578bbe8710d2707c468e772e254fb41" ;;
arm64) RPAK_SHA256="012ca404f2d77f08c6eafaa80cbe2a1dca7c6627f2806eaf229c19bfb5e521b3" ;;
*)
	echo "ERROR: unsupported rpak architecture: ${RPAK_ARCH}" >&2
	exit 1
	;;
esac

RPAK_ROOT="${RPAK_ROOT:-/}"
RPAK_DOWNLOADS_DIR="${DOWNLOADS_DIR:-/var/tmp/tunaos-downloads}"
mkdir -p "$RPAK_DOWNLOADS_DIR"

curl --retry 3 --fail -L \
	"https://github.com/flatpark/rpak/releases/download/${RPAK_VERSION}/rpak-linux-${RPAK_ARCH}" \
	-o "$RPAK_DOWNLOADS_DIR/rpak"
printf '%s  %s\n' "${RPAK_SHA256}" "$RPAK_DOWNLOADS_DIR/rpak" | sha256sum --check --strict
install -Dm0755 "$RPAK_DOWNLOADS_DIR/rpak" "${RPAK_ROOT%/}/usr/bin/rpak"
rm "$RPAK_DOWNLOADS_DIR/rpak"
# Drop the directory when empty so a standalone run leaves nothing in /var/tmp
# for `bootc container lint` var-tmpfiles (tunaOS#4379).
rmdir --ignore-fail-on-non-empty "$RPAK_DOWNLOADS_DIR"

# Treat the downloaded binary as an image contract, not merely a successful
# HTTP transfer: this proves the installed binary executes on the target arch.
"${RPAK_ROOT%/}/usr/bin/rpak" --help | grep -Fq 'Usage: rpak COMMAND [flatpak options and arguments...]'

install -d \
	"${RPAK_ROOT%/}/usr/share/bash-completion/completions" \
	"${RPAK_ROOT%/}/usr/share/zsh/site-functions" \
	"${RPAK_ROOT%/}/usr/share/fish/vendor_completions.d"
"${RPAK_ROOT%/}/usr/bin/rpak" completion bash >"${RPAK_ROOT%/}/usr/share/bash-completion/completions/rpak"
"${RPAK_ROOT%/}/usr/bin/rpak" completion zsh >"${RPAK_ROOT%/}/usr/share/zsh/site-functions/_rpak"
"${RPAK_ROOT%/}/usr/bin/rpak" completion fish >"${RPAK_ROOT%/}/usr/share/fish/vendor_completions.d/rpak.fish"

install -d "${RPAK_ROOT%/}/usr/share/tunaos/experience-contracts"
printf 'version=%s\nvalidated_at_build=true\n' "${RPAK_VERSION}" \
	>"${RPAK_ROOT%/}/usr/share/tunaos/experience-contracts/rpak"
