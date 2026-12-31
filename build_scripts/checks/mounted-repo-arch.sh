#!/usr/bin/env bash
# mounted-repo-arch.sh DIR -- fail unless the mounted package repository has
# RPMs for this build's architecture.
#
# Containerfile.el10 picks the GNOME 50 repository by TARGETARCH. buildah 1.46.1
# fills the automatic TARGETARCH with the HOST's architecture in a FROM line, so
# a `podman build --platform` that does not pass --build-arg TARGETARCH can
# mount the other architecture's repository (tunaOS#5973). The engine passes it
# (scripts/build-image-inner.sh); this catches every other caller.
set -euo pipefail

dir="${1:?usage: mounted-repo-arch.sh DIR}"
arch="$(uname -m)"
match="$(find "${dir}" -type f -name "*.${arch}.rpm" -print -quit)"
if [[ -z "${match}" ]]; then
	echo "ERROR: ${dir} has no ${arch} RPMs, so it is not the repository for this build." >&2
	echo "       Pass --build-arg TARGETARCH=amd64 or arm64 to match --platform (tunaOS#5973)." >&2
	exit 1
fi
