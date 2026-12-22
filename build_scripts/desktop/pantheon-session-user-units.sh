#!/usr/bin/env bash
# The Pantheon user units Arch's packages ship without enablement.
#
# The Pantheon session has no polkit authentication agent and no bluetooth
# daemon on marlin:pantheon. Arch's pantheon-polkit-agent 8.1.0-1 and
# pantheon-bluetooth-daemon 1.1.0-3 (inspected 2026-12-10) ship
#
#   /usr/lib/systemd/user/io.elementary.desktop.agent-polkit.service
#   /usr/lib/systemd/user/io.elementary.bluetooth.service
#
# both with WantedBy=gnome-session-initialized.target and no .wants
# symlink; neither PKGBUILD runs `systemctl --global enable`, neither
# package ships an /etc/xdg/autostart entry, and nothing else in the image
# starts the binaries. On the published image (`marlin:pantheon`
# sha256:5f45098a3b8d6d2e455bd2d146ae77c5e76ed06c0c273410bac6eba55b5ecfa0)
# `systemctl --global is-enabled` reported `disabled` for both, so every
# account's session started without them.
#
# elementary OS (Debian packaging) enables them: pantheon-agent-polkit's
# postinst runs `deb-systemd-helper --user enable
# io.elementary.desktop.agent-polkit.service`, and Ubuntu's
# io.elementary.bluetooth-daemon starts from
# /etc/xdg/autostart/io.elementary.bluetooth.desktop. gurnard therefore
# needs none of this, and this helper is not on its path. NixOS's Pantheon
# module sets `wantedBy` for the polkit agent explicitly.
#
# This helper runs on the marlin (Arch) path, from pantheon-session-setup.sh.
# It enables each unit the image actually ships, and fails the build if a
# unit is present but not enabled afterwards: a session without a polkit
# agent cannot raise the authentication dialogs the installer and the
# session need.
#
#   pantheon-session-user-units.sh           # the running build root
#   pantheon-session-user-units.sh <root>    # read and write under <root> (tests)

set -euo pipefail

root="${1:-}"
units=(io.elementary.desktop.agent-polkit.service io.elementary.bluetooth.service)

if ! command -v systemctl >/dev/null 2>&1; then
	echo "Pantheon session user units require systemctl" >&2
	exit 1
fi

# systemctl --global writes the image-wide user preset, so every account the
# session starts for gets the unit. It reads the target from [Install]
# WantedBy, and fails when the unit file is absent. Skip a unit whose package
# this base does not install rather than turning an optional component into a
# build failure; the contract check applies the same rule.
to_enable=()
for unit in "${units[@]}"; do
	if [[ -f "${root}/usr/lib/systemd/user/${unit}" ]]; then
		to_enable+=("$unit")
	fi
done

if ((${#to_enable[@]} == 0)); then
	echo "Pantheon session user units: none of ${units[*]} are installed; nothing to enable"
	exit 0
fi

systemctl ${root:+--root="$root"} --global enable "${to_enable[@]}"

for unit in "${to_enable[@]}"; do
	state="$(systemctl ${root:+--root="$root"} --global is-enabled "$unit" 2>&1 || true)"
	# is-enabled prints one state word last; keep the last line only.
	state="${state##*$'\n'}"
	if [[ "$state" != "enabled" ]]; then
		echo "ERROR: ${unit} is not enabled for every user (${state:-unknown});" >&2
		echo "       the Pantheon session would start without it." >&2
		exit 1
	fi
	echo "Pantheon session user units: ${unit} is enabled for gnome-session-initialized.target"
done
