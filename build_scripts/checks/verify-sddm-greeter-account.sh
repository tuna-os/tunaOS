#!/usr/bin/env bash
# SDDM greeter account contract: the account SDDM's sysusers entry declares
# exists in the image.
#
# SDDM runs its greeter as that account (sddm). Wolfi runs no
# systemd-sysusers when a package is installed, so the sddm recipe applies the
# entry in post-install (tunaos-packages #1221). melange's test environment
# runs no install scriptlets, so this check is where the scriptlet is proven:
# the image is built with apk, which runs it (tunaOS#5355).
#
# An image without SDDM passes.
#
# USAGE
#   verify-sddm-greeter-account.sh [--root DIR]
#
# Output, one line:
#   TUNAOS_SDDM_ACCOUNT_OK user=<name>
#   TUNAOS_SDDM_ACCOUNT_SKIP reason=no-sddm
#   TUNAOS_SDDM_ACCOUNT_FAIL user=<name> reason=<no-user|no-user-line>

set -euo pipefail

root=""
while (($#)); do
	case "$1" in
	--root)
		root="${2:?--root needs a directory}"
		shift 2
		;;
	*)
		echo "usage: $0 [--root DIR]" >&2
		exit 2
		;;
	esac
done

sysusers="${root}/usr/lib/sysusers.d/sddm.conf"
if [[ ! -f "$sysusers" ]]; then
	echo "TUNAOS_SDDM_ACCOUNT_SKIP reason=no-sddm"
	exit 0
fi

# The first `u NAME ...` line.
user="$(sed -n -E 's/^[[:space:]]*u[[:space:]]+([^[:space:]]+).*/\1/p' "$sysusers" | head -n1)"
if [[ -z "$user" ]]; then
	echo "TUNAOS_SDDM_ACCOUNT_FAIL user= reason=no-user-line"
	exit 1
fi

if ! grep -q "^${user}:" "${root}/etc/passwd"; then
	echo "TUNAOS_SDDM_ACCOUNT_FAIL user=${user} reason=no-user"
	exit 1
fi

echo "TUNAOS_SDDM_ACCOUNT_OK user=${user}"
