#!/bin/sh
# The Tuna session of Snapper, inside the snap. core-desktop-session-wrapper.sh
# (in the base) runs `/snap/bin/tuna-desktop-session` for the logged-in user.
#
# The package's session file runs `tuna-session`, which supervises
# tuna-compositor and the shell (tuna-shell-gtk). This runs the same, on a
# private session bus (see session.conf).
set -eu

# tuna-compositor's startup directory guard (user_upgrade::prepare) rejects
# existing XDG tuna/tuna-shell directories whose mode has group or other write
# bits (st_mode & 0o022 != 0). Under Ubuntu's default umask 0002, boot 1
# creates $XDG_CACHE_HOME/tuna (wallpaper cache) with 0775, so boot 2+ exits
# before binding any socket (#6005).
umask 022
mkdir -p "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME"
for dir in \
	"$XDG_CONFIG_HOME" \
	"$XDG_CACHE_HOME" \
	"$XDG_DATA_HOME" \
	"$XDG_STATE_HOME" \
	"$XDG_CONFIG_HOME/tuna" \
	"$XDG_CACHE_HOME/tuna" \
	"$XDG_DATA_HOME/tuna" \
	"$XDG_DATA_HOME/tuna-shell" \
	"$XDG_STATE_HOME/tuna-shell"; do
	if [ -d "$dir" ] && [ ! -L "$dir" ]; then
		chmod go-w "$dir" 2>/dev/null || true
	fi
done
if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ ! -d "$XDG_RUNTIME_DIR" ]; then
	mkdir -m 0700 "$XDG_RUNTIME_DIR"
fi

export XDG_CURRENT_DESKTOP=Tuna:GNOME
export XDG_SESSION_DESKTOP=tuna
export XDG_SESSION_TYPE=wayland
export GDK_BACKEND=wayland,x11
export QT_QPA_PLATFORM="wayland;xcb"
export MOZ_ENABLE_WAYLAND=1

# Fonts: the snap's fontconfig, pointed at the snap's fonts.
fc="$XDG_CACHE_HOME/fonts-${SNAP_REVISION:-x}.conf"
if [ ! -s "$fc" ] && [ -f "$SNAP/etc/fonts/fonts.conf" ]; then
	sed -e "s#<dir>/usr/share/fonts</dir>#<dir>$SNAP/usr/share/fonts</dir>#" \
		"$SNAP/etc/fonts/fonts.conf" >"$fc"
fi
if [ -s "$fc" ]; then
	export FONTCONFIG_FILE="$fc"
fi

if [ ! -f "$XDG_CONFIG_HOME/gtk-4.0/gtk.css" ] && [ -f "$SNAP/etc/xdg/gtk-4.0/gtk.css" ]; then
	mkdir -p "$XDG_CONFIG_HOME/gtk-4.0"
	cp "$SNAP/etc/xdg/gtk-4.0/gtk.css" "$XDG_CONFIG_HOME/gtk-4.0/gtk.css"
fi

echo "tuna-desktop-session: starting tuna-session (uid $(id -u), runtime ${XDG_RUNTIME_DIR:-unset})"
# The compositor names its socket tuna-nested-<pid> by default. snapd lets a
# confined app reach only wayland-<number> (#6005).
exec dbus-run-session --config-file="$SNAP/usr/share/tuna-desktop-session/session.conf" -- \
	tuna-session --socket wayland-0
