#!/usr/bin/env bash
# Make SELinux compile its policy from the installed selinux-policy-targeted
# modules (tunaOS#6079). The mechanism is documented in
# build_scripts/lib/selinux-policy-store.sh.
#
# Run it after the last package transaction that can replace selinux-policy,
# before selinux-home-labels.sh: `semodule -B` regenerates file_contexts.homedirs.
# Does nothing unless store-root is /etc/selinux and the package left modules in
# /var/lib/selinux. Idempotent.
set -euo pipefail
# shellcheck source=build_scripts/lib/selinux-policy-store.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/selinux-policy-store.sh"

selstore_sane

if [[ "$(selstore_root)" != /etc/selinux ]]; then
	echo "selinux-policy-store: store-root is '$(selstore_root)', not /etc/selinux; nothing to do" >&2
	exit 0
fi
src=$(selstore_package_dir)
dst=$(selstore_in_use_dir)
if [[ ! -d "$src" ]]; then
	echo "selinux-policy-store: no package modules at ${src}; nothing to do" >&2
	exit 0
fi

# rpm-ostree links /var/lib/selinux to /etc/selinux (failure-catalog row 246).
# Both paths are then one directory: the package already wrote into the store in
# use, and deleting the "package copy" would delete the active modules. Leftover
# base-only modules are left for the gate to report.
if [[ -L "$(_selstore_root)/var/lib/selinux" || "$src" -ef "$dst" ]]; then
	echo "selinux-policy-store: ${src} is the store in use; nothing to replace" >&2
	exit 0
fi

# Copy beside the target and swap, so a failed copy leaves the old modules and
# the package copy in place.
new="${dst}.new"
mkdir -p "$(dirname "$dst")"
rm -rf "$new"
cp -a "$src" "$new"
rm -rf "$dst"
mv "$new" "$dst"
rm -rf "$src"
echo "selinux-policy-store: replaced ${dst} with the package modules from ${src}" >&2

# Force copy-up of the store into the top layer: libsemanage commits with
# renames (tmp -> active) that fail with EXDEV/ENOTEMPTY on a lower overlayfs
# directory (see build_scripts/overlay/overrides/nvidia/20-nvidia.sh).
store="$(_selstore_root)$(selstore_root)/$(_selstore_type)"
rm -rf "${store}/tmp" "${store}/previous" "${store}.copyup"
cp -a "$store" "${store}.copyup"
rm -rf "$store"
mv "${store}.copyup" "$store"

semodule -n -B
