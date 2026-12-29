#!/usr/bin/env bash

# This file is intended to be sourced by other scripts, not executed directly.

set -euo pipefail

# Do not rely on any of these scripts existing in a specific path
# Make the names as descriptive as possible and everything that uses dnf for package installation/removal should have `packages-` as a prefix.

CONTEXT_PATH="$(realpath "$(dirname "$0")/..")" # should return /run/context
BUILD_SCRIPTS_PATH="$(realpath "$(dirname "$0")")"
SCRIPTS_PATH="$(realpath "$(dirname "$0")/scripts")"
DESKTOP_FLAVOR="${DESKTOP_FLAVOR:-gnome}"
export SCRIPTS_PATH
export DESKTOP_FLAVOR

# shellcheck source=build_scripts/lib/platform.sh
source "$(realpath "$(dirname "${BASH_SOURCE[0]}")")/lib/platform.sh"
tunaos_detect_platform
# shellcheck source=build_scripts/lib/tunaos-repo.sh
source "$(realpath "$(dirname "${BASH_SOURCE[0]}")")/lib/tunaos-repo.sh"
if [[ -d /run/context && "$(id -u)" == 0 ]]; then
	tunaos_repo_activate / >&2
fi
_ci_dnf_bin="$(realpath "$(dirname "${BASH_SOURCE[0]}")")/ci-dnf-bin"
_ci_dnf_cache="${TUNAOS_CI_DNF_CACHEDIR:-/run/ci-dnf-cache}"
while [[ "${_ci_dnf_cache}" != "/" && "${_ci_dnf_cache}" == */ ]]; do
	_ci_dnf_cache="${_ci_dnf_cache%/}"
done
_ci_dnf_mountinfo="${TUNAOS_CI_DNF_MOUNTINFO:-/proc/self/mountinfo}"
_ci_dnf_mounted=false
if [[ -n "${_ci_dnf_cache}" && -d "${_ci_dnf_cache}" && -x "${_ci_dnf_bin}/dnf" && -r "${_ci_dnf_mountinfo}" ]]; then
	while IFS=' ' read -r _ _ _ _ _ci_dnf_mnt _ || [[ -n "${_ci_dnf_mnt:-}" ]]; do
		if [[ "${_ci_dnf_mnt:-}" == "${_ci_dnf_cache}" ]]; then
			_ci_dnf_mounted=true
			break
		fi
	done <"${_ci_dnf_mountinfo}"
fi
if [[ "${_ci_dnf_mounted}" == true ]]; then
	case ":${PATH}:" in
	*":${_ci_dnf_bin}:"*) ;;
	*) export PATH="${_ci_dnf_bin}:${PATH}" ;;
	esac
fi
unset _ci_dnf_bin _ci_dnf_cache _ci_dnf_mountinfo _ci_dnf_mounted _ci_dnf_mnt

detected_os() {
	echo "Detected OS:"
	if [ "$IS_FEDORA" = true ]; then
		echo "  Fedora"
	fi
	if [ "$IS_RHEL" = true ]; then
		echo "  RHEL"
	fi
	if [ "$IS_ALMALINUX" = true ]; then
		echo "  AlmaLinux"
	fi
	if [ "$IS_ALMALINUXKITTEN" = true ]; then
		echo "  AlmaLinux-Kitten"
	fi
	if [ "$IS_CENTOS" = true ]; then
		echo "  CentOS"
	fi
	if [ "$IS_UBUNTU" = true ]; then
		echo "  Ubuntu"
	fi
	if [ "$IS_DEBIAN" = true ]; then
		echo "  Debian"
	fi
	echo "  Package manager: ${PKG_MGR}"
}

is_x86_64_v2() {
	# Check if the kernel package ends with x86_64_v2 to determine v2 architecture
	if rpm -q kernel 2>/dev/null | grep -q "x86_64_v2$"; then
		return 0
	else
		return 1
	fi
}

print_debug_info() {
	detected_os
	echo "IMAGE_NAME: $IMAGE_NAME"
	cat /etc/os-release
	cat /usr/share/ublue-os/image-info.json || true
}

run_buildscripts_for() {
	WHAT=$1
	shift
	local override_path="${BUILD_SCRIPTS_PATH}/overrides/$WHAT"
	if [ ! -d "$override_path" ]; then
		echo "No build script overrides for '$WHAT', skipping."
		return 0
	fi
	# Complex "find" expression here since there might not be any overrides
	find "$override_path" -maxdepth 1 -iname "*-*.sh" -type f -print0 | sort --zero-terminated --sort=human-numeric | while IFS= read -r -d $'\0' script; do
		if [ "${CUSTOM_NAME:-}" != "" ]; then
			WHAT=$CUSTOM_NAME
		fi
		printf "::group:: ===$WHAT-%s===\n" "$(basename "$script")"
		"$(realpath "$script")"
		printf "::endgroup::\n"
	done
}

copy_systemfiles_for() {
	WHAT=$1
	shift
	local override_path="${CONTEXT_PATH}/overrides/$WHAT"
	DISPLAY_NAME=$WHAT
	if [ "${CUSTOM_NAME:-}" != "" ]; then
		DISPLAY_NAME=$CUSTOM_NAME
	fi
	if [ ! -d "$override_path" ]; then
		echo "No system file overrides for '$WHAT', skipping."
		return 0
	fi
	printf "::group:: ===%s-file-copying===\n" "${DISPLAY_NAME}"
	cp -rvf "$override_path/." / || cp -rf "$override_path/." / || true
	printf "::endgroup::\n"
}

# Reporting stays available through the compatibility facade.
# shellcheck source=build_scripts/lib/reporting.sh
source "$(realpath "$(dirname "${BASH_SOURCE[0]}")")/lib/reporting.sh"

# Package-manager adapters, retries, wishlist accounting and RPM guards live
# behind their own boundary so they can be sourced without image detection.
# shellcheck source=build_scripts/lib/packages.sh
source "$(realpath "$(dirname "${BASH_SOURCE[0]}")")/lib/packages.sh"

# Keep the existing lib.sh API while placing service policy behind its own
# boundary. Consumers continue to source this facade during the migration.
# shellcheck source=build_scripts/lib/service-policy.sh
source "$(realpath "$(dirname "${BASH_SOURCE[0]}")")/lib/service-policy.sh"

# _yq_array — Read YAML array into a bash array variable.
# Usage: _yq_array <array_name> <yq_args...>
_yq_array() {
	local _arr_name="$1"
	shift
	readarray -t "$_arr_name" < <($YQ "$@" 2>/dev/null || true)
}
