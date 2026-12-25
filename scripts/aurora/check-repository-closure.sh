#!/usr/bin/env bash
# Refuse a package set in which a package Requires something that neither the
# set nor the release's own Fedora repositories provide.
#
# Adapted from scripts/check-repository-closure in aurora-silicon/fedora-aurora
# at e4a5f7c62e55b8cc1438f5468ab955b28c880d9f.
# Copyright (c) 2021 The Asahi Linux contributors. MIT licence: see
# LICENSE.fedora-aurora beside this file.
#
# Changed for tunaOS: the set may be a repository that already has metadata
# (the pinned Aurora release), and may be cut to the allowlist that the image
# build installs from, so a dependency left off the allowlist fails here.
#
# Run it inside a disposable Fedora container of the release of the image.
# usage: check-repository-closure.sh <directory> [name,name,...]
#   <directory>  a repository (it has repodata/) or a directory of binary RPMs
#   name,...     the allowlist; every name must be in the repository
# CLOSURE_ARCH sets the architecture to solve for (default: aarch64).
set -euo pipefail

set_dir=$(cd -- "${1:?directory of the repository or of the RPMs}" && pwd)
allow=${2:-}
arch=${CLOSURE_ARCH:-aarch64}

dnf install -y dnf5-plugins createrepo_c >/dev/null
work=$(mktemp -d)
trap 'rm -rf "${work:?}"' EXIT

if [[ -d $set_dir/repodata ]]; then
	repo=$set_dir
else
	shopt -s nullglob
	packages=("$set_dir"/*.rpm)
	shopt -u nullglob
	if ((! ${#packages[@]})); then
		echo "No RPMs in $set_dir" >&2
		exit 1
	fi
	# The index goes beside the set, not into it.
	repo=$work/repo
	mkdir "$repo"
	createrepo_c --quiet --outputdir "$repo" "$set_dir"
fi

# Priority 1, as install-aurora-stack.sh gives the Aurora repository.
opts=(--forcearch="$arch" --repofrompath=aurora-candidate,"$repo"
	--setopt=aurora-candidate.priority=1)
if [[ -n $allow ]]; then
	opts+=(--setopt=aurora-candidate.includepkgs="$allow")
else
	# An exclude on the machine would hide a package from the check.
	opts+=(--setopt=disable_excludes='*')
fi

# A check of no packages passes, so prove first that the packages are there.
if [[ -n $allow ]]; then
	available=$(LC_ALL=C dnf5 -q "${opts[@]}" repoquery --repo=aurora-candidate \
		--available --queryformat '%{name}\n')
	missing=()
	for name in ${allow//,/ }; do
		grep -qxF -- "$name" <<<"$available" || missing+=("$name")
	done
	if ((${#missing[@]})); then
		echo "Allowlisted packages that the repository does not have: ${missing[*]}" >&2
		exit 1
	fi
fi

status=0
LC_ALL=C dnf5 "${opts[@]}" repoclosure --check=aurora-candidate >"$work/closure.log" 2>&1 || status=$?
cat "$work/closure.log"
# grep status 1 is "no match". A match, or a grep that fails, ends the check.
found=0
grep -qF 'unresolved deps' "$work/closure.log" || found=$?
if ((found != 1 || status)); then
	echo "Dependency closure failed (dnf5 repoclosure status $status)" >&2
	exit 1
fi
echo "Every Requires resolves from the set and Fedora $(rpm --eval '%{fedora}') ($arch)"
