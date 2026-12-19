#!/usr/bin/bash
# Download Flathub's .flatpakrepo descriptor to $1 and keep it only when it
# points at Flathub. bonito:xfce's 2026-12-04 nightly (run 47266027816) baked a
# descriptor with no Url= line: `curl --fail -Z` exited 0 on a bad transfer, and
# verify-flatpak-remotes.sh stopped the build afterwards with "points flathub
# at , not https://dl.flathub.org/repo/". Checking the content here turns a
# transient bad download into a retry, and a persistent one into a clear error
# at the download step.
set -euo pipefail

dest="${1:?usage: fetch-flathub-repo.sh <destination>}"
src="${FLATHUB_DESCRIPTOR_URL:-https://dl.flathub.org/repo/flathub.flatpakrepo}"
want_url="https://dl.flathub.org/repo/"
attempts="${FLATHUB_DESCRIPTOR_ATTEMPTS:-4}"

tmp="$(mktemp "${dest}.XXXXXX")"
trap 'rm -f "${tmp}"' EXIT

for ((i = 1; i <= attempts; i++)); do
	if curl --retry 3 --fail -sSL -o "${tmp}" "${src}" &&
		grep -qx '\[Flatpak Repo\]' "${tmp}" &&
		[[ "$(sed -n 's/^Url=//p' "${tmp}" | head -1)" == "${want_url}" ]] &&
		grep -q '^GPGKey=.' "${tmp}"; then
		install -m0644 "${tmp}" "${dest}"
		exit 0
	fi
	echo "WARNING: fetch-flathub-repo: attempt ${i}/${attempts} got no valid Flathub descriptor from ${src}" >&2
	((i < attempts)) && sleep $((i * 5))
done
echo "ERROR: fetch-flathub-repo: ${src} gave no descriptor with Url=${want_url} and a GPGKey after ${attempts} attempts" >&2
exit 1
