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

semodule -n -B
