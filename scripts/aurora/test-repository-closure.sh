#!/usr/bin/env bash
# Inside a disposable Fedora container: check-repository-closure.sh refuses a set
# whose kernel needs an avd-fw that the set does not carry, or that the
# allowlist leaves out, and passes the set that satisfies it.
#
# Adapted from scripts/test-repository-closure in aurora-silicon/fedora-aurora
# at e4a5f7c62e55b8cc1438f5468ab955b28c880d9f.
# Copyright (c) 2021 The Asahi Linux contributors. MIT licence: see
# LICENSE.fedora-aurora beside this file.
#
# Changed for tunaOS: the probe packages carry a fixed avd-fw floor instead of
# reading Aurora's spec files, the allowlist cases are ours, and Aurora's Edge
# snapshot cases are left out, as tunaOS has no such channel.
# usage: test-repository-closure.sh
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
check=$here/check-repository-closure.sh
dnf install -y rpm-build createrepo_c dnf5-plugins >/dev/null
top=$(mktemp -d)
trap 'rm -rf "${top:?}"' EXIT

probe() { # name version release [requirement...]
	local name=$1 version=$2 release=$3 requirement
	shift 3
	{
		printf 'Name: %s\nVersion: %s\nRelease: %s\n' "$name" "$version" "$release"
		printf 'Summary: repository closure probe\nLicense: MIT\nBuildArch: noarch\n'
		for requirement in "$@"; do printf 'Requires: %s\n' "$requirement"; done
		printf '%%description\nprobe\n%%files\n'
	} >"$top/$name.spec"
	rpmbuild -bb --quiet --define "_topdir $top/build" --define "_rpmdir $top/pool" "$top/$name.spec"
}

floor='avd-fw >= 0.1-5'
# coreutils makes the release's own Fedora repositories take part.
probe kernel-aurora-core 7.3.0 41 "$floor" coreutils
probe avd-fw 0.1 4
probe avd-fw 0.1 5
pool=$top/pool/noarch
mkdir "$top/old" "$top/new"
cp "$pool/kernel-aurora-core-7.3.0-41.noarch.rpm" "$pool/avd-fw-0.1-4.noarch.rpm" "$top/old/"
cp "$pool/kernel-aurora-core-7.3.0-41.noarch.rpm" "$pool/avd-fw-0.1-5.noarch.rpm" "$top/new/"

refused() { # label check-arguments...
	local label=$1 status=0
	shift
	bash "$check" "$@" >"$top/refused.log" 2>&1 || status=$?
	cat "$top/refused.log"
	if ((! status)); then
		echo "FAIL: $label passed the closure check" >&2
		exit 1
	fi
	# It must fail for the missing dependency, not for some other error.
	grep -F "$floor" "$top/refused.log"
}

refused "a kernel beside an avd-fw below its floor" "$top/old"
refused "an allowlist that leaves avd-fw out" "$top/new" kernel-aurora-core

bash "$check" "$top/new"
bash "$check" "$top/new" kernel-aurora-core,avd-fw
if [[ -e $top/new/repodata ]]; then
	echo "FAIL: the check wrote metadata into the set" >&2
	exit 1
fi

status=0
bash "$check" "$top/new" kernel-aurora-core,avd-fw,no-such-package >"$top/missing.log" 2>&1 || status=$?
cat "$top/missing.log"
if ((! status)); then
	echo "FAIL: an allowlisted name that the set lacks passed" >&2
	exit 1
fi
grep -F 'does not have: no-such-package' "$top/missing.log"
echo "Repository closure check: PASS"
