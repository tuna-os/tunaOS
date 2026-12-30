#!/usr/bin/env bash
# shellcheck disable=SC2154,SC2153 # session and REMOTE come from the caller
# Sourced by bake-flatpaks.sh. Split out so tests/regressions/test_issue_6221_*
# can run the install loop against a stub flatpak.

# bake_install_apps ARCH < "ID BRANCH REMOTE" lines. Uses ${session[@]} and
# ${REMOTE} from the caller and sets skipped[].
# The image's own `flatpak preinstall` skips a ref that no remote carries, so on
# a non-x86_64 build the medium does the same and names each skipped app to the
# check. On x86_64 every declared ref stays mandatory: a missing one fails the bake.
bake_install_apps() {
	local arch="$1" id branch remote
	skipped=()
	while read -r id branch remote; do
		[[ -n "${id}" ]] || continue
		# flathub is MEDIUM_FLATPAK_REMOTE (a test medium may name its own).
		[[ "${remote}" == flathub ]] && remote="${REMOTE}"
		if [[ "${arch}" != x86_64 ]] &&
			! "${session[@]}" flatpak remote-info --system "${remote}" "${id}"//"${branch}" \
				</dev/null >/dev/null 2>&1; then
			echo "::warning::flatpak: ${id}//${branch} is not published on ${remote} for ${arch}; left out of this medium"
			skipped+=("${id}")
			continue
		fi
		"${session[@]}" flatpak install --system --noninteractive --no-related \
			"${remote}" "${id}"//"${branch}" </dev/null
	done
}

# Sets absent[] to one --absent ID per skipped app, for check-flatpak-medium.py.
bake_absent_args() {
	local id
	absent=()
	for id in "${skipped[@]}"; do
		absent+=(--absent "${id}")
	done
}
