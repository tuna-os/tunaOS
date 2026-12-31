#!/usr/bin/env bash
# Shared by the gnome and pantheon installers: put the built gnome-setup into
# ROOT. Usage: install-gnome-setup.sh ROOT DESKTOP (needs fe_init done by the
# caller's sourcing, so it is sourced, not executed).
#
# Drops what a medium must not carry: the GNOME session units (the live user's
# session autostarts gnome-setup instead) and gnome-setup's own polkit rule,
# which grants real systemd actions that fishermand never asks about. The
# polkit rule for the install lives in live/usr/share/polkit-1/rules.d.
#
# Its desktop file is replaced by one of ours: the Shell names a window after
# the desktop file of its app id, and with none the dock, the overview and
# alt-tab showed the generic placeholder for the running installer. The entry
# is on the payload list, so the install hook removes it from the installed
# system. The icon is the Noto Emoji fish of tuna-os/branding (app-icon/),
# installed over the blue diamond that gnome-setup ships: see app-icon/README.

# The one application icon of every installer: the fish emoji (branding
# app-icon/), under the icon name of gnome-setup. The decorative icon has no
# label of its own; the app name is the accessible name.
# fe_install_app_icon [ID]: under the icon name ID.
fe_install_app_icon() {
	local icons="${MEDIUM_FRONTENDS}/gnome/app-icon" id="${1:-org.gnome.Setup}" size
	local theme=/usr/share/icons/hicolor
	(cd "${icons}" && sha256sum --check --quiet SHA256SUMS) || fe_die "app-icon does not match SHA256SUMS"
	fe_install 0644 "${icons}/fish.svg" "${theme}/scalable/apps/${id}.svg"
	fe_install 0644 "${icons}/fish-symbolic.svg" "${theme}/symbolic/apps/${id}-symbolic.svg"
	for size in 16 22 24 32 48 64 128 256 512; do
		fe_install 0644 "${icons}/png/fish-${size}.png" "${theme}/${size}x${size}/apps/${id}.png"
	done
	fe_install 0644 "${icons}/third-party/LICENSE-noto-emoji-images-Apache-2.0" \
		/usr/share/licenses/tunaos-installer-icon/LICENSE-noto-emoji-images-Apache-2.0
	fe_install 0644 "${icons}/third-party/OFL-noto-emoji-font-1.1" \
		/usr/share/licenses/tunaos-installer-icon/OFL-noto-emoji-font-1.1
}

fe_install_gnome_setup() {
	local payload="${MEDIUM_PAYLOAD:?run through build-frontend.sh first}/gnome-setup"
	local stage
	[[ -x "${payload}/usr/bin/gnome-setup" ]] || fe_die "no built gnome-setup in ${payload}"
	stage="$(mktemp -d)"
	cp -a "${payload}/." "${stage}/"
	rm -rf "${stage}/usr/lib/systemd/user" \
		"${stage}/usr/share/applications/org.gnome.Setup.desktop" \
		"${stage}/usr/share/polkit-1/rules.d/20-gnome-setup.rules"
	fe_install_tree "${stage}"
	rm -rf "${stage}"
	fe_install_app_icon
	# StartupWMClass is the application id of gnome-setup (src/main.rs). The icon
	# is a path: bonito:tuna run 46306398311 showed the missing-icon picture for
	# the name org.gnome.Setup (the icon theme cache of the cell image does not list
	# files added by the medium), where a path needs no theme lookup.
	fe_write 0644 /usr/share/applications/org.gnome.Setup.desktop <<DESKTOPEOF
[Desktop Entry]
Type=Application
Name=Install @TUNAOS_PROJECT_NAME@
Exec=/usr/libexec/medium-live-gnome-setup
Icon=/usr/share/icons/hicolor/scalable/apps/org.gnome.Setup.svg
Terminal=false
Categories=System;
StartupNotify=true
StartupWMClass=org.gnome.Setup
DESKTOPEOF
	# A Snapper medium (snapper/ seeds /usr/share/snapper) creates the account in
	# the installer: its base would otherwise run ubuntu-desktop-init on first
	# boot (tunaOS#5661).
	local pages="pages.conf"
	if [[ -d "${FE_ROOT}/usr/share/snapper" ]]; then
		pages="pages-snapper.conf"
	fi
	fe_install 0644 "${MEDIUM_FRONTENDS}/gnome/${pages}" /usr/lib/gnome-setup/pages.conf
	# Both launchers start gnome-setup through it: it hands the live language
	# (/etc/locale.conf) to gnome-setup as LANG (tunaOS#5064).
	fe_install 0755 "${MEDIUM_FRONTENDS}/gnome/medium-live-gnome-setup" /usr/libexec/medium-live-gnome-setup
}
