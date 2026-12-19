#!/usr/bin/bash
# tunaOS: put what systemd-cryptsetup needs to open a TPM2-enrolled LUKS root
# into the initramfs, on a base where dracut's own tpm2-tss module cannot be
# installed (tunaOS#5179).
#
# 73tpm2-tss's check() runs `require_binaries tpm2` and returns 1 without
# tpm2-tools. Hummingbird ships tpm2-tss and libcryptsetup-token-systemd-tpm2.so
# but no tpm2-tools: absent from public-hummingbird and from
# repo.tunaos.org/hummingbird/20251124-x86_64 (repoquery and primary.xml,
# 2026-12-01). So systemd-cryptsetup's depends() leaves tpm2-tss out, and
# naming it in add_dracutmodules stops dracut with "Module 'tpm2-tss' cannot
# be installed" (PR #5187, job 141641429962). systemd-cryptsetup needs the
# token plugin and the tss2 libraries it loads, not the tpm2-tools binaries.
# 26-packages-post.sh installs this module only where /usr/bin/tpm2 is absent.
# The installer medium installs it too (installer-medium/Containerfile.live),
# for an image that was not built by tunaOS: tromso keeps its libraries in
# /usr/lib/x86_64-linux-gnu, a directory the checks below also look in
# (run 48740689074).

check() {
	local dir
	for dir in /usr/lib64 /usr/lib "${dracutsysrootdir-}"/usr/lib/*-linux-gnu; do
		dir="${dir#"${dracutsysrootdir-}"}"
		[[ -e "${dracutsysrootdir-}${dir}/cryptsetup/libcryptsetup-token-systemd-tpm2.so" ]] && return 255
	done
	return 1
}

depends() {
	echo systemd-cryptsetup systemd-udevd
	return 0
}

installkernel() {
	hostonly=$(optional_hostonly) instmods '=drivers/char/tpm'
}

install() {
	grep -s '^tss:' "${dracutsysrootdir-}"/etc/passwd >>"$initdir/etc/passwd"
	grep -s '^tss:' "${dracutsysrootdir-}"/etc/group >>"$initdir/etc/group"

	inst_multiple -o \
		"$udevrulesdir"/60-tpm-udev.rules \
		"$systemdutildir"/system-generators/systemd-tpm2-generator \
		"$systemdsystemunitdir"/tpm2.target

	# libsystemd-shared dlopens esys, mu and rc; esys loads the TCTI through
	# tctildr, which dlopens tcti-device. None of them is an ELF NEEDED entry
	# that dracut could follow.
	inst_libdir_file \
		"libtss2-esys.so.*" \
		"libtss2-mu.so.*" \
		"libtss2-rc.so.*" \
		"libtss2-sys.so.*" \
		"libtss2-tctildr.so.*" \
		"libtss2-tcti-device.so.*" \
		"cryptsetup/libcryptsetup-token-systemd-tpm2.so"

	# inst_libdir_file searches dracut's libdirs, which come from the ld.so
	# cache and may leave out a multiarch directory (freedesktop-sdk: tromso,
	# brussels). Install what is there by its own path.
	local dir f
	for dir in "${dracutsysrootdir-}"/usr/lib/*-linux-gnu; do
		[[ -d "${dir}" ]] || continue
		for f in "${dir}"/libtss2-{esys,mu,rc,sys,tctildr,tcti-device}.so.* \
			"${dir}"/cryptsetup/libcryptsetup-token-systemd-tpm2.so; do
			[[ -e "${f}" ]] && inst_library "${f#"${dracutsysrootdir-}"}"
		done
	done
	return 0
}
