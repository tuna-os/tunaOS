#!/bin/sh
# The Tuna session of Snapper, inside the snap. core-desktop-session-wrapper.sh
# (in the base) runs `/snap/bin/tuna-desktop-session` for the logged-in user.
#
# The package's session file runs `tuna-session`, which supervises
# tuna-compositor and the shell (tuna-shell-gtk). This runs the same, on a
# private session bus (see session.conf).
set -eu

mkdir -p "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME"
if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ ! -d "$XDG_RUNTIME_DIR" ]; then
	mkdir -m 0700 "$XDG_RUNTIME_DIR"
fi

export XDG_CURRENT_DESKTOP=Tuna:GNOME
export XDG_SESSION_DESKTOP=tuna
export XDG_SESSION_TYPE=wayland
export GDK_BACKEND=wayland,x11
export QT_QPA_PLATFORM="wayland;xcb"
export MOZ_ENABLE_WAYLAND=1

# Strict confinement denies both (#5608, see the record in docs): the host's
# systemctl, and the loader cache of the GNOME runtime that the environment
# of the display manager names.
export PATH="$SNAP/usr/libexec/tuna-desktop-session/bin:$PATH"
unset GDK_PIXBUF_MODULE_FILE

# The lock screen asks PAM for `tuna-lock`, whose file only includes `login`.
# That file is inside the snap, and PAM reads the host's /etc/pam.d.
export TUNA_PAM_SERVICE=login

# Fonts: the snap's fontconfig, pointed at the snap's fonts.
fc="$XDG_CACHE_HOME/fonts-${SNAP_REVISION:-x}.conf"
if [ ! -s "$fc" ] && [ -f "$SNAP/etc/fonts/fonts.conf" ]; then
	sed -e "s#<dir>/usr/share/fonts</dir>#<dir>$SNAP/usr/share/fonts</dir>#" \
		"$SNAP/etc/fonts/fonts.conf" >"$fc"
fi
if [ -s "$fc" ]; then
	export FONTCONFIG_FILE="$fc"
fi

echo "tuna-desktop-session: starting tuna-session (uid $(id -u), runtime ${XDG_RUNTIME_DIR:-unset})"
# The compositor names its socket tuna-nested-<pid> by default. snapd lets a
# confined app reach only wayland-<number> (#6005).
exec dbus-run-session --config-file="$SNAP/usr/share/tuna-desktop-session/session.conf" -- \
	tuna-session --socket wayland-0
