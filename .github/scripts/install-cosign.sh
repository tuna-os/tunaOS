#!/usr/bin/env bash
# install-cosign.sh VERSION [DEST] — install cosign, retrying transient CDN errors.
#
# sigstore/cosign-installer runs a single `curl -f`, so one 504 from GitHub
# releases fails the job (tunaOS#5812: sailfin:cosmic Promote, run 49887451608,
# "curl: (22) The requested URL returned error: 504"). This fetches the binary
# and upstream's cosign_checksums.txt with retries, verifies the SHA-256, and
# only then installs. A checksum mismatch fails closed and is not retried.
# The checksum file shares an origin with the binary, so it guards against
# truncated or corrupt downloads, not a compromised release.
set -euo pipefail

version="${1:?usage: install-cosign.sh VERSION [DEST_DIR] (e.g. v3.1.6)}"
dest="${2:-/usr/local/bin}"
attempts="${COSIGN_INSTALL_ATTEMPTS:-6}"
delay="${COSIGN_INSTALL_DELAY:-5}"
base="${COSIGN_RELEASE_BASE:-https://github.com/sigstore/cosign/releases/download}/${version}"

case "$(uname -m)" in
x86_64 | amd64) asset=cosign-linux-amd64 ;;
aarch64 | arm64) asset=cosign-linux-arm64 ;;
*)
	echo "install-cosign.sh: unsupported arch $(uname -m)" >&2
	exit 1
	;;
esac

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

fetch() { # url out
	local n=1
	until curl -fsSL --connect-timeout 20 --max-time 300 "$1" -o "$2"; do
		if [ "$n" -ge "$attempts" ]; then
			echo "install-cosign.sh: giving up on $1 after $n attempts" >&2
			return 1
		fi
		echo "install-cosign.sh: attempt $n/$attempts failed for $1; retrying in $((delay * n))s" >&2
		sleep $((delay * n))
		n=$((n + 1))
	done
}

fetch "${base}/${asset}" "${tmp}/${asset}"
fetch "${base}/cosign_checksums.txt" "${tmp}/cosign_checksums.txt"

expected="$(awk -v a="$asset" '$2 == a {print $1}' "${tmp}/cosign_checksums.txt")"
if [ -z "$expected" ]; then
	echo "install-cosign.sh: no checksum for ${asset} in cosign_checksums.txt" >&2
	exit 1
fi
printf '%s  %s\n' "$expected" "${tmp}/${asset}" | sha256sum -c -

chmod 0755 "${tmp}/${asset}"
if [ -w "$dest" ]; then
	install -m 0755 "${tmp}/${asset}" "${dest}/cosign"
else
	sudo install -m 0755 "${tmp}/${asset}" "${dest}/cosign"
fi
"${dest}/cosign" version
