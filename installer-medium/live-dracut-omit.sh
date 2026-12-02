#!/bin/sh
# Print the --omit arguments for the medium's dracut run (tunaOS#5327).
# Containerfile.live runs this on the cell base, before it builds the
# initramfs again.
#
# A module in add_dracutmodules whose check() fails stops dracut. GNOME images
# take /usr/lib/dracut/dracut.conf.d/90-passkeys-tpm.conf from
# projectbluefin/common, which adds tpm2-tss. dracut's 73tpm2-tss check()
# needs the tpm2 binary, and Hummingbird has no tpm2-tools, so the
# hummingbird:gnome medium stopped (run 46932483440):
#   dracut[E]: Module 'tpm2-tss' cannot be installed.
# The image's own dracut run is before that file arrives, so the image build
# passes. On such a base the tunaos-tpm2 module (tunaOS#5187) puts the TPM2
# token plugin and the tss2 libraries in the initramfs instead.
# DRACUT_OMIT_ROOT is for the test suite; a build leaves it unset.
set -eu

root="${DRACUT_OMIT_ROOT:-}"

have_tpm2() {
	for d in usr/bin usr/sbin bin sbin; do
		[ -x "${root}/${d}/tpm2" ] && return 0
	done
	return 1
}

for mod in "${root}"/usr/lib/dracut/modules.d/[0-9][0-9]tpm2-tss; do
	[ -d "${mod}" ] || continue
	if ! have_tpm2; then
		echo "live-dracut-omit: no tpm2 binary, so dracut cannot install tpm2-tss: omitting it" >&2
		printf '%s\n' '--omit tpm2-tss'
	fi
	break
done
