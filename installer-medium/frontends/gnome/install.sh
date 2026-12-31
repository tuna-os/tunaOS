#!/usr/bin/env bash
# GNOME live session: our installer on Rune (tuna-os/installer, gnome-rune/),
# autostarted (tunaOS#4905). Tuna Desktop and the Snapper medium keep
# gnome-setup.
# Contract: frontends/README.md. Run by install-frontend.sh.
set -euo pipefail
# shellcheck disable=SC1091
source "${MEDIUM_FRONTENDS:?run through install-frontend.sh}/lib.sh"
# shellcheck disable=SC1091
source "${MEDIUM_FRONTENDS}/gnome/install-gnome-setup.sh"
# tuna/install.sh runs this file with MEDIUM_FRONTEND_NAME=tuna: Tuna Desktop
# is gnome-shell behind GDM, so the same files apply under its own name.
fe_init "$1" "${MEDIUM_FRONTEND_NAME:-gnome}"
frontend="${MEDIUM_GNOME_FRONTEND:-rune}"
[[ "${FE_DESKTOP}" != tuna ]] || frontend=gnome-setup
if [[ "${frontend}" == gnome-setup ]]; then
	fe_install_gnome_setup
fi

# GNOME starts in the Activities overview, and an autostart window maps behind
# Shell chrome without focus or keyboard input (desktop-gnome.sh, run
# 31171184497: the installer never came to the front). A live-only extension
# closes the overview; the launcher enables it in the live user's own dconf.
ext=tunaos-live-installer@tunaos.org
fe_write 0644 "/usr/share/gnome-shell/extensions/${ext}/metadata.json" <<METADATAEOF
{
  "uuid": "${ext}",
  "name": "@TUNAOS_PROJECT_NAME@ live installer",
  "description": "Show the installer instead of the startup overview in the live session",
  "shell-version": ["45", "46", "47", "48", "49", "50", "51"]
}
METADATAEOF
fe_write 0644 "/usr/share/gnome-shell/extensions/${ext}/extension.js" <<'EXTENSIONEOF'
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

export default class TunaOSLiveInstallerExtension {
    enable() {
        Main.layoutManager.connectObject(
            'startup-complete', () => Main.overview.hide(), this);
        Main.overview.hide();
    }

    disable() {
        Main.layoutManager.disconnectObject(this);
    }
}
EXTENSIONEOF

# The live user's GSettings (no Welcome dialog, no idle blank, no sleep) must
# exist before gnome-shell starts: a gsettings call in the launcher came after
# the Welcome dialog had opened over gnome-setup (#5260, run 46703632252). A
# boot hook compiles them into the live user's dconf database. Not a gschema
# override: the installer copies the medium, so a system default reaches every
# installed system (gnome/live-settings).
fe_install 0644 "${MEDIUM_FRONTENDS}/gnome/live-settings.keyfile" \
	/usr/share/medium-live/dconf/gnome-live.d/50-gnome-live
fe_install 0755 "${MEDIUM_FRONTENDS}/gnome/live-settings" \
	/usr/lib/medium-live/live-setup.d/40-gnome-live-settings

if [[ "${frontend}" == gnome-setup ]]; then
	app_id=org.gnome.Setup
	installer=/usr/libexec/medium-live-gnome-setup
else
	# The wizard's application id (gnome-rune/src/main.rs): the Shell names a
	# window after the desktop file of this id.
	app_id=org.bootcinstaller.Installer.Rune
	installer=/usr/libexec/medium-live-gnome-rune
	payload="${MEDIUM_PAYLOAD:?run through build-frontend.sh first}/gnome-rune"
	[[ -x "${payload}/usr/bin/bootc-installer-gnome" ]] || fe_die "no built gnome-rune in ${payload}"
	fe_install_tree "${payload}"
	fe_install_app_icon "${app_id}"
	# The icon is a path, as for gnome-setup (install-gnome-setup.sh).
	fe_write 0644 "/usr/share/applications/${app_id}.desktop" <<DESKTOPEOF
[Desktop Entry]
Type=Application
Name=Install @TUNAOS_PROJECT_NAME@
Exec=${installer}
Icon=/usr/share/icons/hicolor/scalable/apps/${app_id}.svg
Terminal=false
Categories=System;
StartupNotify=true
StartupWMClass=${app_id}
DESKTOPEOF
	# medium-live-gnome-setup hands the live language (/etc/locale.conf) to the
	# program it starts as LANG (tunaOS#5064). Ours needs it too.
	fe_install 0755 "${MEDIUM_FRONTENDS}/gnome/medium-live-gnome-setup" /usr/libexec/medium-live-gnome-setup
	fe_write 0755 "${installer}" <<'RUNEEOF'
#!/usr/bin/bash
MEDIUM_GNOME_SETUP=/usr/bin/bootc-installer-gnome exec /usr/libexec/medium-live-gnome-setup "$@"
RUNEEOF
fi

# A failure to load the convenience extension must not stop the install.
fe_write 0755 /usr/libexec/medium-live-installer-gnome <<LAUNCHEOF
#!/usr/bin/bash
gnome-extensions enable tunaos-live-installer@tunaos.org ||
    echo "medium-live-installer-gnome: could not suppress the startup overview" >&2
exec ${installer} "\$@"
LAUNCHEOF

if [[ "${frontend}" == gnome-setup ]]; then
	# org.gnome.Setup owns its bus name once it runs. A bus name proves the
	# process started, not that a frame reached the screen, so the signal is the
	# weakest honest claim (README, "Readiness stamp").
	fe_autostart "Install to disk" --icon "${app_id}" \
		--stamp org.gnome.Setup:SetupWindow:bus-name --bus-name org.gnome.Setup \
		-- /usr/libexec/medium-live-installer-gnome
	fe_stamp launcher
else
	# The wizard writes the stamp itself at its first frame.
	fe_autostart "Install to disk" --icon "${app_id}" -- /usr/libexec/medium-live-installer-gnome
	fe_stamp native
fi

if [[ "${FE_DESKTOP}" == tuna ]]; then
	# shellcheck disable=SC1091
	source "${MEDIUM_FRONTENDS}/tuna/session.sh"
	fe_tuna_session_start
fi
