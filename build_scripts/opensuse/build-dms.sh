#!/usr/bin/env bash
# Build Dux Modular Shell (DMS, formerly DankMaterialShell) for openSUSE.
#
# Tumbleweed has no DMS, no Quickshell and no matugen (zypper info, 2026-12-25).
# Upstream's openSUSE packages are on OBS, which PACKAGE-SOURCING.md does not
# admit. The factory's quickshell RPM cannot serve here either: Quickshell links
# Qt's private API, so one build fits one Qt release, and Tumbleweed moves Qt on
# its own schedule. On 2026-12-25 it had Qt 6.12.1 and zypper refused the RPM:
#   nothing provides 'libQt6Gui.so.6(Qt_6.11.2_PRIVATE_API)(64bit)' needed by
#   the to be installed quickshell-0.3.0-1.x86_64
# So the image build compiles DMS against the Qt that it installs.
#
# Containerfile.opensuse runs this in the dms-build stage, for the niri image
# only, and copies OUT over the root of the desktop stage before the desktop
# install. Nothing else of the stage reaches the image. The packages that the
# result needs at run time are in tunaos.toml [desktops.niri.packages.zypper];
# verify-branding-niri.sh fails the build when one is missing.
#
# USAGE
#   build-dms.sh OUT
set -euo pipefail

out="${1:?usage: build-dms.sh OUT}"
mkdir -p "$out"
if [[ "${DESKTOP_FLAVOR:-}" != niri ]]; then
	echo "build-dms: nothing to build for DESKTOP_FLAVOR=${DESKTOP_FLAVOR:-unset}"
	exit 0
fi

# Each commit is a release tag. The DMS commit also pins its two submodules,
# dux-qt-runtime (the Quickshell runtime) and dux-qml-common.
DMS_VERSION=2.2.1
DMS_COMMIT=52f8e6d44ec9b71078787df55e31fa548709e003
DGOP_VERSION=2.2.1
DGOP_COMMIT=8a797993f9d01ad9c3cde866dc5b52ef65e962e5
MATUGEN_COMMIT=bb27a35d7f9e0f57cf638703f3d8e3182aed0304 # v4.2.0

retry() {
	local attempt=1
	until "$@"; do
		if ((attempt >= 4)); then
			echo "ERROR: failed after ${attempt} attempts: $*" >&2
			return 1
		fi
		sleep $((attempt * 5))
		attempt=$((attempt + 1))
	done
}

retry zypper --non-interactive refresh
retry zypper --non-interactive install -y --no-recommends \
	cargo cli11-devel cmake gcc-c++ git-core go make ninja pkgconf-pkg-config \
	qt6-base-private-devel qt6-declarative-private-devel \
	qt6-waylandclient-private-devel spirv-tools vulkan-headers \
	'cmake(Qt6Core)' 'cmake(Qt6DBus)' 'cmake(Qt6Network)' 'cmake(Qt6Qml)' \
	'cmake(Qt6Quick)' 'cmake(Qt6QuickControls2)' 'cmake(Qt6ShaderTools)' \
	'cmake(Qt6WaylandClient)' 'cmake(Qt6Widgets)' \
	'pkgconfig(egl)' 'pkgconfig(gbm)' 'pkgconfig(glib-2.0)' 'pkgconfig(gobject-2.0)' \
	'pkgconfig(libdrm)' 'pkgconfig(libpipewire-0.3)' 'pkgconfig(pam)' \
	'pkgconfig(polkit-agent-1)' 'pkgconfig(polkit-gobject-1)' \
	'pkgconfig(wayland-client)' 'pkgconfig(wayland-protocols)' \
	'pkgconfig(xcb)' 'pkgconfig(xkbcommon)'

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
export HOME="$work" GOPATH="$work/go" CARGO_HOME="$work/cargo"

# A git commit id is the checksum of its tree, so fetching by id is the pin.
fetch() {
	local url="$1" commit="$2" dir="$3"
	git init -q "$dir"
	retry git -C "$dir" fetch -q --depth 1 "$url" "$commit"
	git -C "$dir" checkout -q FETCH_HEAD
	[[ "$(git -C "$dir" rev-parse HEAD)" == "$commit" ]]
}
fetch https://github.com/duxlabs-dev/dux-shell "$DMS_COMMIT" "$work/dms"
retry git -C "$work/dms" submodule update -q --init --depth 1
fetch https://github.com/duxlabs-dev/dux-gop "$DGOP_COMMIT" "$work/dgop"
fetch https://github.com/InioX/matugen "$MATUGEN_COMMIT" "$work/matugen"

# The crash handler needs cpptrace, which Tumbleweed does not have.
libdir="$(rpm --eval '%{_lib}')"
cmake -S "$work/dms/dux-qt-runtime" -B "$work/runtime" -GNinja \
	-DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr \
	-DCMAKE_INSTALL_LIBDIR="$libdir" -DCMAKE_SKIP_INSTALL_RPATH=ON -DCRASH_HANDLER=OFF \
	-DDISTRIBUTOR=TunaOS -DGIT_REVISION="$DMS_COMMIT"
cmake --build "$work/runtime"
DESTDIR="$out" cmake --install "$work/runtime" --strip
rm -rf "${out:?}/usr/include" "${out:?}/usr/${libdir}/pkgconfig" "${out:?}/usr/${libdir}/libdux-qt-runtime.so"

# build-distro: the UI is inside the binary, and `dms` never updates itself.
make -C "$work/dms/core" build-distro VERSION="$DMS_VERSION" COMMIT="${DMS_COMMIT:0:8}" BUILD_TIME=unknown
install -Dm0755 "$work/dms/core/bin/dms" "$out/usr/bin/dms"
install -Dm0644 "$work/dms/assets/systemd/dms.service" "$out/usr/lib/systemd/user/dms.service"
install -Dm0644 "$work/dms/assets/polkit/dev.duxlabs.shell.rules" \
	"$out/usr/share/polkit-1/rules.d/dev.duxlabs.shell.rules"
install -Dm0644 -t "$out/usr/share/applications" "$work"/dms/assets/*.desktop
install -Dm0644 "$work/dms/assets/dev.duxlabs.shell.svg" \
	"$out/usr/share/icons/hicolor/scalable/apps/dev.duxlabs.shell.svg"

(cd "$work/dgop" && CGO_ENABLED=0 go build -trimpath -ldflags "-s -w -X main.Version=v${DGOP_VERSION}" \
	-o "$out/usr/bin/dgop" ./cmd/dgop)
retry cargo install --locked --quiet --path "$work/matugen" --root "$work/matugen-out"
install -Dm0755 "$work/matugen-out/bin/matugen" "$out/usr/bin/matugen"

for doc in dms:LICENSE dms/dux-qt-runtime:LICENSE dms/dux-qt-runtime:LICENSE-GPL dgop:LICENSE matugen:LICENSE; do
	src="${doc%%:*}"
	install -Dm0644 "$work/${src}/${doc##*:}" "$out/usr/share/licenses/tunaos-${src##*/}/${doc##*:}"
done
echo "build-dms: DMS ${DMS_VERSION} in ${out}"
