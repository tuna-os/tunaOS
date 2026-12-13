#!/usr/bin/env bash
# flatpakrepo-key.sh: print the primary-key fingerprint(s) of the key that
# flatpak reads from a .flatpakrepo (tunaOS#4115). Usage: flatpakrepo-key.sh FILE
# Prints one uppercase fingerprint per primary key, nothing when there is no
# key. Exits non-zero when the key block cannot be parsed.
#
# flatpak loads the file with GKeyFile and takes GPGKey of [Flatpak Repo]. The
# last such line wins, the line can be indented or have spaces before "=", the
# group can occur again later, and a GPGKey of another group is no key.
# Measured with GLib 2.88.3 (g_key_file_get_string): "GPGKey=A" followed by
# "GPGKey =B", by "  GPGKey=B", or by B in a second [Flatpak Repo] gives B, and
# "GPGKey=A" under another group gives none. Reading the first line that starts
# with GPGKey= gave A in each of these, so the check passed a key that flatpak
# does not use.
set -euo pipefail
file="${1:?usage: flatpakrepo-key.sh FILE}"
key="$(awk '
	{
		sub(/\r$/, "")
		sub(/^[[:space:]]+/, "")
	}
	/^\[[^]]*\][ \t]*$/ {
		group = $0
		sub(/^\[/, "", group)
		sub(/\][ \t]*$/, "", group)
		next
	}
	group == "Flatpak Repo" && /^GPGKey[[:space:]]*=/ {
		sub(/^[^=]*=/, "")
		key = $0
	}
	END { print key }
' "${file}" | tr -d '[:space:]')"
[[ -n "${key}" ]] || exit 0
home="$(mktemp -d)"
chmod 700 "${home}"
trap 'rm -rf "${home}"' EXIT
printf '%s' "${key}" | base64 -d |
	GNUPGHOME="${home}" gpg --batch --quiet --show-keys --with-colons --fingerprint 2>/dev/null |
	awk -F: '$1=="pub"{p=1;next} $1=="sub"{p=0;next} $1=="fpr"&&p{print toupper($10);p=0}'
