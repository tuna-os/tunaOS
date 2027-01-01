#!/usr/bin/env bash
# Oh My Pi (omp, github.com/can1357/oh-my-pi, MIT): the backend of the Agents
# app (org.tunaos.Agents), which runs the host's omp for sign-in and chat.
# Installing it starts nothing: Tuna's agent features stay off until the person
# picks an agent (org.tuna.shell default-agent is empty).
#
# The release binary carries its payload in the ELF file: never strip it. It
# needs glibc 2.17 or later and nothing else, so every base runs the same file.
#
# install-desktop.sh sources this hook, so the work is in a subshell.
# scripts/check-download-checksums.py checks the checksums against the
# release's SHA256SUMS.txt.
# renovate: datasource=github-releases depName=can1357/oh-my-pi
_TUNA_OMP_VERSION="v19.7.0"

_tuna_omp_install() (
	set -euo pipefail
	root="${TUNAOS_OMP_ROOT:-}"
	url="https://github.com/can1357/oh-my-pi/releases/download/${_TUNA_OMP_VERSION}"
	arch="$(uname -m | sed 's/x86_64/x64/;s/aarch64/arm64/')"
	case "$arch" in
	x64) OMP_SHA256="105989583211dddb13a9c56c0e671f380e33f15ab7f7e4a04250e7eaa441a216" ;;
	arm64) OMP_SHA256="00f305e4c1f233ff96893ed0c2483a00caa2b73277da087e3d6284c4c9372435" ;;
	*)
		echo "ERROR: unsupported omp architecture: ${arch}" >&2
		return 1
		;;
	esac
	OMP_LICENSE_SHA256="16c45f9d667442781f03fa198914cc39abcaa48ec5ed8f644643e554ca2fbf63"

	tmp="$(mktemp -d)"
	trap 'rm -rf -- "$tmp"' EXIT
	curl --retry 3 --fail -sSL -o "$tmp/omp" "${url}/omp-linux-${arch}"
	curl --retry 3 --fail -sSL -o "$tmp/LICENSE" "${url}/LICENSE"
	printf '%s  %s\n' "$OMP_SHA256" "$tmp/omp" "$OMP_LICENSE_SHA256" "$tmp/LICENSE" |
		sha256sum --check --strict
	install -Dm0755 "$tmp/omp" "${root}/usr/bin/omp"
	install -Dm0644 "$tmp/LICENSE" "${root}/usr/share/licenses/omp/LICENSE"

	# The installed file must run on this base and be the pinned version.
	mkdir "$tmp/home"
	reported="$(HOME="$tmp/home" "${root}/usr/bin/omp" --version)"
	[[ "$reported" == "omp/${_TUNA_OMP_VERSION#v}" ]] || {
		echo "ERROR: /usr/bin/omp reports '${reported}', not ${_TUNA_OMP_VERSION}" >&2
		return 1
	}
)
_tuna_omp_install
