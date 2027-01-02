#!/usr/bin/env bash
# Write down which login screen this image ships, for the boot-time repair
# after a switch from another desktop (usr/lib/systemd/system-generators/
# tunaos-login-screen and usr/libexec/tunaos/login-screen-repair).
#
# Run after the desktop's login screen is enabled. Safe to run again: the last
# run wins. An image with no login screen gets no record.
#
# TUNAOS_ROOT records another tree (tests and the switch test).
set -euo pipefail

root="${TUNAOS_ROOT:-}"
link="$root/etc/systemd/system/display-manager.service"
state="$root/usr/lib/tunaos"
units="$root/usr/lib/systemd/system"

rm -f "$state/display-manager" "$state/default-display-manager"
[[ -L "$link" ]] || exit 0
target=$(readlink "$link")
[[ "$target" != /dev/null ]] || exit 0
unit=${target##*/}
# Debian's gdm3.service is itself a link to gdm.service.
if [[ -L "$units/$unit" ]]; then unit=$(basename "$(readlink "$units/$unit")"); fi
if [[ ! -f "$units/$unit" ]]; then
	echo "record-login-screen: display-manager.service points at ${target}, which is not installed" >&2
	exit 1
fi

install -d "$state"
printf '%s\n' "$unit" >"$state/display-manager"
if [[ -f "$root/etc/X11/default-display-manager" ]]; then
	install -m0644 "$root/etc/X11/default-display-manager" "$state/default-display-manager"
fi

# Declare greeter accounts that only a package script created, so that
# systemd-sysusers can create them on a machine that switched in.
conf="$root/usr/lib/sysusers.d/zz-tunaos-login-screen.conf"
rm -f "$conf"
for user in gdm gdm3 Debian-gdm sddm plasmalogin lightdm greetd _greetd greeter cosmic-greeter dms-greeter; do
	line=$(awk -F: -v u="$user" '$1 == u' "$root/etc/passwd" 2>/dev/null || true)
	[[ -n "$line" ]] || continue
	if grep -qsE "^u!?[[:space:]]+\"?${user}\"?([[:space:]]|\$)" "$root"/usr/lib/sysusers.d/*.conf; then
		continue
	fi
	IFS=: read -r _ _ uid _ gecos home shell <<<"$line"
	install -d "$root/usr/lib/sysusers.d"
	printf 'u %s %s "%s" %s %s\n' "$user" "$uid" "${gecos//\"/}" "${home:--}" "${shell:--}" >>"$conf"
	# Groups it was added to, such as video for the greeter.
	while IFS=: read -r group _ _ members; do
		if [[ ",${members}," == *",${user},"* ]]; then
			printf 'm %s %s\n' "$user" "$group" >>"$conf"
		fi
	done <"$root/etc/group"
done

echo "record-login-screen: $unit"
