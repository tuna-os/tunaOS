#!/bin/sh
# Apply the cell image's own Flatpak remotes.d to the live store while the live
# image is built (Containerfile.live), on a build host whose clock is right.
#
# flatpak adds each /usr/share/flatpak/remotes.d and /etc/flatpak/remotes.d
# file at its first command, unless the store's xa.applied-remotes names it,
# and imports the file's GPG key then. tromso:kde ships FlatPark there, and
# its live session's clock reads 2011-11-11 (BuildStream's file date). gpg
# refused FlatPark's 2026 key as "created 5334 days in the future", so every
# flatpak command of the session stopped at "GPG: Unable to export keys:
# GPGME: No data" and the installer never started (image-installer runs
# 48707206633 and 48735225295). The live session's store is this image's
# /var/lib/flatpak (the frontend's store), not the one bake-flatpaks.sh fills
# on a composefs medium: run 48735225295 read xa.pinned of the frontend's
# runtimes and no FlatPark remote there. The image's own flatpak applies the
# files here, so the live session and the system installed from it start with
# them applied. An image with no flatpak or no system store changes nothing.
#
# FLATPAK_SYSTEM_DIR is for the test suite; a build leaves it unset.
set -eu

store="${FLATPAK_SYSTEM_DIR:-/var/lib/flatpak}"
command -v flatpak >/dev/null 2>&1 || {
	echo "live-flatpak-remotes: no flatpak in this image: nothing to apply"
	exit 0
}
[ -d "${store}/repo" ] || {
	echo "live-flatpak-remotes: no system store at ${store}: nothing to apply"
	exit 0
}
flatpak remotes --system --show-disabled
