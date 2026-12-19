#!/bin/sh
# Print the TPM2 arguments for the medium's dracut run (tunaOS#5327).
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
#
# With tpm2-tss omitted and no tunaos-tpm2 named, the initramfs had no TPM2
# support at all. tromso's crypttab has tpm2-device=auto and its LUKS root a
# tpm2 slot, yet the installed system asked for the passphrase: its initramfs
# was built with "--omit 'tpm2-tss'" and nothing else (run 48740689074). The
# installed system boots the medium's initramfs, so where the image has the
# TPM2 token plugin, no tpm2 binary and the tunaos-tpm2 module
# (Containerfile.live installs it), this also prints --add tunaos-tpm2.
# DRACUT_OMIT_ROOT is for the test suite; a build leaves it unset.
set -eu

root="${DRACUT_OMIT_ROOT:-}"

have_tpm2() {
	for d in usr/bin usr/sbin bin sbin; do
		[ -x "${root}/${d}/tpm2" ] && return 0
	done
	return 1
}

have_token() {
	for d in "${root}"/usr/lib64 "${root}"/usr/lib "${root}"/usr/lib/*-linux-gnu; do
		[ -e "${d}/cryptsetup/libcryptsetup-token-systemd-tpm2.so" ] && return 0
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

if ! have_tpm2 && have_token; then
	for mod in "${root}"/usr/lib/dracut/modules.d/[0-9][0-9]tunaos-tpm2; do
		[ -d "${mod}" ] || continue
		echo "live-dracut-omit: the image has the TPM2 token plugin: adding tunaos-tpm2" >&2
		printf '%s\n' '--add tunaos-tpm2'
		break
	done
fi
