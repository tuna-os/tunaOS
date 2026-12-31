#!/usr/bin/env bash
# Build our GNOME installer on Rune (tuna-os/installer, gnome-rune/) from the
# pinned commit into OUTDIR/gnome-rune, a destdir tree. It drives fishermand.
# Runs in the throwaway payload stage of Containerfile.live on a Fedora builder.
#
# Usage: frontends/gnome/build.sh OUTDIR
#
# MEDIUM_GNOME_FRONTEND=gnome-setup builds gnome-setup instead: the Snapper
# medium keeps it (snapper/medium-payload.sh).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${1:?usage: build.sh OUTDIR}"
if [[ "${MEDIUM_GNOME_FRONTEND:-rune}" == gnome-setup ]]; then
	exec "${HERE}/../gnome-setup/build.sh" "${OUT}"
fi

# Fedora 43 ships an older Rust than the installer needs. rustup-init is pinned
# by checksum, as in toolchain/Containerfile.debian, and rustup then takes the
# release that rust-toolchain.toml of the installer names.
RUSTUP_VERSION=1.29.3
case "$(uname -m)" in
x86_64) rustup_arch=x86_64-unknown-linux-gnu rustup_sha=b1c8cb14e30889e7e2999e6b69e62d9e9b9ffc0f4df8180564d306d9680e6c55 ;;
aarch64) rustup_arch=aarch64-unknown-linux-gnu rustup_sha=9f608c142e0e38a78957d0661ba1dfaf0b6fb37184cfaa4b9a0aa57af6184282 ;;
*)
	echo "gnome build: no pinned rustup for $(uname -m)" >&2
	exit 1
	;;
esac

dnf -y install --setopt=install_weak_deps=False git gcc gcc-c++ cmake curl

# shellcheck disable=SC1091
source "${HERE}/PIN"
[[ "${INSTALLER_PIN}" =~ ^[0-9a-f]{40}$ ]] || {
	echo "gnome build: INSTALLER_PIN must be a full 40-hex commit, got '${INSTALLER_PIN}'" >&2
	exit 1
}
work="$(mktemp -d)"
trap 'rm -rf -- "${work}"' EXIT
git init -q "${work}/src"
git -C "${work}/src" fetch -q --depth 1 "${INSTALLER_REPO}" "${INSTALLER_PIN}"
git -C "${work}/src" checkout -q FETCH_HEAD
[[ "$(git -C "${work}/src" rev-parse HEAD)" = "${INSTALLER_PIN}" ]]

export RUSTUP_HOME="${work}/rustup" CARGO_HOME="${work}/cargo"
export CARGO_PROFILE_RELEASE_STRIP=true
curl --fail --silent --show-error --location \
	"https://static.rust-lang.org/rustup/archive/${RUSTUP_VERSION}/${rustup_arch}/rustup-init" \
	-o "${work}/rustup-init"
echo "${rustup_sha}  ${work}/rustup-init" | sha256sum --check --strict
chmod +x "${work}/rustup-init"
"${work}/rustup-init" -y --profile minimal --default-toolchain none --no-modify-path

# In gnome-rune/, so that rustup reads its rust-toolchain.toml.
(cd "${work}/src/gnome-rune" && "${CARGO_HOME}/bin/cargo" build --locked --release)

install -D -m 0755 "${work}/src/gnome-rune/target/release/bootc-installer-gnome" \
	"${OUT}/gnome-rune/usr/bin/bootc-installer-gnome"
install -D -m 0644 "${work}/src/LICENSE.txt" \
	"${OUT}/gnome-rune/usr/share/licenses/bootc-installer/LICENSE"
echo "gnome-rune ${INSTALLER_PIN} built into ${OUT}/gnome-rune"
