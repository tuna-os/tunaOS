#!/usr/bin/env bash
# Aurora's platform fixes for the display, on every Aurora stack (Fedora, Arch,
# Debian). The stacks above install Aurora's kernel, Mesa and boot chain; these
# are what Aurora's own images add so the login screen comes up:
#
#   aurora-gpu-ready   loads the Apple GPU driver ahead of the udev queue and
#                      holds the login screen and the end of the splash until
#                      its render node exists (at most 25 s).
#   62-aurora-gpu-render-only.rules
#                      the GPU card has no display engine; tell Mutter to leave
#                      it alone. The display is a separate card.
#
# The files are Aurora's, unchanged, pinned by commit and sha256.
set -xeuo pipefail

PLATFORM_COMMIT=db67f0f98d17b2e26beeca008a277bd49693c23c
REMIX_COMMIT=e9a391f8cce4d09d5f7b4638b04b52ff697c4acd
PLATFORM=https://raw.githubusercontent.com/aurora-silicon/aurora-platform/${PLATFORM_COMMIT}
REMIX=https://raw.githubusercontent.com/aurora-silicon/fedora-aurora/${REMIX_COMMIT}
UNITS=/usr/lib/systemd/system

die() {
	echo "ERROR: $*" >&2
	exit 1
}

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK:?}"' EXIT

fetch() { # url, sha256, destination, mode
	local file
	file="${WORK}/$(basename "$3")"
	curl -fsSL --retry 3 "$1" -o "$file"
	echo "$2  $file" | sha256sum --check --quiet - || die "$1 does not match its pinned sha256"
	install -Dm"$4" "$file" "$3"
}

fetch "${PLATFORM}/libexec/aurora-gpu-ready" \
	811922461076741a68f6ba1f87da185ba69288cb8830f662167ff2e83b228f11 \
	/usr/lib/aurora/aurora-gpu-ready 0755
fetch "${PLATFORM}/systemd/aurora-gpu-ready.service" \
	2fc5f7782cf8776aaf1275c2f74c365d3e004304820e0245e2effe56ffa3dbf9 \
	"${UNITS}/aurora-gpu-ready.service" 0644
fetch "${REMIX}/packages/aurora-platform/62-aurora-gpu-render-only.rules" \
	feeb17ec5c2c7400d55b1611e75d7e0c7a1b7919c72d9a268631b4ecf2cb7092 \
	/usr/lib/udev/rules.d/62-aurora-gpu-render-only.rules 0644

# Whichever display manager the desktop has.
for manager in display-manager greetd plasmalogin; do
	install -d "${UNITS}/${manager}.service.d"
	printf '[Unit]\nWants=aurora-gpu-ready.service\nAfter=aurora-gpu-ready.service\n' \
		>"${UNITS}/${manager}.service.d/10-aurora-gpu-ready.conf"
done
install -d "${UNITS}/plymouth-quit.service.d" "${UNITS}/graphical.target.wants"
printf '[Unit]\nAfter=aurora-gpu-ready.service\n' \
	>"${UNITS}/plymouth-quit.service.d/10-aurora-gpu-ready.conf"
ln -sfn ../aurora-gpu-ready.service "${UNITS}/graphical.target.wants/aurora-gpu-ready.service"
