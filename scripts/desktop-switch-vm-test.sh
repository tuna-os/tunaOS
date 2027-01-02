#!/usr/bin/env bash
# Switch a real installed system from another desktop to a TunaOS or Ohio image
# and check that it reaches a login screen.
#
# It installs the source image to a disk, boots it in QEMU, makes a person's
# settings there (a user, a file in /etc, and a login-screen link that is a
# local change), then runs `bootc switch` to the target from a registry on this
# host and reboots.
#
# With --control it first does the same switch to the target without the
# login-screen repair, and fails unless that one ends with no greeter at all.
# That keeps the test able to catch the fault it is for. With --report-control
# it does that switch too, and only records whether a greeter appeared: an image
# that also enables its login screen directly in /etc may start one anyway.
#
# Needs root through sudo, podman, qemu, OVMF and /dev/kvm.
# desktop-switch-vm.yml runs it.
#
# The single quotes around guest commands are on purpose: they expand there.
# shellcheck disable=SC2016
#
# Usage: desktop-switch-vm-test.sh --source REF --target REF
#        --containerfile FILE [--context DIR] [--out DIR]
#        [--control | --report-control]
set -euo pipefail

source_ref="" target_ref="" containerfile="" context="." out="switch-evidence" control=0 strict_control=0
while (($#)); do
	case $1 in
	--source) source_ref=$2 && shift ;;
	--target) target_ref=$2 && shift ;;
	--containerfile) containerfile=$2 && shift ;;
	--context) context=$2 && shift ;;
	--out) out=$2 && shift ;;
	--control) control=1 strict_control=1 ;;
	--report-control) control=1 ;;
	*) echo "unknown argument: $1" >&2 && exit 2 ;;
	esac
	shift
done
[[ -n $source_ref && -n $target_ref && -n $containerfile ]] || {
	echo "--source, --target and --containerfile are required" >&2
	exit 2
}

mkdir -p "$out"
out=$(realpath "$out")
work=$(mktemp -d "${SWITCH_WORKDIR:-$PWD}/switch.XXXXXX")
registry=10.0.2.2:5000
ssh_port=2222
qemu_pid=""
loop=""
summary() { echo "$*" | tee -a "$out/summary.txt"; }

cleanup() {
	[[ -n $qemu_pid ]] && sudo kill "$qemu_pid" 2>/dev/null || true
	# qemu ran as root; the artifact upload must be able to read its logs.
	sudo chmod -R a+rX "$out" 2>/dev/null || true
	sudo podman rm -f switch-registry >/dev/null 2>&1 || true
	sudo umount -R "$work/target" 2>/dev/null || true
	[[ -n $loop ]] && sudo losetup -d "$loop" 2>/dev/null || true
	sudo rm -rf "$work"
}
trap cleanup EXIT

ssh-keygen -q -t ed25519 -N '' -f "$work/key"

echo "::group::Install $source_ref"
sudo podman pull -q "$source_ref"
# A BIOS boot partition (GRUB needs one on GPT), an ESP, a /boot of its own and
# a btrfs root, as the desktop installers lay a disk out. On a /boot inside the
# root, ostree could not finish the switch from Bluefin ("Remounting /boot
# read-write: Invalid argument").
truncate -s 64G "$work/source.raw"
printf '%s\n' 'label: gpt' 'size=1MiB, type=21686148-6449-6E6F-744E-656564454649' \
	'size=1GiB, type=uefi' 'size=2GiB, type=linux' \
	'type=4F68BCE3-E8CD-4DB1-96E7-FBCAF984B709' | sfdisk -q "$work/source.raw"
loop=$(sudo losetup --find --show --partscan "$work/source.raw")
# The partition nodes can appear a moment after losetup returns.
for _ in $(seq 30); do
	[[ -b ${loop}p4 ]] && break
	sudo partx -u "$loop" >/dev/null 2>&1 || true
	sudo udevadm settle || true
	sleep 1
done
if [[ ! -b ${loop}p4 ]]; then
	sfdisk -d "$work/source.raw"
	lsblk
	exit 1
fi
sudo mkfs.vfat -F 32 -n EFI "${loop}p2" >/dev/null
sudo mkfs.ext4 -q -L boot "${loop}p3"
sudo mkfs.btrfs -q -L root "${loop}p4"
# bootc reads each filesystem's UUID from udev, which may not have seen them yet.
sudo udevadm trigger --settle "${loop}p2" "${loop}p3" "${loop}p4" || sudo udevadm settle
mkdir "$work/target"
sudo mount "${loop}p4" "$work/target"
sudo mkdir "$work/target/boot"
sudo mount "${loop}p3" "$work/target/boot"
sudo mkdir "$work/target/boot/efi"
sudo mount "${loop}p2" "$work/target/boot/efi"
sudo podman run --rm --privileged --pid=host --security-opt label=disable \
	-v /dev:/dev -v /var/lib/containers:/var/lib/containers -v "$work:/work" \
	-v "$work/target:/target" \
	"$source_ref" \
	bootc install to-filesystem --generic-image --skip-fetch-check \
	--root-ssh-authorized-keys /work/key.pub \
	--karg systemd.wants=sshd.service --karg console=tty0 --karg console=ttyS0,115200 \
	/target
sudo umount -R "$work/target"
sudo losetup -d "$loop"
loop=""
sudo podman rmi -f "$source_ref" >/dev/null
echo "::endgroup::"

echo "::group::Build the target and serve it"
sudo podman run -d --name switch-registry -p 127.0.0.1:5000:5000 \
	docker.io/library/registry@sha256:a3d8aaa63ed8681a604f1dea0aa03f100d5895b6a58ace528858a7b332415373
sudo podman pull -q "$target_ref"
sudo podman build -q --build-arg "BASE=$target_ref" -f "$containerfile" -t localhost/switch-target:fixed "$context"
sudo podman push -q --tls-verify=false localhost/switch-target:fixed 127.0.0.1:5000/switch-target:fixed
if ((control)); then
	# The same image with the repair taken out again, so this stays a control
	# after the published image has the repair.
	printf 'FROM localhost/switch-target:fixed\nRUN rm -f %s %s\n' \
		"/usr/lib/systemd/system-generators/tunaos-login-screen /usr/lib/systemd/system-generators/ohio-login-screen" \
		"/usr/lib/systemd/system/graphical.target.wants/tunaos-login-screen.service /usr/lib/systemd/system/graphical.target.wants/ohio-login-screen.service" \
		>"$work/Containerfile.control"
	sudo podman build -q -f "$work/Containerfile.control" -t localhost/switch-target:control "$work"
	sudo podman push -q --tls-verify=false localhost/switch-target:control 127.0.0.1:5000/switch-target:control
fi
sudo podman rmi -f localhost/switch-target:fixed "$target_ref" >/dev/null 2>&1 || true
echo "::endgroup::"

guest() {
	ssh -i "$work/key" -p "$ssh_port" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
		-o LogLevel=ERROR -o ConnectTimeout=5 -o ServerAliveInterval=15 root@127.0.0.1 "$@"
}

boot() { # disk format name
	cp /usr/share/OVMF/OVMF_VARS_4M.fd "$work/$3.vars"
	sudo qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -smp 4 -m 8192 \
		-drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd \
		-drive "if=pflash,format=raw,file=$work/$3.vars" \
		-drive "file=$1,format=$2,if=virtio,cache=unsafe,discard=unmap" \
		-netdev "user,id=n0,hostfwd=tcp:127.0.0.1:$ssh_port-:22" -device virtio-net-pci,netdev=n0 \
		-device virtio-vga -display none -serial "file:$out/$3-serial.log" \
		-monitor "unix:$work/$3.mon,server,nowait" -pidfile "$work/$3.pid" -daemonize
	qemu_pid=$(sudo cat "$work/$3.pid")
}

wait_ssh() { # seconds
	local end=$((SECONDS + $1))
	until guest true 2>/dev/null; do
		((SECONDS < end)) || return 1
		sleep 5
	done
}

screenshot() { # name vmname
	echo "screendump $work/screen.ppm" | sudo socat - "UNIX-CONNECT:$work/$2.mon" >/dev/null || return 0
	sleep 2
	sudo convert "$work/screen.ppm" "$out/$1.png" 2>/dev/null || true
	sudo chmod a+r "$out/$1.png" 2>/dev/null || true
}

poweroff() {
	guest 'systemctl poweroff' 2>/dev/null || true
	local end=$((SECONDS + 120))
	while sudo kill -0 "$qemu_pid" 2>/dev/null; do
		((SECONDS < end)) || {
			sudo kill "$qemu_pid" || true
			break
		}
		sleep 2
	done
	qemu_pid=""
}

echo "::group::Boot $source_ref and set it up as a person's machine"
boot "$work/source.raw" raw source
wait_ssh 600 || {
	summary "FAIL: the source system never answered ssh"
	exit 1
}
guest bash -s <<'GUEST'
set -euo pipefail
useradd -m switcher
hostnamectl hostname switch-test
echo 'a setting the person made' >/etc/tunaos-switch-marker
mkdir -p /etc/containers/registries.conf.d
printf '[[registry]]\nlocation = "10.0.2.2:5000"\ninsecure = true\n' >/etc/containers/registries.conf.d/99-switch-test.conf
rm -f /etc/containers/policy.json
echo '{"default":[{"type":"insecureAcceptAnything"}]}' >/etc/containers/policy.json
# Make the login-screen link a local change, which a switch keeps. A person
# gets one by choosing a login screen, and a move from a package-based system
# always carries one. A relative path means the same unit here.
unit=$(systemctl show -P Id display-manager.service)
ln -sfn "../../../usr/lib/systemd/system/$unit" /etc/systemd/system/display-manager.service
systemctl daemon-reload
[[ $(systemctl show -P Id display-manager.service) == "$unit" ]]
echo "source login screen: $unit"
GUEST
guest 'readlink /etc/systemd/system/display-manager.service; id -u switcher; . /etc/os-release; echo "$PRETTY_NAME"' >"$work/before"
cat "$work/before"
summary "source: $source_ref ($(sed -n 3p "$work/before")), login screen link $(sed -n 1p "$work/before")"
screenshot source source
poweroff
echo "::endgroup::"

switch_to() { # tag
	qemu-img create -q -f qcow2 -b "$work/source.raw" -F raw "$work/$1.qcow2"
	boot "$work/$1.qcow2" qcow2 "$1"
	wait_ssh 600 || {
		summary "FAIL: the source system did not come back before the switch"
		return 1
	}
	guest "bootc switch $registry/switch-target:$1" 2>&1 | tail -20 || {
		summary "FAIL ($1): bootc switch failed"
		return 1
	}
	local boot_id
	boot_id=$(guest 'cat /proc/sys/kernel/random/boot_id')
	guest 'systemctl reboot' 2>/dev/null || true
	# sshd can still answer while the old system shuts down.
	local end=$((SECONDS + 900))
	until [[ $(guest 'cat /proc/sys/kernel/random/boot_id' 2>/dev/null || echo "$boot_id") != "$boot_id" ]]; do
		if ((SECONDS >= end)); then
			screenshot "$1-no-ssh" "$1"
			summary "FAIL ($1): the switched system never answered ssh"
			return 1
		fi
		sleep 5
	done
	local status
	status=$(guest 'bootc status --format=json')
	grep -q "switch-target:$1" <<<"$(jq -c .status.booted <<<"$status")" || {
		guest 'bootc status; journalctl -b -1 --no-pager -u ostree-finalize-staged; journalctl -b --no-pager -p err | tail -60' 2>&1 |
			tee "$out/$1-not-booted.txt"
		summary "FAIL ($1): the machine did not boot the target image"
		return 1
	}
}

# A greeter session, whichever unit started it.
greeter_session() {
	guest 'for s in $(loginctl list-sessions --no-legend | awk "{print \$1}"); do loginctl show-session -P Class "$s"; done | grep -qx greeter' 2>/dev/null
}

any_greeter() {
	local end=$((SECONDS + 240))
	until greeter_session; do
		((SECONDS < end)) || return 1
		sleep 5
	done
}

# The image's own login screen: a greeter, display-manager.service active, and
# still up after a while, not restarting in a loop.
login_screen_up() {
	any_greeter && guest 'systemctl -q is-active display-manager.service' || return 1
	sleep 45
	guest 'systemctl -q is-active display-manager.service && test "$(systemctl show -P NRestarts display-manager.service)" = 0'
}

collect() { # name
	guest 'systemctl status display-manager.service --no-pager; systemctl --failed --no-pager; ls -l /etc/systemd/system/display-manager.service /run/systemd/generator.early/ 2>&1; journalctl -b --no-pager | grep -iE "tunaos-login-screen|ohio-login-screen|gdm|sddm|plasmalogin|greetd|display-manager|sysusers|avc:  denied" | tail -150; bootc status' >"$out/$1-guest.txt" 2>&1 || true
	screenshot "$1" "$1"
}

if ((control)); then
	echo "::group::Control: switch without the repair"
	switch_to control || exit 1
	if any_greeter; then
		collect control
		if ((strict_control)); then
			summary "FAIL: without the repair the switched system still reached a login screen, so this test proves nothing"
			exit 1
		fi
		summary "control: without the repair a login screen still appeared (display-manager.service: $(guest 'systemctl is-active display-manager.service' || true))"
	else
		collect control
		summary "control: without the repair, no login screen after the switch"
	fi
	poweroff
	rm -f "$work/control.qcow2"
	echo "::endgroup::"
fi

echo "::group::Switch with the repair"
switch_to fixed || exit 1
if ! login_screen_up; then
	collect fixed
	sed -n 1,80p "$out/fixed-guest.txt"
	summary "FAIL: no login screen after the switch"
	exit 1
fi
collect fixed
got=$(guest 'systemctl show -P Id display-manager.service')
want=$(guest 'cat /usr/lib/tunaos/display-manager')
[[ $got == "$want" ]] || {
	summary "FAIL: login screen is $got, and the image's own is $want"
	exit 1
}
guest 'readlink /etc/systemd/system/display-manager.service; id -u switcher' >"$work/after"
diff <(head -n2 "$work/before") "$work/after" || {
	summary "FAIL: the switch changed the person's user or their /etc link"
	exit 1
}
[[ $(guest 'cat /etc/tunaos-switch-marker; hostname') == $'a setting the person made\nswitch-test' ]] || {
	summary "FAIL: the person's settings did not survive"
	exit 1
}
summary "PASS: $got shows a login screen after switching from $source_ref to $target_ref; user, hostname and /etc settings kept"
poweroff
echo "::endgroup::"
