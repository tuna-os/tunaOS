#!/bin/bash
# ci.sh STAGE — the stages of .github/workflows/ucd-bootc-spike.yml.
# Runs on a hosted runner as a user with sudo. Spike only (tunaOS#5315).
#
#   fetch    download the snaps (desktop-26-latest assets + pc-kernel)
#   build    unpack base and kernel, podman build, bootc container lint
#   install  bootc install to-disk --composefs-backend via loopback
#   boot     QEMU + OVMF; serial log, spike reports and screenshots
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/../.." && pwd)"
W="${WORK:-${ROOT}/work}"
EV="${EVIDENCE:-${ROOT}/evidence}"
mkdir -p "$W" "$EV"
OS_ID="${OS_ID:-ubuntu-core}"
SEED="${SEED:-none}"
BOOT_MINUTES="${BOOT_MINUTES:-10}"
BOOTC_VERSION="$(sed -n 's/^  bootc: "\(.*\)"$/\1/p' "${ROOT}/image-versions.yaml")"
UCD_REF=7a1e8b2b41fab1dcb957bf4e670dbae372421aa8

log() { printf '\n==> %s\n' "$*"; }

fetch() {
	mkdir -p "$W/snaps"
	cd "$W/snaps"
	gh release download desktop-26-latest -R canonical/core-base-desktop \
		-p core26-desktop.snap -O core26-desktop.snap --clobber
	if [ "$SEED" != none ]; then
		local specs=(
			canonical/pc-amd64-gadget-desktop:pc-desktop.snap
			canonical/ubuntu-core-desktop-snapd:snapd.snap
			canonical/ubuntu-desktop-session-snap:ubuntu-desktop-session.snap
			canonical/gnome-desktop-runtime:gnome-desktop-runtime.snap
			canonical/pipewire-snap:pipewire.snap
			canonical/accountsservice-snap:accountsservice.snap
			canonical/provd-snap:provd.snap
			canonical/fprintd-snap:fprintd.snap
			canonical/boltd-snap:bolt.snap
			canonical/geoclue-snap:geoclue.snap
			canonical/ubuntu-desktop-a11y:ubuntu-desktop-a11y.snap
			chris-bainbridge/ubuntu-desktop-provision:ubuntu-desktop-init.snap
		)
		local spec
		for spec in "${specs[@]}"; do
			gh release download desktop-26-latest -R "${spec%%:*}" -p "${spec#*:}" -O "${spec#*:}" --clobber
		done
		for f in account-key.assert ubuntu-core-desktop-26-amd64-dangerous.model; do
			gh api "repos/canonical/ubuntu-core-desktop/contents/ci/$f?ref=${UCD_REF}" --jq .content | base64 -d >"$f"
		done
	fi
	# The kernel the model names (pc-kernel 26/stable), from the store.
	local ch
	for ch in 26/stable 26/candidate 26/beta 26/edge; do
		if snap download pc-kernel --channel="$ch" --basename=pc-kernel --target-directory=. ; then
			echo "pc-kernel channel: $ch" | tee -a "$EV/facts.txt"
			break
		fi
	done
	[ -f pc-kernel.snap ]
	ls -la
	for s in *.snap; do
		printf '%s %s\n' "$s" "$(unsquashfs -cat "$s" meta/snap.yaml 2>/dev/null | sed -n 's/^version: //p' | head -1)"
	done | tee -a "$EV/facts.txt"
}

# Classic layout of the snapd snap's binaries and units, as the snapd deb
# installs them. The base carries no snapd of its own.
snapd_overlay() {
	local o="$1" s="$W/snapd-snap" u
	sudo unsquashfs -q -f -d "$s" "$W/snaps/snapd.snap"
	sudo mkdir -p "$o/usr/lib" "$o/usr/bin" "$o/usr/lib/systemd/system" "$o/etc/systemd/system"
	sudo cp -a "$s/usr/lib/snapd" "$o/usr/lib/"
	sudo cp -a "$s/usr/bin/snap" "$o/usr/bin/snap"
	for u in "$s"/lib/systemd/system/snapd.* "$s"/usr/lib/systemd/system/snapd.*; do
		[ -f "$u" ] || continue
		sudo cp -a "$u" "$o/usr/lib/systemd/system/"
		local want
		for want in $(sed -n 's/^WantedBy=//p' "$u"); do
			sudo mkdir -p "$o/etc/systemd/system/${want}.wants"
			sudo ln -sf "/usr/lib/systemd/system/$(basename "$u")" "$o/etc/systemd/system/${want}.wants/$(basename "$u")"
		done
	done
	for d in usr/share/dbus-1 usr/share/polkit-1 usr/lib/environment.d usr/lib/systemd/user usr/lib/systemd/system-generators usr/share/applications; do
		[ -d "$s/$d" ] && { sudo mkdir -p "$o/$d"; sudo cp -a "$s/$d/." "$o/$d/"; }
	done
	ls -la "$o/usr/lib/systemd/system" | tee -a "$EV/facts.txt"
	find "$o/etc/systemd/system" | tee -a "$EV/facts.txt"
}

seed_overlay() {
	local o="$W/seed"
	sudo rm -rf "$o"
	mkdir -p "$o"
	[ "$SEED" != none ] || return 0
	snapd_overlay "$o"
	local snaps=(--snap "$W/snaps/snapd.snap")
	local s
	for s in core26-desktop ubuntu-desktop-session gnome-desktop-runtime pipewire accountsservice provd fprintd bolt geoclue ubuntu-desktop-a11y ubuntu-desktop-init; do
		snaps+=(--snap "$W/snaps/$s.snap")
	done
	case "$SEED" in
	classic)
		snap known --remote model series=16 brand-id=generic model=generic-classic >"$W/generic-classic.model"
		sudo snap prepare-image --classic --arch amd64 "${snaps[@]}" "$W/generic-classic.model" "$W/seedroot" 2>&1 | tee "$EV/prepare-image.log"
		sudo mkdir -p "$o/var/lib/snapd"
		sudo cp -a "$W/seedroot/var/lib/snapd/seed" "$o/var/lib/snapd/"
		;;
	core)
		# The upstream dangerous model, as build.sh seeds it: UC20+ layout.
		snaps+=(--snap "$W/snaps/pc-desktop.snap" --snap "$W/snaps/pc-kernel.snap")
		sudo snap prepare-image --arch amd64 "${snaps[@]}" \
			"$W/snaps/ubuntu-core-desktop-26-amd64-dangerous.model" "$W/seedroot" 2>&1 | tee "$EV/prepare-image.log"
		sudo find "$W/seedroot" -maxdepth 3 | tee -a "$EV/prepare-image.log"
		sudo mkdir -p "$o/var/lib/snapd/seed"
		sudo cp -a "$W/seedroot/system-seed/." "$o/var/lib/snapd/seed/"
		sudo mkdir -p "$o/var/lib/snapd/seed/assertions"
		sudo cp "$W/snaps/account-key.assert" "$o/var/lib/snapd/seed/assertions/" || true
		;;
	*)
		echo "SEED must be none, classic or core" >&2
		exit 1
		;;
	esac
	sudo find "$o/var/lib/snapd/seed" -maxdepth 3 | tee -a "$EV/facts.txt"
	sudo cat "$o"/var/lib/snapd/seed/seed.yaml 2>/dev/null | tee -a "$EV/facts.txt" || true
}

build() {
	log "unpack the core26-desktop base"
	sudo rm -rf "$W/rootfs" "$W/kernel"
	sudo unsquashfs -q -d "$W/rootfs" "$W/snaps/core26-desktop.snap"
	sudo du -sh "$W/rootfs" | tee -a "$EV/facts.txt"
	sudo cat "$W/rootfs/usr/lib/os-release" | tee -a "$EV/facts.txt"
	sudo ls -la "$W/rootfs" | tee -a "$EV/facts.txt"
	sudo tar -C "$W/rootfs" --numeric-owner --xattrs -cf - . | sudo podman import - localhost/ucd-core26-base:spike
	sudo rm -rf "$W/rootfs"

	log "unpack the kernel snap"
	sudo unsquashfs -q -d "$W/kernel" "$W/snaps/pc-kernel.snap"
	sudo ls -la "$W/kernel" | tee -a "$EV/facts.txt"

	log "seed overlay (SEED=$SEED)"
	seed_overlay

	log "podman build (OS_ID=$OS_ID, bootc $BOOTC_VERSION)"
	local hash
	hash="$(openssl passwd -6 gate)"
	cd "$ROOT"
	sudo podman build --target tools -t localhost/ucd-tools:spike \
		--build-arg BOOTC_VERSION="$BOOTC_VERSION" \
		--build-context kernel="$W/kernel" --build-context seed="$W/seed" \
		-f experiments/ucd-bootc/Containerfile . 2>&1 | tee "$EV/build-tools.log"
	sudo podman build --target ucd -t localhost/ucd-bootc:spike \
		--build-arg BOOTC_VERSION="$BOOTC_VERSION" \
		--build-arg OS_ID="$OS_ID" --build-arg GATE_PASSWORD_HASH="$hash" \
		--build-context kernel="$W/kernel" --build-context seed="$W/seed" \
		-f experiments/ucd-bootc/Containerfile . 2>&1 | tee "$EV/build-ucd.log"
	sudo rm -rf "$W/kernel"
	sudo podman images | tee -a "$EV/facts.txt"

	log "bootc container lint"
	sudo podman run --rm localhost/ucd-bootc:spike bootc container lint 2>&1 | tee "$EV/lint.log" ||
		echo "::warning::bootc container lint reported findings (see lint.log)"
}

install() {
	log "bootc install to-disk --composefs-backend (from the tools image, --source-imgref)"
	rm -f "$W/disk.raw"
	truncate -s 30G "$W/disk.raw"
	sudo podman run --rm --privileged --pid=host --security-opt label=disable \
		-v /dev:/dev -v /var/lib/containers:/var/lib/containers -v /var/tmp:/var/tmp \
		-v "$W:/data" -e RUST_LOG=info \
		localhost/ucd-tools:spike \
		bootc install to-disk \
		--source-imgref containers-storage:localhost/ucd-bootc:spike \
		--target-imgref localhost/ucd-bootc:spike \
		--composefs-backend --filesystem ext4 --bootloader systemd --generic-image \
		--karg console=tty0 --karg console=ttyS0,115200 \
		--via-loopback /data/disk.raw 2>&1 | tee "$EV/install.log"
	sudo sfdisk -l "$W/disk.raw" | tee -a "$EV/install.log"
	# ESP listing for the record.
	local loop
	loop="$(sudo losetup --find --show --partscan "$W/disk.raw")"
	sudo mkdir -p /mnt/esp
	local p
	for p in "${loop}p1" "${loop}p2"; do
		if sudo mount -o ro "$p" /mnt/esp 2>/dev/null; then
			sudo find /mnt/esp -maxdepth 4 | head -40 | tee -a "$EV/install.log"
			sudo sh -c 'cat /mnt/esp/loader/entries/*.conf' 2>/dev/null | tee -a "$EV/install.log" || true
			sudo umount /mnt/esp
		fi
	done
	sudo losetup -d "$loop"
}

shot() {
	python3 - "$W/qmp.sock" "$EV/$1.png" <<'PY' || echo "::warning::screendump $1 failed"
import json, socket, sys
path, out = sys.argv[1:3]
s = socket.socket(socket.AF_UNIX); s.settimeout(30); s.connect(path)
f = s.makefile("rw"); json.loads(f.readline())
def cmd(name, **args):
    f.write(json.dumps({"execute": name, "arguments": args}) + "\n"); f.flush()
    while True:
        r = json.loads(f.readline())
        if "return" in r or "error" in r:
            return r
cmd("qmp_capabilities")
r = cmd("screendump", filename=out, format="png")
sys.exit(0 if "return" in r else str(r))
PY
}

boot() {
	log "boot under QEMU+OVMF for up to ${BOOT_MINUTES} min"
	local accel=(-accel tcg -cpu max)
	[ -w /dev/kvm ] && accel=(-enable-kvm -cpu host)
	cp /usr/share/OVMF/OVMF_VARS_4M.fd "$W/vars.fd" 2>/dev/null || cp /usr/share/ovmf/OVMF.fd "$W/vars.fd"
	local fw=(-bios /usr/share/ovmf/OVMF.fd)
	if [ -f /usr/share/OVMF/OVMF_CODE_4M.fd ]; then
		fw=(-drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd
			-drive "if=pflash,format=raw,file=$W/vars.fd")
	fi
	rm -f "$W/qmp.sock" "$EV/serial.log"
	qemu-system-x86_64 "${accel[@]}" -m 6144 -smp 4 -machine q35 "${fw[@]}" \
		-drive "file=$W/disk.raw,if=virtio,format=raw,cache=unsafe" \
		-device virtio-vga -display none \
		-qmp "unix:$W/qmp.sock,server=on,wait=off" \
		-netdev user,id=net0 -device virtio-net-pci,netdev=net0 \
		-serial "file:$EV/serial.log" &
	local qemu=$! i want=3
	trap 'kill '"$qemu"' 2>/dev/null || true' EXIT
	for i in $(seq 1 $((BOOT_MINUTES * 2))); do
		sleep 30
		kill -0 "$qemu" 2>/dev/null || { echo "qemu exited"; break; }
		[ $((i % 2)) -eq 0 ] && shot "t$(printf '%02d' $((i / 2)))min"
		if grep -q "UCD-SPIKE-REPORT-END $want" "$EV/serial.log" 2>/dev/null; then
			echo "report $want written"
			break
		fi
		if grep -q -E 'Kernel panic|You are in emergency mode|Entering emergency mode' "$EV/serial.log" 2>/dev/null; then
			echo "emergency/panic seen"
			sleep 20
			shot emergency
			break
		fi
	done
	shot final
	kill "$qemu" 2>/dev/null || true
	wait "$qemu" 2>/dev/null || true
	trap - EXIT
	log "serial: boot milestones"
	grep -a -E 'Linux version|composefs|bootc|initramfs-setup|Reached target|Failed|emergency|apparmor=|snapd|gdm|UCD-SPIKE' "$EV/serial.log" | head -150 || true
	log "serial: last report"
	awk '/UCD-SPIKE-REPORT-BEGIN/{buf=""} {buf=buf $0 "\n"} /UCD-SPIKE-REPORT-END/{last=buf} END{printf "%s", last}' "$EV/serial.log" | tee "$EV/last-report.txt"
}

"$@"
