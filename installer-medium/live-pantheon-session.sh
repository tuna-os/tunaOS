#!/bin/sh
# Default the installed Pantheon login to the X11 session, where the image has
# one. Runs on the cell base in Containerfile.live (its /bin/sh: dash on apt
# bases), because the frontend payload is built on a Fedora builder that cannot
# see the image.
#
# gurnard (Ubuntu noble): lightdm's default for a user who picks no session is
# pantheon-wayland (/usr/share/lightdm/lightdm.conf.d/40-io.elementary.greeter.conf).
# Without a GPU that session ended at once with no DISPLAY, and the greeter
# came back after every password: gurnard:pantheon run 46120510316. The
# medium's /etc is the installed system's /etc (the block copy), so the
# drop-in reaches the installed system.
#
# marlin (Arch): pantheon-session 8.1.0 ships pantheon-wayland.desktop and no
# xsessions/pantheon.desktop (gnome-session 51 has no X11 session). A
# user-session=pantheon drop-in names a session that does not exist, so the
# script writes nothing and the greeter's own Wayland default stays.
#
# PANTHEON_ROOT points at a scratch root for tests.
set -eu

root="${PANTHEON_ROOT:-}"
dropin="${root}/etc/lightdm/lightdm.conf.d/60-tunaos-pantheon-x11.conf"

if [ ! -f "${root}/usr/share/xsessions/pantheon.desktop" ]; then
	echo "live-pantheon-session: no X11 Pantheon session; keeping the greeter's default"
	exit 0
fi

mkdir -p "$(dirname "${dropin}")"
cat >"${dropin}" <<'LIGHTDMEOF'
# TunaOS: log in to the X11 Pantheon session by default
# (installer-medium/live-pantheon-session.sh).
[Seat:*]
user-session=pantheon
LIGHTDMEOF
echo "live-pantheon-session: wrote ${dropin#"${root}"}"
