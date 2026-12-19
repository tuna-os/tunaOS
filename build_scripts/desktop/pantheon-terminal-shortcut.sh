#!/usr/bin/env bash
# Super+T opens the terminal in the Pantheon session, as on elementary OS.
#
# elementary OS binds it through a key that upstream gnome-settings-daemon does
# not have. elementary/default-settings sets
#   [org.gnome.settings-daemon.plugins.media-keys:Pantheon]
#   terminal=['<Super>t']
# and the `terminal` key exists only in Ubuntu's gnome-settings-daemon
# (debian/patches/ubuntu/media-keys-restore-terminal-keyboard-shortcut-schema.patch,
# ubuntu/noble). gurnard is Ubuntu, so Super+T worked there (iso-builder run
# 44561280283). Upstream gnome-settings-daemon has had no `terminal` key since
# before 40.0, and Arch's pantheon-default-settings 8.1.1-5 deletes the line
# (PKGBUILD prepare: sed -i '/^terminal=/d', "Remove unavailable setting").
# So marlin:pantheon (gnome-settings-daemon 51.1) shipped with no Super+T:
# iso-builder run 48433823821 sent Super+T three times and no terminal opened.
#
# elementary's own replacement is io.elementary.settings-daemon's application
# shortcuts (8.4.0 and later): the daemon grabs each binding in
# io.elementary.settings-daemon.applications application-shortcuts through
# gala's org.gnome.Shell GrabAccelerators and launches the target. The
# Keyboard settings plug edits the same key, so the user can see and change
# the shortcut. It is a plain (not relocatable) key, so a schema override sets
# it; no dconf profile is needed.
#
# Where gnome-settings-daemon still has `terminal` (gurnard), do nothing:
# elementary's override already binds Super+T there, and a second grab of the
# same accelerator would open two terminals. A base with neither key fails the
# build rather than shipping without the shortcut.
#
# Idempotent. verify-desktop-experience.sh (pantheon) asserts the result.
#
#   pantheon-terminal-shortcut.sh           # the running build root
#   pantheon-terminal-shortcut.sh <root>    # write under <root> instead (tests)

set -euo pipefail

root="${1:-}"
schemas="${root}/usr/share/glib-2.0/schemas"
gsd_media_keys="${schemas}/org.gnome.settings-daemon.plugins.media-keys.gschema.xml"
esd_schema="${schemas}/io.elementary.settings-daemon.gschema.xml"
override="${schemas}/zz-tunaos-pantheon-terminal.gschema.override"

if [[ -f "$gsd_media_keys" ]] && grep -q 'name="terminal"' "$gsd_media_keys"; then
	rm -f "$override"
	echo "Pantheon Super+T: gnome-settings-daemon has the media-keys terminal key; elementary's override binds it"
	exit 0
fi

if [[ ! -f "$esd_schema" ]] || ! grep -q 'name="application-shortcuts"' "$esd_schema"; then
	echo "ERROR: no way to bind Super+T to the terminal in the Pantheon session." >&2
	echo "       ${gsd_media_keys#"${root}"} has no 'terminal' key, and" >&2
	echo "       ${esd_schema#"${root}"} has no 'application-shortcuts' key" >&2
	echo "       (io.elementary.settings-daemon 8.4.0 or later)." >&2
	exit 1
fi

# Type 1 is a command line (ApplicationShortcuts.vala ActionType.COMMAND_LINE):
# a new terminal on every press, as gnome-settings-daemon's terminal action does.
cat >"$override" <<'EOF'
# Written by build_scripts/desktop/pantheon-terminal-shortcut.sh: Super+T opens
# the terminal, the binding elementary OS ships through Ubuntu's
# gnome-settings-daemon `terminal` key, which this base does not have.
[io.elementary.settings-daemon.applications]
application-shortcuts=[(1, 'io.elementary.terminal', @a{sv} {}, ['<Super>t'])]
EOF
echo "Pantheon Super+T: wrote ${override#"${root}"}"

# The daemon has to run for the key to do anything. Its user unit is
# WantedBy=gnome-session-initialized.target, but Arch's
# pantheon-settings-daemon 8.5.0-5 does not enable it (marlin:pantheon
# sha256:5f45098a…: `systemctl --global is-enabled
# io.elementary.settings-daemon.service` = disabled, and nothing else starts
# /usr/bin/io.elementary.settings-daemon). Debian's packaging enables it on
# elementary OS; this is what `systemctl --global enable` writes.
unit=io.elementary.settings-daemon.service
if [[ ! -f "${root}/usr/lib/systemd/user/${unit}" ]]; then
	echo "ERROR: /usr/lib/systemd/user/${unit} is missing; nothing would grab Super+T." >&2
	exit 1
fi
wants="${root}/etc/systemd/user/gnome-session-initialized.target.wants"
mkdir -p "$wants"
ln -sfn "/usr/lib/systemd/user/${unit}" "${wants}/${unit}"
echo "Pantheon Super+T: enabled ${unit} for gnome-session-initialized.target"

if command -v glib-compile-schemas >/dev/null 2>&1; then
	glib-compile-schemas "$schemas"
	echo "Pantheon Super+T: compiled ${schemas#"${root}"}"
fi
