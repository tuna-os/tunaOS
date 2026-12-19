#!/bin/sh
# The COSMIC session of Snapper, inside the snap. core-desktop-session-wrapper.sh
# (in the base) runs `/snap/bin/cosmic-desktop-session` for the logged-in user.
#
# This does what `start-cosmic` of cosmic-session 1.12.0 does: the session
# environment, then cosmic-session, which starts cosmic-comp and the shell
# components. The session bus is private to the session (see session.conf):
# the host user bus cannot activate the COSMIC services of this snap.
set -eu

triplet=x86_64-linux-gnu
case "${SNAP_ARCH:-amd64}" in arm64) triplet=aarch64-linux-gnu ;; esac

mkdir -p "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME"
if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ ! -d "$XDG_RUNTIME_DIR" ]; then
	mkdir -m 0700 "$XDG_RUNTIME_DIR"
fi

export XDG_CURRENT_DESKTOP=COSMIC
export XDG_SESSION_DESKTOP=COSMIC
export XDG_SESSION_TYPE=wayland
export _JAVA_AWT_WM_NONREPARENTING=1
export GDK_BACKEND=wayland,x11
export MOZ_ENABLE_WAYLAND=1
export QT_QPA_PLATFORM="wayland;xcb"
export DCONF_PROFILE="$SNAP/usr/share/dconf/profile/cosmic"

# Fonts: the snap's fontconfig, pointed at the snap's fonts.
fc="$XDG_CACHE_HOME/fonts-${SNAP_REVISION:-x}.conf"
if [ ! -s "$fc" ] && [ -f "$SNAP/etc/fonts/fonts.conf" ]; then
	sed -e "s#<dir>/usr/share/fonts</dir>#<dir>$SNAP/usr/share/fonts</dir>#" \
		"$SNAP/etc/fonts/fonts.conf" >"$fc"
fi
if [ -s "$fc" ]; then
	export FONTCONFIG_FILE="$fc"
fi

echo "cosmic-desktop-session: starting cosmic-session (uid $(id -u), runtime ${XDG_RUNTIME_DIR:-unset}, $triplet)"
exec dbus-run-session --config-file="$SNAP/usr/share/cosmic-desktop-session/session.conf" -- cosmic-session
