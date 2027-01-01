#!/usr/bin/env bats
# On 2026-12-04 https://dl.flathub.org/repo/flathub.flatpakrepo answered with a
# redirect loop and failed the marlin nightly (run 47260493206) and the Icefish
# niri build (run 47344200167) (#5496). The descriptor is now committed, and
# builds install that copy without the network.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
HELPER="${REPO_ROOT}/build_scripts/lib/fetch-flathub-repo.sh"
VENDORED="${REPO_ROOT}/build_scripts/lib/flathub.flatpakrepo"
PIN=3371dd250e61d9e1633630073fefda153cd4426f72f4afa0c3373ae2e8fea03a

@test "installs the committed descriptor with no network" {
	mkdir "${BATS_TEST_TMPDIR}/bin"
	printf '#!/bin/sh\nexit 47\n' >"${BATS_TEST_TMPDIR}/bin/curl"
	chmod +x "${BATS_TEST_TMPDIR}/bin/curl"
	dest="${BATS_TEST_TMPDIR}/out.flatpakrepo"
	PATH="${BATS_TEST_TMPDIR}/bin:${PATH}" run "${HELPER}" "${dest}"
	[ "${status}" -eq 0 ]
	cmp "${VENDORED}" "${dest}"
	[ "$(stat -c %a "${dest}")" = 644 ]
}

@test "the committed descriptor is Flathub's, with a key" {
	echo "${PIN}  ${VENDORED}" | sha256sum -c -
	grep -qx 'Url=https://dl.flathub.org/repo/' "${VENDORED}"
	grep -q '^GPGKey=.' "${VENDORED}"
}

@test "no image build downloads the Flathub descriptor" {
	cd "${REPO_ROOT}"
	run grep -n 'dl.flathub.org/repo/flathub.flatpakrepo' \
		build_scripts/26-packages-post.sh \
		build_scripts/desktop/tuna-flatpak-remote.sh \
		build_scripts/lib/fetch-flathub-repo.sh \
		Containerfile.ubuntu
	[ "${status}" -eq 1 ]
	grep -q 'lib/fetch-flathub-repo.sh' build_scripts/26-packages-post.sh
	grep -q 'lib/fetch-flathub-repo.sh' build_scripts/desktop/tuna-flatpak-remote.sh
	grep -qF 'flathubRepo = ../../build_scripts/lib/flathub.flatpakrepo;' icefish/modules/icefish-base.nix
}
