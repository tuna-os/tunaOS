#!/usr/bin/env bats
# apk is a package manager the base contract knows (tunaOS#5348): an apk-only
# tree (Wolfi) must list its items, not fail on package-manager.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
SCRIPT="${REPO_ROOT}/build_scripts/checks/verify-base-contract.sh"

@test "an apk-only tree satisfies the whole base contract" {
	root="${BATS_TEST_TMPDIR}/root"
	mkdir -p "${root}/usr/bin" "${root}/usr/lib/modules/1.0" "${root}/usr/lib/systemd/system"
	for f in bin/apk bin/dracut bin/bootctl bin/ostree bin/bootc bin/dbus-daemon \
		lib/systemd/systemd lib/systemd/system/NetworkManager.service \
		lib/modules/1.0/vmlinuz lib/modules/1.0/modules.dep lib/modules/1.0/initramfs.img; do
		touch "${root}/usr/${f}"
	done
	TUNAOS_CONTRACT_ROOT="$root" run bash "$SCRIPT" --list-contract
	[ "$status" -eq 0 ]
	grep -qx $'package-manager\t/usr/bin/apk' <<<"$output"
	grep -qx $'package-manager-frontend\t/usr/bin/apk' <<<"$output"
}
