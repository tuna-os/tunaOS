#!/usr/bin/env bash
# flatpakrepo-key.sh — print the primary-key fingerprint(s) a .flatpakrepo
# embeds in its GPGKey= line (tunaOS#4115). Usage: flatpakrepo-key.sh FILE
# Prints one uppercase fingerprint per primary key, nothing when there is no
# key. Exits non-zero when the key block cannot be parsed.
set -euo pipefail
file="${1:?usage: flatpakrepo-key.sh FILE}"
key="$(sed -n 's/^GPGKey=//p' "${file}" | head -1 | tr -d '[:space:]')"
[[ -n "${key}" ]] || exit 0
home="$(mktemp -d)"
trap 'rm -rf "${home}"' EXIT
printf '%s' "${key}" | base64 -d |
	GNUPGHOME="${home}" gpg --batch --quiet --show-keys --with-colons --fingerprint 2>/dev/null |
	awk -F: '$1=="pub"{p=1;next} $1=="sub"{p=0;next} $1=="fpr"&&p{print toupper($10);p=0}'
