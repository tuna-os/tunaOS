#!/usr/bin/env bash
# The tunaOS package repositories during a build: GHCR, through a local shim.
#
# repo.tunaos.org is gone. Its R2 bucket and DNS record were removed on
# 2026-12-19. Every file it served is in a public GHCR artifact,
# ghcr.io/tuna-os/tunaos-repo/<prefix> (docs/adr/0019-packages-from-ghcr.md).
# scripts/build-image-inner.sh runs scripts/ghcr-repo-shim.py on the build
# host and maps TUNAOS_REPO_BUILD_HOST to it with --add-host. A RUN step reads
# the same paths as before, over HTTP, from that shim.
#
# Config (tunaos.toml, the heredocs below) keeps the canonical
# https://repo.tunaos.org/ URLs: they name a repository, and tests pin them.
# Writers map them with tunaos_repo_url as they write a repo file. Signature
# checks do not change: gpgcheck=1, Signed-By, SigLevel Required and
# verify-signature still apply, and the shim serves /public.gpg only if it
# equals the committed experiences/tuna/tideforge-public.gpg.
#
# Containerfile.final runs `tunaos-repo.sh restore`, which writes the
# canonical URL back into every shipped repo file, so a published image
# carries the same repo definitions it did before the move.
#
# lib.sh calls tunaos_repo_activate inside a build (root, with /run/context),
# so repo files a base image already ships read GHCR as well.
#
# Source this file, or run it as `tunaos-repo.sh restore [ROOT]`.

TUNAOS_REPO_URL="https://repo.tunaos.org/"
TUNAOS_REPO_BUILD_HOST="tunaos-repo.internal"
TUNAOS_REPO_BUILD_PORT="8735"
TUNAOS_REPO_BUILD_URL="http://${TUNAOS_REPO_BUILD_HOST}:${TUNAOS_REPO_BUILD_PORT}/"

# True when this build has the shim: build-image-inner.sh maps
# TUNAOS_REPO_BUILD_HOST with --add-host. Other builds of these scripts (the
# custom overlay, a plain podman build) keep the canonical URLs, so nothing
# they ship names a host that exists only during our builds.
# TUNAOS_REPO_SHIM_PRESENT=1 or 0 overrides the lookup (tests).
tunaos_repo_shim_present() {
	case "${TUNAOS_REPO_SHIM_PRESENT:-}" in
	1) return 0 ;;
	0) return 1 ;;
	esac
	getent hosts "${TUNAOS_REPO_BUILD_HOST}" >/dev/null 2>&1
}

# repo_gpgcheck for repository URL $1. 1 only in a qualification build of the
# signed hummingbird index (build-image-inner.sh adds the marker host): the
# mirror that production builds read is not checked here.
tunaos_repo_metadata_gpgcheck() {
	if [[ "$1" == "${TUNAOS_REPO_URL}hummingbird/20251124-"* ]] &&
		getent hosts tunaos-repo-signed.internal >/dev/null 2>&1; then
		echo 1
	else
		echo 0
	fi
}

# Print URL $1, mapped to the build shim if it names repo.tunaos.org.
tunaos_repo_url() {
	local url="$1"
	if [[ "${url}" == "${TUNAOS_REPO_URL}"* ]] && tunaos_repo_shim_present; then
		printf '%s%s\n' "${TUNAOS_REPO_BUILD_URL}" "${url#"${TUNAOS_REPO_URL}"}"
	else
		printf '%s\n' "${url}"
	fi
}

# Filter stdin: map every repo.tunaos.org URL to the build shim.
tunaos_repo_filter() {
	if tunaos_repo_shim_present; then
		sed "s|${TUNAOS_REPO_URL}|${TUNAOS_REPO_BUILD_URL}|g"
	else
		cat
	fi
}

# Replace URL prefix $2 with $3 in the repo configs under ROOT $1.
_tunaos_repo_rewrite() {
	local root="${1%/}" from="$2" to="$3" f
	local -a files=()
	shopt -s nullglob
	files+=("${root}"/etc/yum.repos.d/*.repo "${root}"/etc/zypp/repos.d/*.repo)
	files+=("${root}"/usr/etc/zypp/repos.d/*.repo)
	files+=("${root}"/etc/apt/sources.list.d/* "${root}"/etc/apt/sources.list)
	files+=("${root}"/etc/pacman.conf "${root}"/etc/portage/binrepos.conf/*)
	shopt -u nullglob
	for f in "${files[@]}"; do
		[[ -f "${f}" ]] || continue
		if grep -qF "${from}" "${f}"; then
			sed -i "s|${from}|${to}|g" "${f}"
			echo "tunaos-repo: ${from} -> ${to} in ${f#"${root}"}"
		fi
	done
}

# Point repo files that a base image already ships (an overlay or chained
# build starts FROM a published image) at the build shim.
tunaos_repo_activate() {
	tunaos_repo_shim_present || return 0
	_tunaos_repo_rewrite "${1:-/}" "${TUNAOS_REPO_URL}" "${TUNAOS_REPO_BUILD_URL}"
}

# Write the canonical URL back into the repo configs under ROOT (default /).
tunaos_repo_restore() {
	_tunaos_repo_rewrite "${1:-/}" "${TUNAOS_REPO_BUILD_URL}" "${TUNAOS_REPO_URL}"
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
	set -euo pipefail
	case "${1:-}" in
	restore) tunaos_repo_restore "${2:-/}" ;;
	*)
		echo "usage: $0 restore [ROOT]" >&2
		exit 2
		;;
	esac
fi
