#!/usr/bin/env bash
# greetd greeter account contract: the account /etc/greetd/config.toml runs
# the greeter as exists, and it is in group video.
#
# greetd starts the greeter (cage with gtkgreet) as that account. Without the
# account greetd exits at startup ("unable to get user info"). Without video
# the greeter cannot open the DRM device. Wolfi runs no systemd-sysusers when
# a package is installed, so the greetd recipe applies its own sysusers entry
# (tunaos-packages #1203). wolffish:xfce stopped at "no greetd greeter account
# found" before that (build-wolffish run 47890637345, tunaOS#5352).
#
# An image with no /etc/greetd/config.toml has no greetd and passes.
#
# USAGE
#   verify-greetd-greeter-account.sh [--root DIR]
#
# Output, one line:
#   TUNAOS_GREETD_ACCOUNT_OK user=<name>
#   TUNAOS_GREETD_ACCOUNT_SKIP reason=no-greetd-config
#   TUNAOS_GREETD_ACCOUNT_FAIL user=<name> reason=<no-user|not-in-video|no-user-line>

set -euo pipefail

root=""
while (($#)); do
	case "$1" in
	--root)
		root="${2:?--root needs a directory}"
		shift 2
		;;
	*)
		echo "usage: $0 [--root DIR]" >&2
		exit 2
		;;
	esac
done

config="${root}/etc/greetd/config.toml"
if [[ ! -f "$config" ]]; then
	echo "TUNAOS_GREETD_ACCOUNT_SKIP reason=no-greetd-config"
	exit 0
fi

# The [default_session] user. greetd's TOML is flat: take the first user line.
user="$(sed -n -E 's/^[[:space:]]*user[[:space:]]*=[[:space:]]*"([^"]+)".*/\1/p' "$config" | head -n1)"
if [[ -z "$user" ]]; then
	echo "TUNAOS_GREETD_ACCOUNT_FAIL user= reason=no-user-line"
	exit 1
fi

if ! grep -q "^${user}:" "${root}/etc/passwd"; then
	echo "TUNAOS_GREETD_ACCOUNT_FAIL user=${user} reason=no-user"
	exit 1
fi

# Membership: a member listed on the video line, or video as the primary group.
video_line="$(grep -E '^video:' "${root}/etc/group" || true)"
video_gid="$(cut -d: -f3 <<<"$video_line")"
members=",$(cut -d: -f4 <<<"$video_line"),"
primary_gid="$(grep "^${user}:" "${root}/etc/passwd" | cut -d: -f4)"
if [[ -z "$video_line" ]] || { [[ "$members" != *",${user},"* ]] && [[ "$primary_gid" != "$video_gid" ]]; }; then
	echo "TUNAOS_GREETD_ACCOUNT_FAIL user=${user} reason=not-in-video"
	exit 1
fi

echo "TUNAOS_GREETD_ACCOUNT_OK user=${user}"
