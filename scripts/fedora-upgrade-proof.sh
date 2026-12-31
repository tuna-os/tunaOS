#!/usr/bin/env bash
# Install the published image to a disk, switch the running system to a new
# image from a local registry, reboot, check it, roll back and check again.
#
# Usage: fedora-upgrade-proof.sh <installed-image> <new-local-image> <old-release> <new-release>
# Needs passwordless sudo, KVM, QEMU, OVMF and docker (for the registry).
set -euo pipefail

old_image="${1:?installed image}"
new_image="${2:?new local image}"
old_release="${3:?old Fedora release}"
new_release="${4:?new Fedora release}"
evidence="${PWD}/upgrade-evidence"
mkdir -p "${evidence}" "${HOME}/.ssh"
[[ -f "${HOME}/.ssh/id_ed25519" ]] || ssh-keygen -q -t ed25519 -N '' -f "${HOME}/.ssh/id_ed25519"

docker run -d --name upgrade-registry -p 5000:5000 registry:2 >/dev/null
sudo podman push --tls-verify=false "${new_image}" docker://localhost:5000/bonito:new

# build-qcow2.sh puts ~/.ssh/id_*.pub in root's authorized_keys.
bash scripts/build-qcow2.sh "${old_image}"
disks=(./*.qcow2)
disk="${disks[0]}"
cp /usr/share/OVMF/OVMF_VARS_4M.fd "${evidence}/vars.fd"

# The published images ship sshd off (tunaOS#6031). This SMBIOS credential
# starts it without a change to the disk.
sshd_dropin="$(printf '[Unit]\nWants=sshd.service\n' | base64 -w0)"
qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -smp 4 -m 6144 \
	-drive "if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd" \
	-drive "if=pflash,format=raw,file=${evidence}/vars.fd" \
	-drive "if=virtio,format=qcow2,file=${disk}" \
	-netdev user,id=net0,hostfwd=tcp:127.0.0.1:2222-:22 -device virtio-net-pci,netdev=net0 \
	-device virtio-vga -display none -serial "file:${evidence}/serial.log" \
	-smbios "type=11,value=io.systemd.credential.binary:systemd.unit-dropin.multi-user.target=${sshd_dropin}" \
	-daemonize -pidfile "${evidence}/qemu.pid"
trap 'kill "$(cat "${evidence}/qemu.pid")" 2>/dev/null || true' EXIT

guest() {
	ssh -i "${HOME}/.ssh/id_ed25519" -p 2222 -o StrictHostKeyChecking=no \
		-o UserKnownHostsFile=/dev/null -o ConnectTimeout=5 -o LogLevel=ERROR root@127.0.0.1 "$@"
}

wait_for_guest() {
	local previous="$1" boot
	for _ in $(seq 1 180); do
		boot="$(guest cat /proc/sys/kernel/random/boot_id 2>/dev/null || true)"
		[[ -n "${boot}" && "${boot}" != "${previous}" ]] && return 0
		sleep 5
	done
	echo "ERROR: the guest did not come back; see serial.log" >&2
	return 1
}

reboot_guest() {
	local previous
	previous="$(guest cat /proc/sys/kernel/random/boot_id)"
	guest systemctl reboot || true
	wait_for_guest "${previous}"
}

check_boot() {
	local stage="$1" release="$2"
	echo "== ${stage}"
	guest systemctl is-system-running --wait >"${evidence}/${stage}-state.txt" || true
	guest 'systemctl --failed --no-legend --plain | cut -d" " -f1 | sort' >"${evidence}/${stage}-failed.txt"
	guest journalctl -b --no-pager >"${evidence}/${stage}-journal.log"
	guest bootc status >"${evidence}/${stage}-bootc-status.txt"
	cat "${evidence}/${stage}-state.txt" "${evidence}/${stage}-failed.txt"
	[[ "$(guest rpm -E %fedora)" == "${release}" ]]
	guest systemctl is-active graphical.target gdm.service NetworkManager.service
}

wait_for_guest ""
check_boot before "${old_release}"
# State that an upgrade must keep.
guest 'useradd -m proofuser && echo kept > /home/proofuser/marker && echo kept > /etc/upgrade-proof'
guest 'mkdir -p /etc/containers/registries.conf.d && printf "[[registry]]\nlocation = \"10.0.2.2:5000\"\ninsecure = true\n" > /etc/containers/registries.conf.d/99-upgrade-proof.conf'

guest bootc switch 10.0.2.2:5000/bonito:new
reboot_guest
check_boot after "${new_release}"
guest 'id proofuser && grep -x kept /etc/upgrade-proof /home/proofuser/marker'
new_failures="$(comm -13 "${evidence}/before-failed.txt" "${evidence}/after-failed.txt")"
if [[ -n "${new_failures}" ]]; then
	echo "ERROR: units that fail only after the upgrade: ${new_failures}" >&2
	exit 1
fi

guest bootc rollback
reboot_guest
check_boot rollback "${old_release}"
echo "Upgrade ${old_release} -> ${new_release} and rollback passed."
