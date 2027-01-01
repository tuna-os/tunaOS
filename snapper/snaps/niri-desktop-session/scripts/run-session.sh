#!/bin/sh
# The Niri session of Snapper, inside the snap. core-desktop-session-wrapper.sh
# (in the base) runs `/snap/bin/niri-desktop-session` for the logged-in user.
#
# niri's own niri-session starts niri.service in the user manager; that
# manager runs outside the snap. So this runs `niri --session` directly, on
# a private session bus (see session.conf), with the default configuration
# of niri 26.04 on first start. That configuration starts waybar and binds
# alacritty, which this snap does not carry: foot replaces alacritty.
set -eu

mkdir -p "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME"
if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ ! -d "$XDG_RUNTIME_DIR" ]; then
	mkdir -m 0700 "$XDG_RUNTIME_DIR"
fi

export XDG_CURRENT_DESKTOP=niri
export XDG_SESSION_DESKTOP=niri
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

config="$XDG_CONFIG_HOME/niri/config.kdl"
if [ ! -f "$config" ]; then
	mkdir -p "$(dirname "$config")"
	sed -e 's/"alacritty"/"foot"/g' -e 's/: alacritty"/: foot"/g' \
		"$SNAP/usr/share/niri/default-config.kdl" >"$config"
	# The installer of the live medium gets the whole screen: niri opens a new
	# window as a column half as wide. An installed system has no such program.
	cat >>"$config" <<'RULE'
window-rule {
    match app-id=r#"^org\.tunaos\.InstallerNiri$"#
    open-fullscreen true
    focus-ring { off; }
    border { off; }
}
RULE
	# An include, not a copy: niri refuses a second `layout` or
	# `hotkey-overlay` section in one file ("duplicate node"), and merges the
	# sections of an included one. The snap's layout binds /usr/share/niri.
	if [ -f /usr/share/niri/branding.kdl ]; then
		echo 'include "/usr/share/niri/branding.kdl"' >>"$config"
	fi
fi
for rel in waybar/config.jsonc waybar/style.css fuzzel/fuzzel.ini mako/config; do
	if [ ! -f "$XDG_CONFIG_HOME/$rel" ] && [ -f "$SNAP/etc/xdg/$rel" ]; then
		mkdir -p "$XDG_CONFIG_HOME/$(dirname "$rel")"
		cp "$SNAP/etc/xdg/$rel" "$XDG_CONFIG_HOME/$rel"
	fi
done

echo "niri-desktop-session: starting niri --session (uid $(id -u), runtime ${XDG_RUNTIME_DIR:-unset})"
exec dbus-run-session --config-file="$SNAP/usr/share/niri-desktop-session/session.conf" -- \
	niri --session --config "$config"
