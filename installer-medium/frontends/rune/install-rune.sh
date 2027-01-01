#!/usr/bin/env bash
# Shared by the installers on Rune (tuna-os/installer, DESKTOP-rune/): put the
# built program, its icon, its desktop entry and its launcher into ROOT.
# Sourced by DESKTOP/install.sh after fe_init.

# shellcheck disable=SC1091
source "${MEDIUM_FRONTENDS}/gnome/install-gnome-setup.sh"

# What starts the installer in the live session, the same path on each desktop.
FE_RUNE_LAUNCHER=/usr/libexec/medium-live-rune

# fe_install_rune DESKTOP APP_ID: APP_ID is the application id of the window
# (DESKTOP-rune/src/main.rs): the desktop names a window after the desktop file
# of that id.
fe_install_rune() {
	local crate="$1-rune" binary="/usr/bin/bootc-installer-$1" app_id="$2"
	local payload="${MEDIUM_PAYLOAD:?run through build-frontend.sh first}/${crate}"
	[[ -x "${payload}${binary}" ]] || fe_die "no built ${crate} in ${payload}"
	fe_install_tree "${payload}"
	fe_install_app_icon "${app_id}"
	# The icon is a path, as for gnome-setup (gnome/install-gnome-setup.sh).
	fe_write 0644 "/usr/share/applications/${app_id}.desktop" <<DESKTOPEOF
[Desktop Entry]
Type=Application
Name=Install @TUNAOS_PROJECT_NAME@
Exec=${FE_RUNE_LAUNCHER}
Icon=/usr/share/icons/hicolor/scalable/apps/${app_id}.svg
Terminal=false
Categories=System;
StartupNotify=true
StartupWMClass=${app_id}
DESKTOPEOF
	# medium-live-gnome-setup hands the live language (/etc/locale.conf) to the
	# program it starts as LANG (tunaOS#5064). Ours needs it too.
	fe_install 0755 "${MEDIUM_FRONTENDS}/gnome/medium-live-gnome-setup" /usr/libexec/medium-live-gnome-setup
	fe_write 0755 "${FE_RUNE_LAUNCHER}" <<RUNEEOF
#!/usr/bin/bash
MEDIUM_GNOME_SETUP=${binary} exec /usr/libexec/medium-live-gnome-setup "\$@"
RUNEEOF
	# The wizard writes the readiness stamp itself at its first frame.
	fe_stamp native
}

# fe_install_session_hook: the desktop's boot hook (autologin of its greeter)
# and the library that the hook reads.
fe_install_session_hook() {
	fe_install 0644 "${MEDIUM_FRONTENDS}/live-greeter.sh" /usr/lib/medium-live/greeter.sh
	fe_install 0755 "${MEDIUM_FRONTENDS}/${FE_DESKTOP}/live-setup" \
		"/usr/lib/medium-live/live-setup.d/50-${FE_DESKTOP}-session"
}
