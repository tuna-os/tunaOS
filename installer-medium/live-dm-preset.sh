#!/bin/sh
# Keep the display manager of the cell image on a first boot (tunaOS#5328).
# Containerfile.live runs this on the cell base.
#
# The live boot is a first boot, and so is the first boot of the installed
# copy of the medium: systemd applies preset policy and disables each unit
# that no preset enables. The Hummingbird base ends with `disable *`, and its
# presets named gdm but not cosmic-greeter. hummingbird:cosmic booted to a
# text login with no display manager (run 46932486281):
#   Removed '/etc/systemd/system/display-manager.service'.
# This writes a preset that enables the unit that display-manager.service
# points at, so the display manager that the image chose stays enabled.
# PRESET_ROOT is for the test suite; a build leaves it unset.
set -eu

root="${PRESET_ROOT:-}"
alias="${root}/etc/systemd/system/display-manager.service"
preset="${root}/usr/lib/systemd/system-preset/10-medium-display-manager.preset"

if [ ! -L "${alias}" ]; then
	echo "live-dm-preset: the image has no display-manager.service alias"
	exit 0
fi
unit="$(basename "$(readlink "${alias}")")"
case "${unit}" in
*.service) ;;
*)
	echo "live-dm-preset: error: display-manager.service points at '${unit}', not a service" >&2
	exit 1
	;;
esac
found=0
for d in etc/systemd/system usr/lib/systemd/system lib/systemd/system; do
	[ -e "${root}/${d}/${unit}" ] && found=1
done
if [ "${found}" = 0 ]; then
	echo "live-dm-preset: error: display-manager.service points at ${unit}, which is not installed" >&2
	exit 1
fi
mkdir -p "$(dirname "${preset}")"
printf 'enable %s\n' "${unit}" >"${preset}"
echo "live-dm-preset: ${preset#"${root}"} enables ${unit}"
