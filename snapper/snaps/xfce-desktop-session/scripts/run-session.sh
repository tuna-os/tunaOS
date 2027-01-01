#!/bin/sh
# The Xfce session of Snapper, inside the snap. core-desktop-session-wrapper.sh
# (in the base) runs `/snap/bin/xfce-desktop-session` for the logged-in user.
#
# This does what `startxfce4 --wayland` of xfce4-session 4.20.4 does: the
# Wayland environment, Xfce's labwc configuration in the user's config
# directory, then labwc running xfce4-session. The session bus is private to
# the session (see session.conf): the host user bus cannot activate the Xfce
# services of this snap.
set -eu

triplet=x86_64-linux-gnu
case "${SNAP_ARCH:-amd64}" in arm64) triplet=aarch64-linux-gnu ;; esac

mkdir -p "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME"
if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ ! -d "$XDG_RUNTIME_DIR" ]; then
	mkdir -m 0700 "$XDG_RUNTIME_DIR"
fi
if command -v xdg-user-dirs-update >/dev/null 2>&1; then
	xdg-user-dirs-update || true
fi

export XDG_CURRENT_DESKTOP=XFCE
export XDG_SESSION_DESKTOP=xfce
export XDG_SESSION_TYPE=wayland
export DESKTOP_SESSION=xfce
export GDK_BACKEND=wayland,x11
export QT_QPA_PLATFORM=wayland
export MOZ_ENABLE_WAYLAND=1

# Sources of accesses that strict confinement denies (run 52963358121, #5608):
# ICE writes ~/.ICEauthority by default, a dot file the `home` plug leaves out,
# and labwc's activation update also runs `systemctl --user`. --startup below
# does the D-Bus half of that update, for the services of the private bus.
export ICEAUTHORITY="${XDG_RUNTIME_DIR:-$XDG_CACHE_HOME}/ICEauthority"
export LABWC_UPDATE_ACTIVATION_ENV=0

# The image loader cache, with the loaders of this snap (the package
# postinst that writes it does not run for stage-packages).
loaders="$SNAP/usr/lib/$triplet/gdk-pixbuf-2.0/2.10.0/loaders"
cache="$XDG_CACHE_HOME/gdk-pixbuf-loaders-${SNAP_REVISION:-x}.cache"
if [ ! -s "$cache" ] && [ -d "$loaders" ]; then
	if "$SNAP/usr/lib/$triplet/gdk-pixbuf-2.0/gdk-pixbuf-query-loaders" "$loaders"/*.so >"$cache.tmp" 2>/dev/null; then
		mv "$cache.tmp" "$cache"
	else
		rm -f "$cache.tmp"
	fi
fi
[ -s "$cache" ] && export GDK_PIXBUF_MODULE_FILE="$cache"

# Fonts: the snap's fontconfig, pointed at the snap's fonts.
fc="$XDG_CACHE_HOME/fonts-${SNAP_REVISION:-x}.conf"
if [ ! -s "$fc" ] && [ -f "$SNAP/etc/fonts/fonts.conf" ]; then
	sed -e "s#<dir>/usr/share/fonts</dir>#<dir>$SNAP/usr/share/fonts</dir>#" \
		"$SNAP/etc/fonts/fonts.conf" >"$fc"
fi
[ -s "$fc" ] && export FONTCONFIG_FILE="$fc"

# Xfce's labwc configuration (startxfce4 --wayland copies the same files).
labwc_dir="$XDG_CONFIG_HOME/xfce4/labwc"
mkdir -p "$labwc_dir"
[ -f "$labwc_dir/rc.xml" ] || cp "$SNAP/usr/share/xfce4/labwc/labwc-rc.xml" "$labwc_dir/rc.xml"
if [ ! -f "$labwc_dir/environment" ]; then
	# The shipped file names the layout "en", which is no XKB layout;
	# startxfce4 replaces it with the system keymap.
	layout="$(sed -n 's/^XKBLAYOUT="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' /etc/default/keyboard 2>/dev/null | head -1)"
	sed -e "s|^XKB_DEFAULT_LAYOUT=.*|XKB_DEFAULT_LAYOUT=${layout:-us}|" \
		"$SNAP/usr/share/xfce4/labwc/labwc-environment" >"$labwc_dir/environment"
fi

# Seed branded GTK3 accent overrides when the user config has none.
if [ ! -f "$XDG_CONFIG_HOME/gtk-3.0/gtk.css" ] && [ -f "$SNAP/etc/xdg/gtk-3.0/gtk.css" ]; then
	mkdir -p "$XDG_CONFIG_HOME/gtk-3.0"
	cp "$SNAP/etc/xdg/gtk-3.0/gtk.css" "$XDG_CONFIG_HOME/gtk-3.0/gtk.css"
fi

echo "xfce-desktop-session: starting labwc + xfce4-session (uid $(id -u), runtime ${XDG_RUNTIME_DIR:-unset})"
# libseat logs nothing when it cannot read the session or connect to the system
# bus: labwc only says "failed to open seat: Permission denied" (run
# 52425515838, #5608). Try both here, so the journal names the one refused.
head -c 0 "/run/systemd/sessions/${XDG_SESSION_ID:-unset}" ||
	echo "xfce-desktop-session: cannot read session ${XDG_SESSION_ID:-unset}" >&2
dbus-send --system --print-reply --dest=org.freedesktop.login1 /org/freedesktop/login1 \
	org.freedesktop.login1.Manager.GetSession "string:${XDG_SESSION_ID:-unset}" >/dev/null ||
	echo "xfce-desktop-session: cannot ask logind over the system bus" >&2
exec dbus-run-session --config-file="$SNAP/usr/share/xfce-desktop-session/session.conf" -- \
	labwc --config-dir "$labwc_dir" --config "$labwc_dir/rc.xml" \
	--startup "dbus-update-activation-environment DISPLAY WAYLAND_DISPLAY XDG_CURRENT_DESKTOP XCURSOR_SIZE XCURSOR_THEME XDG_SESSION_TYPE LABWC_PID LABWC_VER" \
	--session xfce4-session
