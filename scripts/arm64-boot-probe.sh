#!/usr/bin/env bash
# arm64-boot-probe.sh <image ref> <work dir>
#
# Install an arm64 image to a raw disk with `bootc install to-disk`, then boot
# that disk on QEMU's `virt` machine. Run as root on an aarch64 host.
#
# Pass: a login prompt on the serial console. That covers the bootloader, the
# kernel, the initramfs and the root mount. It says nothing about a rendered
# desktop or the installer. It is a probe, not a gate: nothing waits for it.
# arm64-boot-probe.yml runs it weekly, by hand, and on a pull request that
# changes the workflow or this script.
#
# The desktop contract marker is always reported. It is judged only with
# REQUIRE_CONTRACT=1: then `fail` or `absent` fails the run, and `ok` or
# `waived` passes. The contract unit has a 300 s limit in images that
# install-desktop.sh builds now; this machine has no DRM render node.
#
# <work dir> receives install.log, serial.log and verdict.json. The verdict is
# written on every exit after the argument and host checks (exit 2).
#
# Environment: PODMAN names the binary; BOOT_TIMEOUT (seconds, default 2400)
# bounds the wait for the prompt; MARKER_TIMEOUT (default 420) bounds the wait
# for the marker after it; REQUIRE_CONTRACT (default 0) is described above;
# POLL_INTERVAL (default 10) is the time between two reads of the console;
# FIRMWARE_CODE / FIRMWARE_VARS override the AAVMF images.
set -euo pipefail

image="${1:-}"
work="${2:-}"
if [[ -z "$image" || -z "$work" ]]; then
	echo "usage: arm64-boot-probe.sh <image ref> <work dir>" >&2
	exit 2
fi
if [[ "$(uname -m)" != aarch64 ]]; then
	echo "ERROR: this probe needs an aarch64 host, not $(uname -m)" >&2
	exit 2
fi
PODMAN="${PODMAN:-podman}"
BOOT_TIMEOUT="${BOOT_TIMEOUT:-2400}"
MARKER_TIMEOUT="${MARKER_TIMEOUT:-420}"
REQUIRE_CONTRACT="${REQUIRE_CONTRACT:-0}"
POLL_INTERVAL="${POLL_INTERVAL:-10}"
code="${FIRMWARE_CODE:-/usr/share/AAVMF/AAVMF_CODE.fd}"
vars="${FIRMWARE_VARS:-/usr/share/AAVMF/AAVMF_VARS.fd}"

mkdir -p "$work"
work="$(readlink -f "$work")"
cd "$(dirname "${BASH_SOURCE[0]}")/.."
disk="$work/disk.raw"
serial="$work/serial.log"
rm -f "$disk" "$serial" "$work/install.log" "$work/verdict.json"

stage=probe
backend=""
sealed=""
accel=""
login=false
marker=absent
qemu_pid=""
# shellcheck disable=SC2329 # run by the EXIT trap
finish() {
	local rc=$? result=fail loop
	[[ "$rc" -eq 0 ]] && result=pass
	if [[ -n "$qemu_pid" ]]; then
		kill "$qemu_pid" 2>/dev/null || true
		wait "$qemu_pid" 2>/dev/null || true
	fi
	# bootc makes the loop device inside the container. An install that stops
	# half way can leave it attached to the disk.
	while IFS= read -r loop; do
		[[ -z "$loop" ]] || losetup -d "$loop" || true
	done < <(losetup -n -O NAME -j "$disk" 2>/dev/null || true)
	jq -n --arg image "$image" --arg stage "$stage" --arg backend "$backend" --arg sealed "$sealed" \
		--arg accel "$accel" --argjson login "$login" --arg marker "$marker" --arg result "$result" '
		def known: if . == "" then null else . end;
		{image: $image, stage: $stage, backend: ($backend | known),
		 sealed: (if $sealed == "" then null else $sealed == "1" end),
		 accel: ($accel | known), login: $login, contract_marker: $marker, result: $result}
	' | tee "$work/verdict.json"
}
trap finish EXIT

# ── probe ────────────────────────────────────────────────────────────────────
# probe_image_backend has a 300 s limit, so pull first: the limit must not
# include the download.
"$PODMAN" image exists "$image" || "$PODMAN" pull -q "$image"
# shellcheck source=lib/backend.sh
source scripts/lib/backend.sh
if ! probe="$(probe_image_backend "$image" "$PODMAN")"; then
	echo "FAIL probe: could not read the bootc backend of ${image}" >&2
	exit 1
fi
echo "== image probe: $(tr '\n' ' ' <<<"$probe")"
backend="$(sed -n 's/^BACKEND=//p' <<<"$probe")"
sealed="$(sed -n 's/^SEALED=//p' <<<"$probe")"
# The same choices as build-qcow2.sh: a sealed rootfs needs fs-verity, which
# the xfs default of 00-tunaos.toml does not have.
install_args=()
case "$backend" in
ostree) ;;
composefs-native) install_args+=(--composefs-backend) ;;
*)
	echo "FAIL probe: the bootc backend of ${image} is '${backend}'; no install arguments are known for it" >&2
	exit 1
	;;
esac
[[ "$sealed" == 1 ]] && install_args+=(--filesystem ext4)

# ── install ──────────────────────────────────────────────────────────────────
stage=install
truncate -s 24G "$disk"
if ! "$PODMAN" run --rm --privileged --pid=host --security-opt label=type:unconfined_t \
	-v /dev:/dev -v /var/lib/containers:/var/lib/containers -v "$work:/output" \
	-v "$PWD/system_files/usr/lib/bootc/install/00-tunaos.toml:/usr/lib/bootc/install/00-tunaos.toml:ro" \
	"$image" bootc install to-disk --via-loopback --generic-image --wipe "${install_args[@]}" \
	--karg console=ttyAMA0,115200 --karg systemd.journald.forward_to_console=1 \
	--karg tunaos.countme=0 /output/disk.raw 2>&1 | tee "$work/install.log"; then
	echo "FAIL install: bootc install to-disk failed" >&2
	exit 1
fi

# ── boot ─────────────────────────────────────────────────────────────────────
stage=boot
cp "$vars" "$work/vars.fd"
# Not `max` under TCG: QEMU 8.2.2 corrupts guest RAM through FEAT_MOPS
# (#2989, failure catalog row 287).
accel=tcg cpu=neoverse-n1
[[ -w /dev/kvm ]] && accel=kvm cpu=max
: >"$serial"
qemu-system-aarch64 -machine virt -cpu "$cpu" -accel "$accel" -smp 4 -m 4096 \
	-drive if=pflash,format=raw,readonly=on,file="$code" \
	-drive if=pflash,format=raw,file="$work/vars.fd" \
	-drive if=virtio,format=raw,file="$disk" \
	-display none -serial "file:$serial" -monitor none -nic none &
qemu_pid=$!
echo "== booting under ${accel}, serial log ${serial}, up to ${BOOT_TIMEOUT}s"

# The space (or line start) before `login:` keeps out journal lines such as
# `pam_unix(login:session)`, which this boot also forwards to the console.
has_login() { grep -qaE '(^|[[:space:]])login:' "$serial"; }
qemu_runs() { kill -0 "$qemu_pid" 2>/dev/null; }

start=$SECONDS
until has_login; do
	if ! qemu_runs; then
		# The prompt can arrive between the last read and the exit.
		has_login && break
		echo "FAIL boot: QEMU exited after $((SECONDS - start))s without a login prompt" >&2
		tail -n 60 "$serial"
		exit 1
	fi
	if ((SECONDS - start >= BOOT_TIMEOUT)); then
		echo "FAIL boot: no serial login prompt in ${BOOT_TIMEOUT}s" >&2
		tail -n 60 "$serial"
		exit 1
	fi
	sleep "$POLL_INTERVAL"
done
login=true
echo "PASS boot: serial login prompt after $((SECONDS - start))s"

start=$SECONDS
while ! grep -qaE 'TUNAOS_DESKTOP_CONTRACT_(OK|FAIL|WAIVED)' "$serial" && qemu_runs &&
	((SECONDS - start < MARKER_TIMEOUT)); do
	sleep "$POLL_INTERVAL"
done
# A failing contract prints one marker for each reason, so FAIL wins.
for word in FAIL WAIVED OK; do
	if grep -qa "TUNAOS_DESKTOP_CONTRACT_${word}" "$serial"; then
		marker="${word,,}"
		break
	fi
done
if [[ "$REQUIRE_CONTRACT" != 1 ]]; then
	echo "== desktop contract marker (information only): ${marker}"
	exit 0
fi
echo "== desktop contract marker (required): ${marker}"
if [[ "$marker" != ok && "$marker" != waived ]]; then
	stage=contract
	echo "FAIL contract: the desktop contract marker is '${marker}', not 'ok' or 'waived'" >&2
	tail -n 60 "$serial"
	exit 1
fi
