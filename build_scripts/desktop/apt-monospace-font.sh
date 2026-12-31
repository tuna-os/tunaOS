#!/usr/bin/env bash
# Keep the GNOME terminal font monospaced on Debian and Ubuntu (tunaOS#5970).
#
# projectbluefin/common's zz0-bluefin-modifications.gschema.override sets
# monospace-font-name to "Adwaita Mono 11" on every GNOME image. Debian and
# Ubuntu do not package that font: fonts-adwaita 51.0+dfsg-1 (sid) and
# 49.0+dfsg-2 (resolute) hold documentation and depend on fonts-adwaita-sans,
# which holds only Adwaita Sans; trixie has neither. fontconfig then answers
# with a proportional font and the terminal shows wide gaps between letters.
#
# Debian's own gsettings-desktop-schemas sets "Monospace 11" for this reason
# (10_gsettings-desktop-schemas.gschema.override). Overrides apply in filename
# order, so zz0-bluefin wins over it; this file sorts after zz0 and restores it.
# Ubuntu's session keeps "Ubuntu Sans Mono 11": its [..interface:ubuntu]
# section beats a plain section in any file.
#
# install-desktop.sh SOURCES this script, so it must not exit.
# Tests: TUNAOS_FONT_ROOT writes under another root and skips the dpkg guard.

apt_monospace_font() {
	local root="${TUNAOS_FONT_ROOT:-}"
	local schemas="${root}/usr/share/glib-2.0/schemas"

	if [[ -z "$root" ]] && ! command -v dpkg-query >/dev/null 2>&1; then
		return 0
	fi
	cat >"${schemas}/zz1-tunaos-monospace.gschema.override" <<'EOF'
# Written by build_scripts/desktop/apt-monospace-font.sh (tunaOS#5970).
[org.gnome.desktop.interface]
monospace-font-name='Monospace 11'
EOF
	glib-compile-schemas "$schemas"
	echo "terminal font: Monospace 11 (Debian and Ubuntu have no Adwaita Mono package)"
}
apt_monospace_font
