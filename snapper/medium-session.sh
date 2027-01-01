#!/bin/bash
# medium-session.sh DESKTOP OUT
#
# Makes the medium's frontend for DESKTOP, staged under OUT by
# install-frontend.sh, start in a Snapper live session. medium-payload.sh runs
# this. It is a file of its own so that the test suite can run it.
set -euo pipefail

DESKTOP="${1:?usage: medium-session.sh DESKTOP OUT}"
OUT="${2:?usage: medium-session.sh DESKTOP OUT}"

# The frontend's boot hook sets the autologin of greetd or LightDM, and
# stops the live setup where there is none. Every Snapper image has GDM,
# and medium-live-setup itself writes that autologin.
for hook in "${OUT}"/usr/lib/medium-live/live-setup.d/50-*; do
	[[ -e "${hook}" ]] || continue
	rm "${hook}"
	sed -i "\|^${hook#"${OUT}"}\$|d" "${OUT}/usr/share/medium-live/payload.d/${DESKTOP}.list"
done

# The same for cosmic-idle, which that hook keeps from turning the display off
# and suspending the computer during an install. Here the session reads its
# configuration from the directory of its snap.
if [[ "${DESKTOP}" = cosmic ]]; then
	install -D -m 0755 /dev/stdin "${OUT}/usr/lib/medium-live/live-setup.d/50-snapper-cosmic-idle" <<'HOOK'
#!/bin/sh
# Live session only: no blank screen and no suspend (snapper/medium-session.sh).
set -eu
user="${1:?live user}"
home="${MEDIUM_LIVE_HOME:-$(getent passwd "${user}" | cut -d: -f6)}"
idle="${home:?no home directory}/snap/cosmic-desktop-session/common/.config/cosmic/com.system76.CosmicIdle/v1"
mkdir -p "${idle}"
for key in screen_off_time suspend_on_ac_time suspend_on_battery_time; do
	printf None >"${idle}/${key}"
done
[ "$(id -u)" != 0 ] || chown -R "${user}:" "${home}/snap"
HOOK
fi

# No menu entry: it would start the installer without the live check, the
# daemon and the libraries that the unit below gives it, and the image keeps
# it after an install.
for entry in "${OUT}"/usr/share/applications/*.desktop; do
	[[ -e "${entry}" ]] || continue
	sed -i -e '/^NoDisplay=/d' -e '/^\[Desktop Entry\]$/a NoDisplay=true' "${entry}"
done

# The frontend starts from a host systemd user unit, not from the session's
# autostart: the session is a strictly confined snap, and a host program it
# launched would run under the session's AppArmor profile. The unit runs
# unconfined in the user's manager, on the session's Wayland socket.
#
# GNOME and KDE come from upstream session snaps. GNOME starts
# graphical-session.target in the user's manager. The sessions of this
# repository do not (their programs run on a private bus inside the snap), so
# there the unit starts with the user's manager and waits for the display,
# which snapper-link-wayland links to wayland-0.
auto="${OUT}/etc/xdg/autostart/org.tunaos.installer-live.desktop"
[[ -f "${auto}" ]] || {
	echo "medium-session: no autostart entry in ${OUT} for ${DESKTOP}" >&2
	exit 1
}
exec_line="$(sed -n 's/^Exec=//p' "${auto}")"
target=default.target
[[ "${DESKTOP}" != gnome ]] || target=graphical-session.target
if [[ "${DESKTOP}" = gnome ]]; then
	# The display is up before the target. The session gives the manager its own
	# name for it, which need not be a file in the runtime directory: a wait for
	# that file did not end (run 53170407378).
	# shellcheck disable=SC2016 # systemd turns $$ into $, then sh expands it
	display='export WAYLAND_DISPLAY="$${WAYLAND_DISPLAY:-wayland-0}"'
else
	display='export WAYLAND_DISPLAY=wayland-0; until [ -S "%t/wayland-0" ]; do sleep 1; done'
fi
install -d "${OUT}/usr/lib/systemd/user/${target}.wants""${OUT}/usr/share/medium-live"
cat >"${OUT}/usr/lib/systemd/user/snapper-live-installer.service" <<UNIT
[Unit]
Description=Live medium: the installer frontend (Snapper starts it outside the confined session)
ConditionKernelCommandLine=tunaos.live
ConditionUser=liveuser
$([[ "${target}" = default.target ]] || printf 'PartOf=%s\nAfter=%s\n' "${target}" "${target}")

[Service]
Environment=LD_LIBRARY_PATH=/usr/lib/snapper-medium/lib
$([[ "${DESKTOP}" != gnome ]] || echo "ExecStartPre=-/usr/libexec/snapper-live-settings")
ExecStart=/bin/sh -c '${display}; exec ${exec_line}'
Restart=on-failure
RestartSec=5

[Install]
WantedBy=${target}
UNIT
# GNOME only: a gsettings call from the host does not reach the sessions that
# run on a private bus or keep their settings inside their snap.
# The live user's GSettings, as installer-medium/frontends/gnome/live-settings
# sets them on other images. That hook compiles a dconf database with the
# host dconf, which Snapper lacks, so the session kept its defaults: the
# screen blanked after 300 s and the e2e saw "Display output is not
# active" (run 47505236457). Here gsettings (dconf backend, in this
# payload) writes through the running session's dconf-service instead.
if [[ "${DESKTOP}" = gnome ]]; then
	install -d "${OUT}/usr/libexec"
	cat >"${OUT}/usr/libexec/snapper-live-settings" <<'SETTINGS'
#!/bin/sh
# Snapper live session: no blank screen, no suspend, no lock (snapper/medium-session.sh).
export GSETTINGS_BACKEND=dconf
rc=0
while read -r schema key value; do
	if gsettings set "$schema" "$key" "$value"; then
		echo "snapper-live-settings: $schema $key = $(gsettings get "$schema" "$key")"
	else
		echo "snapper-live-settings: could not set $schema $key" >&2
		rc=1
	fi
done <<'KEYS'
org.gnome.desktop.session idle-delay uint32 0
org.gnome.desktop.screensaver lock-enabled false
org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing'
org.gnome.settings-daemon.plugins.power sleep-inactive-battery-type 'nothing'
KEYS
exit "$rc"
SETTINGS
	chmod 0755 "${OUT}/usr/libexec/snapper-live-settings"
fi
ln -sf ../snapper-live-installer.service \
	"${OUT}/usr/lib/systemd/user/${target}.wants/snapper-live-installer.service"
mv "${auto}" "${OUT}/usr/share/medium-live/org.tunaos.installer-live.desktop"
cat "${OUT}/usr/lib/systemd/user/snapper-live-installer.service"
