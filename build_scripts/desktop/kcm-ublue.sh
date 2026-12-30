#!/usr/bin/env bash
# Build and install kcm_ublue, set up Bazaar Flatpak, and copy oversteer
# udev rules.
#
# Called during KDE image builds (kde.sh "base" or "extra").
# Uses pinned versions from image-versions.yaml (managed by Renovate).
#
# These packages were previously pulled from the ublue-os/packages COPR,
# which dropped EPEL/CentOS chroots (~2026-06-08).

set -xeuo pipefail

source /run/context/build_scripts/lib.sh

rpmdb_stage2_guard

# kcm_ublue and its build tooling come from dnf/COPR. On RPM-less distros
# (openSUSE/Gentoo/Arch) skip it rather than fail with "dnf: command not found".
if ! command -v dnf &>/dev/null; then
	echo "kcm-ublue.sh: skipping (no dnf available)"
	return 0 2>/dev/null || exit 0
fi

printf "::group:: === KCM Ublue + Bazaar + Oversteer Udev ===\n"

# ---- Version pins --------------------------------------------------------
VERSIONS_FILE="${VERSIONS_FILE:-/run/context/image-versions.yaml}"
KCM_UBLUE_REF=$(grep '^\s*kcm_ublue:' "$VERSIONS_FILE" 2>/dev/null | sed 's/.*"\(.*\)".*/\1/')
if [[ ! "$KCM_UBLUE_REF" =~ ^[0-9a-f]{40}$ ]]; then
	echo "ERROR: kcm_ublue must be a 40-character commit SHA" >&2
	return 1 2>/dev/null || exit 1
fi

# renovate: datasource=git-refs depName=bazaar-org/krunner-bazaar ref=v1.4.0
KRUNNER_BAZAAR_REF="323fc8d684a60a7f864964e97d55371bd6a74d9c"
if [[ ! "$KRUNNER_BAZAAR_REF" =~ ^[0-9a-f]{40}$ ]]; then
	echo "ERROR: krunner_bazaar_src must be a 40-character commit SHA" >&2
	return 1 2>/dev/null || exit 1
fi

OVERSTEER_REF=$(grep '^\s*oversteer_udev:' "$VERSIONS_FILE" 2>/dev/null | sed 's/.*"\(.*\)".*/\1/')
if [[ ! "$OVERSTEER_REF" =~ ^[0-9a-f]{40}$ ]]; then
	echo "ERROR: oversteer_udev must be a 40-character commit SHA" >&2
	return 1 2>/dev/null || exit 1
fi

ARCH=$(uname -m)
# GitHub release arch naming: x86_64 → x86_64, aarch64 → aarch64
RPM_ARCH="$ARCH"

# ---- kcm_ublue: build from source ----------------------------------------
echo "Building kcm_ublue ${KCM_UBLUE_REF} from source..."

# Install build dependencies (removed after build).
# Fedora and EPEL10 name the C++ compiler `gcc-c++` and prefix the KF6
# Frameworks packages with `k` (`kf6-kconfig-devel`, `kf6-ki18n-devel`, etc.);
# the earlier unprefixed names (`gcc-g++`, `kf6-config-devel`, ...) matched no
# RPM in any active repo and caused every bonito:kde / yellowfin:kde build to
# skip kcm_ublue with a missing-deps warning (tunaOS#5587).
BUILD_DEPS=(
	git
	cmake
	gcc-c++
	extra-cmake-modules
	kf6-kcmutils-devel
	kf6-kconfig-devel
	kf6-kconfigwidgets-devel
	kf6-kcoreaddons-devel
	kf6-ki18n-devel
	kf6-kauth-devel
	kf6-kcodecs-devel
	kf6-kcolorscheme-devel
	kf6-kservice-devel
	kf6-kwidgetsaddons-devel
	qt6-qtbase-devel
	qt6-qtdeclarative-devel
	qt6-qttools-devel
	gtest-devel
)

# kcm_ublue is built from source and needs the KF6 / Qt6 *-devel headers.
# Those aren't in every EL repo set — if any build dep is missing from the
# active repos (#285), skip the source build with a warning rather than failing
# the image. kcm_ublue is a nice-to-have KDE control module, not essential to a
# working desktop.
missing_deps=()
for pkg in "${BUILD_DEPS[@]}"; do
	if ! dnf repoquery --available --qf '%{name}\n' "$pkg" 2>/dev/null | grep -qx "$pkg"; then
		missing_deps+=("$pkg")
	fi
done

# The cleanup below removes only what this build adds. The image keeps the
# packages it already had: 10-base-packages.sh installs gcc-c++ for Homebrew
# source builds, and krunner-bazaar compiles with it right after this
# (canary bonito:kde, run 50285103792, removed it).
added_deps=()
for pkg in "${BUILD_DEPS[@]}"; do
	rpm -q "$pkg" >/dev/null 2>&1 || added_deps+=("$pkg")
done

if ((${#missing_deps[@]} > 0)); then
	printf '::warning title=kcm_ublue skipped (%s)::build deps unavailable in the active repos: %s\n' \
		"${IMAGE_NAME:-?}" "${missing_deps[*]}"
	echo "Skipping kcm_ublue source build."
elif ! dnf_retry -y install "${BUILD_DEPS[@]}"; then
	# The repoquery probe above only checks that a package NAME resolves in
	# the active repos — it can't see a broken *dependency* of that package.
	# tuna-os/tunaOS#1555: cmake existed in the Hummingbird repo index (probe
	# passed), but its own libjsoncpp.so.26/librhash.so.1 providers didn't,
	# so this install still failed and — before this branch existed — took
	# the whole image down under `set -e`. Same "nice to have, not
	# essential" call as the missing-package case above.
	printf '::warning title=kcm_ublue skipped (%s)::dnf install of build deps failed despite passing the repoquery probe — an unresolvable transitive dependency in the active repos.\n' \
		"${IMAGE_NAME:-?}"
	echo "Skipping kcm_ublue source build."
else
	BUILD_DIR=$(mktemp -d)
	trap 'rm -rf "$BUILD_DIR"' EXIT

	curl --retry 5 -fsSL "https://github.com/ledif/kcm_ublue/archive/${KCM_UBLUE_REF}.tar.gz" |
		tar --strip-components=1 -xzf - -C "$BUILD_DIR"

	cd "$BUILD_DIR"
	cmake -B build -DCMAKE_INSTALL_PREFIX=/usr
	cmake --build build
	cmake --install build
	cd - >/dev/null

	# Clean up build dependencies
	if ((${#added_deps[@]} > 0)); then
		dnf -y remove "${added_deps[@]}" || true
	fi
	dnf -y autoremove || true

	echo "kcm_ublue ${KCM_UBLUE_REF} installed."
fi

# ---- Bazaar: Flatpak app store + KRunner plugin --------------------------
# Bazaar is a Flatpak (io.github.kolunmi.Bazaar). The krunner-bazaar plugin
# talks to it over D-Bus at runtime (when the Flatpak is running).
#
# Built from source on every RPM base (Fedora and EL10 alike) — tunaOS#1323's
# package-sourcing policy audit (#1453) found this was still pulling from the
# ublue-os/packages COPR on Fedora, contradicting ROADMAP.md's own claim that
# Q2 goal #436 fully eliminated that COPR. It hadn't: this was the one
# remaining call site. EL10 already had to build from source here, because
# the COPR's krunner-bazaar RPM depends on a `bazaar` RPM that doesn't exist
# for EL10 — but the plugin only needs D-Bus at runtime, so that source build
# (a ~10s CMake KF6 plugin) works identically on Fedora. Unify on it and drop
# the COPR dependency entirely rather than keeping two paths for one plugin.
# See: ublue-os/aurora build_files/base/01-packages.sh (the COPR this
# replaces, for reference on what the plugin needs at runtime).
echo "Installing krunner-bazaar and setting up Bazaar Flatpak..."

KRUNNER_BAZAAR_SRC="/tmp/krunner-bazaar-src"

# Build deps — most already present from KDE group install. This plugin is
# optional; in particular, Hummingbird's incomplete KDE repos can report a
# package as available while failing to resolve one of its shared-library
# providers. Do not continue into a build (or let a download failure abort the
# image) after that optional dependency setup fails.
if dnf_retry -y install \
	cmake extra-cmake-modules \
	kf6-krunner-devel kf6-ki18n-devel kf6-kconfig-devel \
	qt6-qtbase-devel qt6-qtdeclarative-devel; then
	rm -rf "${KRUNNER_BAZAAR_SRC}"
	mkdir -p "${KRUNNER_BAZAAR_SRC}"
	if curl --retry 5 -fsSL "https://github.com/bazaar-org/krunner-bazaar/archive/${KRUNNER_BAZAAR_REF}.tar.gz" |
		tar --strip-components=1 -xzf - -C "${KRUNNER_BAZAAR_SRC}" &&
		cmake -B "${KRUNNER_BAZAAR_SRC}/_build" -S "${KRUNNER_BAZAAR_SRC}" \
			-DCMAKE_INSTALL_PREFIX=/usr \
			-DCMAKE_BUILD_TYPE=Release 2>&1 &&
		cmake --build "${KRUNNER_BAZAAR_SRC}/_build" --parallel "$(nproc)" &&
		cmake --install "${KRUNNER_BAZAAR_SRC}/_build"; then
		echo "krunner-bazaar ${KRUNNER_BAZAAR_REF} built and installed from source."
	else
		echo "Warning: krunner-bazaar download or build failed, skipping plugin."
	fi
else
	echo "Warning: krunner-bazaar build deps unavailable, skipping plugin."
fi
rm -rf "${KRUNNER_BAZAAR_SRC}"

# App declarations come from primary TOML through flatpak-preinstall.sh.
# The desktop operation runs that step after this KCM integration.

# Associate .flatpakref files with Bazaar (same as Aurora)
mkdir -p /usr/share/applications
if [ -f /usr/share/applications/mimeapps.list ]; then
	echo "application/vnd.flatpak.ref=io.github.kolunmi.Bazaar.desktop" >>/usr/share/applications/mimeapps.list
else
	cat >/usr/share/applications/mimeapps.list <<'EOF'
[Default Applications]
application/vnd.flatpak.ref=io.github.kolunmi.Bazaar.desktop
EOF
fi

# Remove the appstream krunner plugin — Bazaar replaces it (same as Aurora)
rm -f /usr/lib64/qt6/plugins/kf6/krunner/krunner_appstream.so

# ---- oversteer-udev: copy udev rules from upstream -----------------------
echo "Installing oversteer udev rules..."

OVERSTEER_UDEV_DIR="/usr/lib/udev/rules.d"
mkdir -p "$OVERSTEER_UDEV_DIR"

# Source: https://github.com/berarma/oversteer (upstream oversteer project)
OVERSTEER_RULES=(
	"99-logitech-wheel-perms.rules"
	"99-fanatec-wheel-perms.rules"
	"99-thrustmaster-wheel-perms.rules"
)

for rule in "${OVERSTEER_RULES[@]}"; do
	curl --retry 5 -fsSLo "${OVERSTEER_UDEV_DIR}/${rule}" \
		"https://raw.githubusercontent.com/berarma/oversteer/${OVERSTEER_REF}/data/udev/${rule}"
	echo "  ${rule}"
done

echo "oversteer udev rules installed."

printf "::endgroup::\n"
