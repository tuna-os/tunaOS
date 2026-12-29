#!/usr/bin/env bash
# Keep the compose-time edits of a bootc base across a package upgrade
# (tunaOS#6085).
#
# A bootc base is composed by rpm-ostree, which edits and removes files that
# packages own. Those files are not %config(noreplace), so an upgrade in the
# build writes the package's copy back. On centos-bootc:stream10 an upgrade of
# all but the kernel on 2026-12-24 did this to file_contexts.subs_dist (home
# directories became default_t and the build failed),
# /usr/lib/kernel/install.conf (layout=ostree), tmpfiles.d/provision.conf
# (/var/roothome/.ssh) and several grub2 files that the compose had removed.
#
# `rpm -Va` is the list of those edits, so no list of files is kept here. After
# the upgrade, an edit that is gone (the path equals its package again) is made
# again:
#   - changed content or link target: the base's copy comes back.
#   - changed mode or owner only: the base's mode and owner come back. The
#     content stays, because the upgrade can have brought a newer one.
#   - a file that was missing is removed again.
# A path that still differs was kept by rpm, or changed by a scriptlet (a new
# user in /etc/passwd), and stays as it is. Python's *.pyc files are left out:
# the compose regenerates them, and an old one must not go over the cache of a
# newer module.
#
# The SELinux module store and compiled policy are left out too (tunaOS#6079).
# The base has no package files in /var/lib/selinux, so `rpm -Va` lists them as
# missing. The upgrade links /var/lib/selinux to /etc/selinux, those paths then
# exist, and removing them "again" deletes the modules in use (modules/100),
# also when the policy package did not change. semodule then fails with `Failed
# to resolve typealiasactual statement` on modules/200/container. Run
# selinux-policy-store.sh after the restore: it makes the store match the
# installed package.

# One line for each path that differs from its package: "c /path" for content or
# a link target, "m /path" for mode or owner only, "- /path" for a missing path.
# %ghost files have no packaged content and are left out. `rpm -V` exits
# non-zero when it finds a difference, so only a failure with no output is an
# error. TUNAOS_SELINUX_ROOT is a test root.
_base_edits_list() {
	local out line flags path
	out="$(rpm -Va --nodeps --noscripts --nomtime)" || [[ -n "$out" ]] || return 1
	while IFS= read -r line; do
		# "S.5....T.  c /path" or "missing     /path"
		[[ "$line" =~ ^([^ ]+)\ +(([cdlr])\ )?(/.*)$ ]] || continue
		flags="${BASH_REMATCH[1]}" path="${BASH_REMATCH[4]}"
		[[ "$path" != *.pyc ]] || continue
		case "${path#"${TUNAOS_SELINUX_ROOT:-}"}" in
		/var/lib/selinux/* | /etc/selinux/*/active/* | /etc/selinux/*/policy/*) continue ;;
		esac
		case "$flags" in
		missing) echo "- $path" ;;
		*[S5L]*) echo "c $path" ;;
		*[MUG]*) echo "m $path" ;;
		esac
	done <<<"$out"
}

# The links that enable a unit: one line each. TUNAOS_UNIT_ROOT is a test root.
_base_edits_unit_links() {
	local root="${TUNAOS_UNIT_ROOT:-}" unit_dir
	for unit_dir in /etc/systemd/system /usr/lib/systemd/system; do
		[[ -d "$root$unit_dir" ]] || continue
		find "$root$unit_dir" -type l \( -path "*.wants/$1" -o -path "*.requires/$1" \)
	done
}

# base_edits_save DIR [UNIT...]: record the edits, with what is needed to make
# them again, and which of the units are disabled.
base_edits_save() {
	local dir="$1" kind path unit
	shift
	_base_edits_list >"$dir/list"
	: >"$dir/disabled"
	for unit in "$@"; do
		[[ -n "$(_base_edits_unit_links "$unit")" ]] || echo "$unit" >>"$dir/disabled"
	done
	while read -r kind path; do
		if [[ "$kind" == c && (-L "$path" || -f "$path") ]]; then
			mkdir -p "$dir/files${path%/*}"
			cp -a "$path" "$dir/files$path"
		elif [[ "$kind" == m && -e "$path" ]]; then
			mkdir -p "$dir/meta${path%/*}"
			stat -c '%u:%g %a' "$path" >"$dir/meta$path.stat"
		fi
	done <"$dir/list"
}

# base_edits_restore DIR: make the edits again that the upgrade undid.
base_edits_restore() {
	local dir="$1" kind path now owner mode unit link
	now="$(_base_edits_list)"
	# Reverse order: the content of a directory comes before the directory.
	while read -r kind path; do
		if [[ "$kind" == - ]]; then
			if [[ -d "$path" && ! -L "$path" ]]; then
				# A directory with new content stays.
				rmdir --ignore-fail-on-non-empty "$path"
			elif [[ -e "$path" || -L "$path" ]]; then
				rm -f "$path"
				echo "base edits: removed again: $path"
			fi
			continue
		fi
		# Gone with the upgrade, or still different from the package.
		[[ -e "$path" || -L "$path" ]] || continue
		! grep -qxF -- "$kind $path" <<<"$now" || continue
		if [[ "$kind" == c && (-e "$dir/files$path" || -L "$dir/files$path") ]]; then
			cp -a --remove-destination -T "$dir/files$path" "$path"
		elif [[ "$kind" == m && -f "$dir/meta$path.stat" ]]; then
			read -r owner mode <"$dir/meta$path.stat"
			# chown drops file capabilities, also when the owner stays.
			[[ "$(stat -c '%u:%g' "$path")" == "$owner" ]] || chown "$owner" "$path"
			chmod "$mode" "$path"
		else
			continue
		fi
		echo "base edits: restored: $path"
	done < <(LC_ALL=C sort -r -k2 "$dir/list")
	# A unit that was disabled stays disabled, with or without a packaged link.
	if [[ -f "$dir/disabled" ]]; then
		while read -r unit; do
			while read -r link; do
				rm -f "$link"
				echo "base edits: disabled again: $unit ($link)"
			done < <(_base_edits_unit_links "$unit")
		done <"$dir/disabled"
	fi
}
