#!/usr/bin/env bash
# Usage: flatpak-remotes-expected.sh NAME=FILE.flatpakrepo...
#
# Print one `name<TAB>url` line per remote, sorted: the flatpak-remotes.expected
# that the runtime branding check compares `flatpak remotes --system` to. The
# other bases get it from build_scripts/checks/verify-flatpak-remotes.sh. The
# URLs come from the descriptors the image installs, so none is copied.
set -euo pipefail

for arg in "$@"; do
	url="$(sed -n 's/^Url=//p' "${arg#*=}" | tr -d '\r')"
	if [[ -z "$url" ]]; then
		echo "flatpak-remotes-expected: no Url in ${arg#*=}" >&2
		exit 1
	fi
	printf '%s\t%s\n' "${arg%%=*}" "$url"
done | sort
