#!/usr/bin/env bash
# SELinux policy store: keep the modules SELinux compiles from the same files
# as the installed selinux-policy-targeted package (tunaOS#6079).
#
# Sourced by build_scripts/selinux-policy-store.sh (fix) and
# build_scripts/checks/verify-selinux-policy-store.sh (gate).
#
# THE FAILURE
#
# The EL10 base images are composed with `store-root=/etc/selinux` in
# /etc/selinux/semanage.conf, so libsemanage keeps its modules in
# /etc/selinux/<type>/active/modules/100. The selinux-policy-targeted RPM
# writes its modules to /var/lib/selinux/<type>/active/modules/100. After a
# package transaction replaces the policy (the GNOME 50 repo ships 43.1),
# `semodule -B` still compiles the old copy in /etc/selinux. Measured on the
# published yellowfin:gnome and albacore:gnome images of 2026-12-19: 217-218 of
# 851 module files match the package, 507-508 differ, 126 are missing (63
# modules, e.g. systemd-homed, powerprofiles, kmscon), and `mysql` is in use but
# not in the package.
#
# THE FIX
#
# When the store is /etc/selinux and the package left modules in
# /var/lib/selinux, the package's modules replace modules/100 and the
# /var/lib/selinux copy is deleted. `semodule -n -B` then compiles the package's
# policy without loading it.
#
# TUNAOS_SELINUX_ROOT prefixes every path, so the same code runs against a
# fixture tree (tests/regressions/test_issue_6079_*.py) or a mounted image.

_selstore_root() { printf '%s' "${TUNAOS_SELINUX_ROOT:-}"; }

# SELINUXTYPE from the target's /etc/selinux/config; targeted when absent.
_selstore_type() {
	local t=""
	if [[ -r "$(_selstore_root)/etc/selinux/config" ]]; then
		t=$(sed -n 's/^SELINUXTYPE=//p' "$(_selstore_root)/etc/selinux/config" | head -1)
	fi
	printf '%s' "${t:-targeted}"
}

# store-root from semanage.conf; libsemanage's own default (/var/lib/selinux)
# when the file or the key is absent.
selstore_root() {
	local r=""
	if [[ -r "$(_selstore_root)/etc/selinux/semanage.conf" ]]; then
		r=$(sed -n 's/^[[:space:]]*store-root[[:space:]]*=[[:space:]]*//p' \
			"$(_selstore_root)/etc/selinux/semanage.conf" | tail -1)
		r="${r%"${r##*[![:space:]]}"}"
	fi
	r="${r:-/var/lib/selinux}"
	[[ "$r" == / ]] || r="${r%/}"
	printf '%s' "$r"
}

# Directory of the modules SELinux compiles the policy from.
selstore_in_use_dir() {
	printf '%s%s/%s/active/modules/100' "$(_selstore_root)" "$(selstore_root)" "$(_selstore_type)"
}

# Directory the selinux-policy-targeted RPM writes its modules to.
selstore_package_dir() {
	printf '%s/var/lib/selinux/%s/active/modules/100' "$(_selstore_root)" "$(_selstore_type)"
}

# Refuse a root or type that would make a path below it something else.
selstore_sane() {
	local root type
	root=$(_selstore_root)
	type=$(_selstore_type)
	if [[ -n "$root" && "$root" != /* ]]; then
		echo "selinux-policy-store: TUNAOS_SELINUX_ROOT must be absolute: '${root}'" >&2
		return 1
	fi
	if [[ -z "$type" || "$type" == */* || "$type" == . || "$type" == .. ]]; then
		echo "selinux-policy-store: unusable SELINUXTYPE '${type}'" >&2
		return 1
	fi
}

# True when selinux-policy-targeted is installed (dump is its file list).
selstore_package_installed() {
	local root
	root=$(_selstore_root)
	rpm ${root:+--root "$root"} -q selinux-policy-targeted >/dev/null 2>&1
}

# `rpm -q --dump` lines for the package's module files, one per line:
# path size mtime digest mode owner group isconfig isdoc rdev symlink.
selstore_package_dump() {
	local root
	root=$(_selstore_root)
	rpm ${root:+--root "$root"} -q --dump selinux-policy-targeted |
		awk -v p="/var/lib/selinux/$(_selstore_type)/active/modules/100/" \
			'index($1, p) == 1 { print }'
}

# Delete the files below $1 that the package does not list, then the
# directories that are left empty. $1 is modules/100 of the store in use.
selstore_prune_surplus() {
	local dir=$1 prefix rel f
	prefix="/var/lib/selinux/$(_selstore_type)/active/modules/100/"
	[[ -d "$dir" && "$dir" != / ]] || return 0
	local -A keep=()
	while read -r path _ _ _ mode _; do
		if (((8#${mode} & 8#170000) == 8#100000)); then
			keep["${path#"$prefix"}"]=1
		fi
	done < <(selstore_package_dump)
	while IFS= read -r -d '' f; do
		rel="${f#"${dir}"/}"
		[[ -n "${keep[$rel]:-}" ]] || rm -f -- "$f"
	done < <(find "$dir" -type f -print0)
	find "$dir" -mindepth 1 -type d -empty -delete
}
