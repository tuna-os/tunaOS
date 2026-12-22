#!/usr/bin/env bash
# Install the TunaOS niri config where niri reads it (tunaOS#5053).
#
# niri reads ~/.config/niri/config.kdl, else /etc/niri/config.kdl, and never
# /usr/share/niri/config.kdl. The image shipped only the /usr/share copy, so a
# user that the installer made got niri's built-in default config at first
# login: alacritty/fuzzel/swaylock hints on a grey screen, no shell (bonito:niri
# pod run on medium 45828155977, usb-6-desktop-status.png).
#
# On an image with DankMaterialShell (dms and its user unit), DMS is the shell:
# the session-shell lines of the config (swaybg, waybar, nm-applet, swaync) go,
# and dms.service starts with the graphical session for every user. DMS draws
# the bar, tray, notifications and wallpaper (tunaos-dms-wallpaper.service sets
# the variant wallpaper). Two bars and two notification daemons would fight
# over org.freedesktop.Notifications.
#
# Sourced by install-desktop.sh from the niri manifests' post_install list: it
# must never call `exit`. TUNAOS_SYSROOT is for tests.
_nsc_root="${TUNAOS_SYSROOT:-}"
_nsc_src="${_nsc_root}/usr/share/niri/config.kdl"
_nsc_dst="${_nsc_root}/etc/niri/config.kdl"
if [[ -f "${_nsc_src}" ]]; then
	install -D -m 0644 "${_nsc_src}" "${_nsc_dst}"
	if [[ -x "${_nsc_root}/usr/bin/dms" && -f "${_nsc_root}/usr/lib/systemd/user/dms.service" ]]; then
		sed -i '/^\/\/ session-shell begin/,/^\/\/ session-shell end/d' "${_nsc_dst}"
		install -d -m 0755 "${_nsc_root}/etc/systemd/user/graphical-session.target.wants"
		ln -sf /usr/lib/systemd/user/dms.service \
			"${_nsc_root}/etc/systemd/user/graphical-session.target.wants/dms.service"
		# No "Welcome to Dux Modular Shell" window at a new user's first
		# login: DMS's FirstLaunchService skips it when its .firstlaunch
		# marker exists (the live session does the same, tunaOS#5099). It
		# covered the installed desktop (bonito:niri run 46185028574,
		# usb-5-login.png). useradd -m copies /etc/skel into the home that the
		# installer makes. DMS reads ~/.config/DankMaterialShell/; its newer
		# releases read ~/.config/dms/ (dux-shell FirstLaunchService.qml).
		install -D -m 0644 /dev/null "${_nsc_root}/etc/skel/.config/DankMaterialShell/.firstlaunch"
		install -D -m 0644 /dev/null "${_nsc_root}/etc/skel/.config/dms/.firstlaunch"
		# On any other launch DMS 2.1 opens "What's New" instead, once for each
		# release line, unless .changelog-<major.minor> exists
		# (ChangelogService.qml). So the marker above brought up that window
		# (wolffish:niri run 50838111534, usb-5-login.png, tunaOS#5975).
		# verify-dms-first-login.sh stops the build when the marker is missing.
		_nsc_dms="$("$(dirname "${BASH_SOURCE[0]}")/dms-release-line.sh" "${_nsc_root}")"
		if [[ -n "${_nsc_dms}" ]]; then
			install -D -m 0644 /dev/null "${_nsc_root}/etc/skel/.config/DankMaterialShell/.changelog-${_nsc_dms}"
			install -D -m 0644 /dev/null "${_nsc_root}/etc/skel/.config/dms/.changelog-${_nsc_dms}"
		fi
		echo "niri-system-config: ${_nsc_dst} without the session-shell lines; dms.service on for every user; no DMS welcome or What's New (${_nsc_dms:-unknown}) window"
	else
		echo "niri-system-config: ${_nsc_dst} from ${_nsc_src}"
	fi
	# The keys without a modal at login: an app launcher entry "Keyboard
	# Shortcuts". It opens DMS's cheatsheet where DMS has one (`dms ipc call
	# keybinds toggle niri`), else niri's own "Important Hotkeys" list.
	# niri is new to most users, and the first login shows neither on its
	# own (tunaOS#5162, #5164).
	install -D -m 0644 /dev/stdin "${_nsc_root}/usr/share/applications/org.tunaos.NiriShortcuts.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Keyboard Shortcuts
Comment=The keys for windows, workspaces, the launcher and screenshots
Exec=sh -c "dms ipc call keybinds toggle niri 2>/dev/null | grep -q SUCCESS || niri msg action show-hotkey-overlay"
Icon=preferences-desktop-keyboard-shortcuts
Terminal=false
Categories=Settings;
Keywords=keys;keyboard;hotkeys;shortcuts;help;niri;
EOF
else
	echo "::warning title=niri config missing::${_nsc_src} does not exist; niri users get niri's built-in default" >&2
fi
unset _nsc_root _nsc_src _nsc_dst _nsc_dms
