#!/usr/bin/env bash
# Build gate (tunaOS#6079): fail when the SELinux modules in use differ from the
# installed selinux-policy-targeted package. The policy then keeps the rules of
# an older package while `rpm -q` reports the new one.
#
# Compares every module file `rpm -q --dump` lists (path, size, digest) with the
# file below the store that libsemanage compiles from, and reports files in use
# that the package does not own. No-ops on images without the package or a
# policy store.
set -euo pipefail
# shellcheck source=build_scripts/lib/selinux-policy-store.sh
source "$(dirname "${BASH_SOURCE[0]}")/../lib/selinux-policy-store.sh"

selstore_sane

if ! command -v rpm >/dev/null 2>&1 || ! selstore_package_installed; then
	echo "selinux-policy-store: no selinux-policy-targeted package; nothing to check" >&2
	exit 0
fi
dump=$(selstore_package_dump)
if [[ -z "$dump" ]]; then
	echo "selinux-policy-store: the package lists no modules; nothing to check" >&2
	exit 0
fi

in_use=$(selstore_in_use_dir)
pkg_prefix="/var/lib/selinux/$(_selstore_type)/active/modules/100"
missing=0 different=0 extra=0 matching=0
expected=$(mktemp)
trap 'rm -f "$expected"' EXIT

while read -r path size _ digest mode _; do
	# Only regular files (octal mode 0100xxx) have content to compare.
	if (((8#${mode} & 8#170000) != 8#100000)); then
		continue
	fi
	rel="${path#"${pkg_prefix}"/}"
	printf '%s\n' "$rel" >>"$expected"
	f="${in_use}/${rel}"
	if [[ ! -f "$f" ]]; then
		missing=$((missing + 1))
		echo "selinux-policy-store: missing: ${rel}" >&2
		continue
	fi
	case ${#digest} in
	64) sum=$(sha256sum "$f" | cut -d' ' -f1) ;;
	128) sum=$(sha512sum "$f" | cut -d' ' -f1) ;;
	*) sum=$digest ;; # no digest to compare; size decides
	esac
	if [[ "$(stat -c %s "$f")" != "$size" || "$sum" != "$digest" ]]; then
		different=$((different + 1))
		echo "selinux-policy-store: different: ${rel}" >&2
	else
		matching=$((matching + 1))
	fi
done <<<"$dump"

if [[ -d "$in_use" ]]; then
	while IFS= read -r f; do
		rel="${f#"${in_use}"/}"
		if ! grep -qxF -- "$rel" "$expected"; then
			extra=$((extra + 1))
			echo "selinux-policy-store: not in the package: ${rel}" >&2
		fi
	done < <(find "$in_use" -type f | sort)
fi

if ((missing + different + extra > 0)); then
	echo "selinux-policy-store: FAIL: the modules in ${in_use} do not match selinux-policy-targeted:" \
		"${matching} match, ${different} differ, ${missing} missing, ${extra} not in the package" >&2
	echo "selinux-policy-store: run build_scripts/selinux-policy-store.sh after the last package transaction" >&2
	exit 1
fi
echo "selinux-policy-store: ${matching} module files in ${in_use} match selinux-policy-targeted"
