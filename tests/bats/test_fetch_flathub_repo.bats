#!/usr/bin/env bats
# bonito:xfce's 2026-12-04 nightly (tunaOS run 47266027816) baked a
# flathub.flatpakrepo with no Url= line, and verify-flatpak-remotes.sh stopped
# the build with "points flathub at , not https://dl.flathub.org/repo/".
# 26-packages-post.sh installed whatever `curl --fail -Z` left behind.
# lib/fetch-flathub-repo.sh now installs the descriptor only when it points at
# Flathub and embeds a key, retries otherwise, and fails at the download step.
#
# Falsification: drop the Url= check from the helper and the truncated fixture
# below is installed, so "refuses a descriptor without Url=" fails.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
HELPER="${REPO_ROOT}/build_scripts/lib/fetch-flathub-repo.sh"

setup() {
	export FLATHUB_DESCRIPTOR_ATTEMPTS=1
	DEST="${BATS_TEST_TMPDIR}/flathub.flatpakrepo"
}

@test "installs a descriptor that points at Flathub" {
	printf '[Flatpak Repo]\nTitle=Flathub\nUrl=https://dl.flathub.org/repo/\nGPGKey=AAAA\n' >"${BATS_TEST_TMPDIR}/good"
	FLATHUB_DESCRIPTOR_URL="file://${BATS_TEST_TMPDIR}/good" run "${HELPER}" "${DEST}"
	[ "${status}" -eq 0 ]
	grep -qx 'Url=https://dl.flathub.org/repo/' "${DEST}"
	[ "$(stat -c %a "${DEST}")" = 644 ]
}

@test "refuses a descriptor without Url=" {
	printf '[Flatpak Repo]\nTitle=Flathub\nGPGKey=AAAA\n' >"${BATS_TEST_TMPDIR}/bad"
	FLATHUB_DESCRIPTOR_URL="file://${BATS_TEST_TMPDIR}/bad" run "${HELPER}" "${DEST}"
	[ "${status}" -ne 0 ]
	[[ "${output}" == *"no descriptor with Url=https://dl.flathub.org/repo/"* ]]
	[ ! -e "${DEST}" ]
}

@test "refuses a descriptor that points elsewhere or has no key" {
	printf '[Flatpak Repo]\nUrl=https://example.org/repo/\nGPGKey=AAAA\n' >"${BATS_TEST_TMPDIR}/other"
	FLATHUB_DESCRIPTOR_URL="file://${BATS_TEST_TMPDIR}/other" run "${HELPER}" "${DEST}"
	[ "${status}" -ne 0 ]
	printf '[Flatpak Repo]\nUrl=https://dl.flathub.org/repo/\n' >"${BATS_TEST_TMPDIR}/nokey"
	FLATHUB_DESCRIPTOR_URL="file://${BATS_TEST_TMPDIR}/nokey" run "${HELPER}" "${DEST}"
	[ "${status}" -ne 0 ]
	[ ! -e "${DEST}" ]
}

@test "26-packages-post and tuna-flatpak-remote fetch Flathub only through the helper" {
	run grep -n 'dl.flathub.org/repo/flathub.flatpakrepo' \
		"${REPO_ROOT}/build_scripts/26-packages-post.sh" \
		"${REPO_ROOT}/build_scripts/desktop/tuna-flatpak-remote.sh"
	[ "${status}" -ne 0 ]
	grep -q 'lib/fetch-flathub-repo.sh' "${REPO_ROOT}/build_scripts/26-packages-post.sh"
	grep -q 'lib/fetch-flathub-repo.sh' "${REPO_ROOT}/build_scripts/desktop/tuna-flatpak-remote.sh"
}
