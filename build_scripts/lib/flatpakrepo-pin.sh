#!/usr/bin/env bash
# flatpakrepo-pin.sh — rewrite a downloaded .flatpakrepo so its GPGKey= holds
# ONLY the key with the pinned primary fingerprint (tunaOS#4115).
# Usage: flatpakrepo-pin.sh FILE FINGERPRINT
# Flatpak trusts every key in GPGKey=. Dropping the others means a key the
# descriptor gained after review is not trusted until a maintainer pins it.
# Fails when the descriptor carries no key with that fingerprint.
set -euo pipefail
file="${1:?usage: flatpakrepo-pin.sh FILE FINGERPRINT}"
want="${2:?usage: flatpakrepo-pin.sh FILE FINGERPRINT}"
command -v gpg >/dev/null || {
	echo "ERROR: gpg is required to verify the FlatPark key; add gnupg to the base packages" >&2
	exit 1
}
key="$(sed -n 's/^GPGKey=//p' "${file}" | head -1 | tr -d '[:space:]')"
if [[ -z "${key}" ]]; then
	echo "ERROR: ${file} embeds no GPGKey; expected ${want}" >&2
	exit 1
fi
home="$(mktemp -d)"
trap 'rm -rf "${home}"' EXIT
export GNUPGHOME="${home}"
# Public-key work needs no agent. Debian sid ships gpg without gpg-agent, and
# there --import exits 2 unless --no-autostart is set.
printf '%s' "${key}" | base64 -d | gpg --batch --no-autostart --quiet --import
if ! gpg --batch --no-autostart --list-keys --with-colons "${want}!" >/dev/null 2>&1 ||
	! gpg --batch --no-autostart --list-keys --with-colons --fingerprint 2>/dev/null |
	awk -F: '$1=="pub"{p=1;next} $1=="sub"{p=0;next} $1=="fpr"&&p{print toupper($10);p=0}' |
		grep -qxF "${want}"; then
	echo "ERROR: ${file} does not embed the pinned FlatPark key ${want}; review the change and update [flatpak_remotes.flatpark] in tunaos.toml" >&2
	exit 1
fi
pinned="$(gpg --batch --no-autostart --export --export-options export-minimal "${want}" | base64 -w0)"
tmp="$(mktemp "${file}.XXXXXX")"
awk -v key="${pinned}" '/^GPGKey=/{print "GPGKey=" key; next} {print}' "${file}" >"${tmp}"
mv "${tmp}" "${file}"
