#!/bin/sh
# The Pantheon session of Snapper, inside the snap. core-desktop-session-wrapper.sh
# (in the base) runs `/snap/bin/pantheon-desktop-session` for the logged-in
# user.
#
# Upstream, gnome-session starts io.elementary.gala@wayland.service in the
# user manager, which runs `gala`; gala then starts the panel and the dock
# named in io.elementary.desktop.wm.shell. The user manager runs outside
# the snap, so this runs gala directly, on a private session bus (see
# session.conf), with the settings daemon beside it.
set -eu

mkdir -p "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME"
if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ ! -d "$XDG_RUNTIME_DIR" ]; then
	mkdir -m 0700 "$XDG_RUNTIME_DIR"
fi

export XDG_CURRENT_DESKTOP=Pantheon
export XDG_SESSION_DESKTOP=pantheon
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

# elementary's GTK4 stylesheet default lives in /etc/gtk-4.0/settings.ini; copy
# into XDG_CONFIG_HOME too so user-level GTK4 overrides don't miss it.
if [ ! -f "$XDG_CONFIG_HOME/gtk-4.0/settings.ini" ] && [ -f "$SNAP/etc/gtk-4.0/settings.ini" ]; then
	mkdir -p "$XDG_CONFIG_HOME/gtk-4.0"
	cp "$SNAP/etc/gtk-4.0/settings.ini" "$XDG_CONFIG_HOME/gtk-4.0/settings.ini"
fi

echo "pantheon-desktop-session: starting gala (uid $(id -u), runtime ${XDG_RUNTIME_DIR:-unset})"
exec dbus-run-session --config-file="$SNAP/usr/share/pantheon-desktop-session/session.conf" -- \
	sh -c '(i=0; while [ $i -lt 30 ] && [ ! -S "${XDG_RUNTIME_DIR}/wayland-0" ]; do sleep 0.5; i=$((i + 1)); done; [ -S "${XDG_RUNTIME_DIR}/wayland-0" ] && WAYLAND_DISPLAY=wayland-0 io.elementary.settings-daemon) & exec gala'
