#!/usr/bin/env bash
# Install asahi-bootbin-sync (tunaOS#779): bootc deploys never run package
# scriptlets, so update-m1n1 never re-runs after `bootc upgrade` — new
# DTBs/m1n1/U-Boot would silently never reach <ESP>/m1n1/boot.bin. This
# oneshot compares a content stamp against the ESP and regenerates boot.bin
# when stale. Apple-DT-gated: a no-op on non-Apple hardware, so it is safe
# to ship in every asahi flavor unconditionally.
#
# The script and unit are vendored next to this file (#6132). They started as
# tuna-os/bootc-installer-asahi components/asahi-bootbin-sync at b263b740.
#
# DEST is the image root: empty in a build, a scratch directory in the tests.
set -euo pipefail

SOURCE="$(cd "$(dirname "$0")" && pwd)"
DEST="${DEST:-}"
UNITS="${DEST}/usr/lib/systemd/system"

install -D -m 0755 "${SOURCE}/asahi-bootbin-sync.sh" "${DEST}/usr/libexec/asahi-bootbin-sync"
install -D -m 0644 "${SOURCE}/asahi-bootbin-sync.service" "${UNITS}/asahi-bootbin-sync.service"
install -d "${DEST}/usr/lib/systemd/system-preset"
printf 'enable asahi-bootbin-sync.service\n' \
	>"${DEST}/usr/lib/systemd/system-preset/90-asahi-bootbin-sync.preset"

# The packaged Fedora, EL10 and openSUSE configs set DTBS to /boot/dtb, and
# update-m1n1 sources its config over the environment. Let the sync script name
# the device trees it stamps; package and manual runs keep the packaged value.
for conf in "${DEST}/etc/sysconfig/update-m1n1" "${DEST}/etc/default/update-m1n1"; do
	[ -f "$conf" ] || continue
	# shellcheck disable=SC2016 # expanded by update-m1n1, not here
	printf '\nDTBS="${BOOTBIN_SYNC_DTBS:-$DTBS}"\n' >>"$conf"
done

# Verify the vendored pair is coherent (unit must exec what we installed).
grep -q "ExecStart=/usr/libexec/asahi-bootbin-sync" \
	"${UNITS}/asahi-bootbin-sync.service"

# Presets only apply to future first-boots on some flows; enable directly
# too (symlink — systemctl may be unavailable in-container).
install -d "${UNITS}/multi-user.target.wants"
ln -sf ../asahi-bootbin-sync.service \
	"${UNITS}/multi-user.target.wants/asahi-bootbin-sync.service"

echo "asahi-bootbin-sync installed"
