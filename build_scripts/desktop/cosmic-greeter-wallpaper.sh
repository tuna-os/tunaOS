#!/usr/bin/env bash
# Give cosmic-greeter the TunaOS wallpaper before a user's first login.
#
# cosmic-greeter reads one source for its background: the cosmic-bg state of
# each user, matched by output name (cosmic-greeter daemon/src/lib.rs
# load_config_as_user, src/common.rs update_wallpapers). cosmic-bg writes that
# state in the first session. Until then the greeter draws an image compiled
# into its binary, and no system file changes that (tunaOS#5978). So this
# writes the state, as cosmic-bg would, for each user and each output.
#
# cosmic-set-branding.sh installs it, and it runs before each greeter start. A
# state that names any other background is the user's choice and stays. Each
# file is written as its user, so a link in a home directory leads nowhere
# that the user cannot write.
#
#   cosmic-greeter-wallpaper                      # every login user (root)
#   cosmic-greeter-wallpaper --user <output>...   # the current user's $HOME

set -euo pipefail

WALLPAPER=/usr/share/backgrounds/tunaos/tunaos-default.jpg

seed_user() { # <output>...
	umask 077
	local dir="${HOME}/.local/state/cosmic/com.system76.CosmicBackground/v1"
	local file="${dir}/wallpapers" state="" output tmp
	local -a outputs=("$@")
	if [[ -s "$file" ]]; then
		state="$(tr -d '[:space:]' <"$file")"
		if [[ "$state" == *"Color("* ]] ||
			grep -o 'Path("[^"]*")' <<<"$state" | grep -qvxF "Path(\"${WALLPAPER}\")"; then
			return 0
		fi
		# Keep the names of outputs that are not connected now.
		while read -r output; do
			outputs+=("$output")
		done < <(grep -oE '\("[^"]+",Path\(' <<<"$state" | cut -d'"' -f2)
	fi
	mkdir -p "$dir"
	tmp="$(mktemp "${file}.XXXXXX")"
	{
		echo "["
		printf '%s\n' "${outputs[@]}" | sort -u | while read -r output; do
			printf '    ("%s", Path("%s")),\n' "$output" "$WALLPAPER"
		done
		echo "]"
	} >"$tmp"
	if [[ -s "$file" ]] && cmp -s "$tmp" "$file"; then
		rm -f "$tmp"
		return 0
	fi
	mv -f "$tmp" "$file"
	if command -v restorecon >/dev/null 2>&1; then
		restorecon -R "${HOME}/.local" 2>/dev/null || true
	fi
}

if [[ "${1:-}" == --user ]]; then
	shift
	seed_user "$@"
	exit 0
fi

# The kernel's connector names are the compositor's output names: card1-eDP-1
# is eDP-1.
outputs=()
for connector in "${TUNAOS_DRM_DIR:-/sys/class/drm}"/card*-*; do
	[[ -e "$connector" ]] || continue
	name="${connector##*/}"
	name="${name#card*-}"
	[[ "$name" == Writeback-* ]] || outputs+=("$name")
done
if [[ "${#outputs[@]}" -eq 0 ]]; then
	echo "cosmic-greeter-wallpaper: no display output found"
	exit 0
fi

self="$(realpath "$0")"
login_defs() { # <key> <default>
	local value
	value="$(awk -v key="$1" '$1 == key { print $2 }' /etc/login.defs 2>/dev/null || true)"
	echo "${value:-$2}"
}
uid_min="$(login_defs UID_MIN 1000)"
uid_max="$(login_defs UID_MAX 60000)"

while IFS=: read -r user _ uid gid _ home shell; do
	[[ "$uid" -ge "$uid_min" && "$uid" -le "$uid_max" && -d "$home" ]] || continue
	[[ "$shell" != */nologin && "$shell" != */false ]] || continue
	setpriv --reuid="$uid" --regid="$gid" --init-groups \
		env -i HOME="$home" PATH=/usr/bin:/bin:/usr/sbin:/sbin \
		"$self" --user "${outputs[@]}" ||
		echo "cosmic-greeter-wallpaper: could not write the state of ${user}" >&2
done < <(getent passwd)
