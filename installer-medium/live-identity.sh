#!/usr/bin/env bash
# Put the project name into the live layer (fork rebrand, tunaOS#3668).
# Containerfile.live runs this on the cell base, after the payload and live/
# are copied in.
#
# The payload stage builds on a Fedora builder, which does not know which
# project the cell image belongs to. So the launchers, the GNOME helper
# extension and the polkit action write @TUNAOS_PROJECT_NAME@, and this script
# fills it in. The name comes from /usr/share/tunaos/identity-config.env, which
# 90-image-info.sh installs from tunaos.toml [project]. A sibling image that is
# not built by this repository has no such file; its os-release NAME names it.
# LIVE_IDENTITY_ROOT is for the test suite; a build leaves it unset.
set -euo pipefail

root="${LIVE_IDENTITY_ROOT:-}"
identity="${root}/usr/share/tunaos/identity-config.env"
name=""
if [[ -r "${identity}" ]]; then
	name="$(bash -c 'source "$1" && printf %s "${TUNAOS_PROJECT_NAME:-}"' _ "${identity}")"
fi
if [[ -z "${name}" ]]; then
	for release in "${root}/etc/os-release" "${root}/usr/lib/os-release"; do
		[[ -r "${release}" ]] || continue
		name="$(sed -n 's/^NAME=//p' "${release}" | head -n 1 | sed -E 's/^"(.*)"$/\1/')"
		[[ -z "${name}" ]] || break
	done
fi
if [[ -z "${name}" ]]; then
	echo "live-identity: error: no project name in ${identity#"${root}"} or os-release NAME" >&2
	exit 1
fi

# The places the live layer names the project. A path that the image does not
# have is skipped.
places=()
for place in /etc/xdg/autostart /usr/share/applications /usr/share/gnome-shell/extensions \
	/usr/share/polkit-1/actions /usr/lib/systemd/user /usr/lib/medium-live /usr/share/medium-live; do
	[[ -d "${root}${place}" ]] && places+=("${root}${place}")
done
((${#places[@]})) || exit 0

replacement="$(printf '%s' "${name}" | sed 's/[\\&|]/\\&/g')"
while IFS= read -r -d '' file; do
	sed -i "s|@TUNAOS_PROJECT_NAME@|${replacement}|g" "${file}"
done < <(grep -rlZF '@TUNAOS_PROJECT_NAME@' "${places[@]}" || true)

if leftover="$(grep -rlF '@TUNAOS_PROJECT_NAME@' "${places[@]}")"; then
	echo "live-identity: error: unrendered @TUNAOS_PROJECT_NAME@ in: ${leftover//$'\n'/ }" >&2
	exit 1
fi
echo "live-identity: the live layer names ${name}"
