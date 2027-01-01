#!/bin/bash
# runner-setup.sh — host tools for snapper/ci.sh on a hosted runner, and
# /dev/kvm for the boot gate when KVM is available (hosted x86_64 runners
# expose it to the kvm group only; hosted arm64 runners lack /dev/kvm).
set -euo pipefail
case "$(uname -m)" in
x86_64) qemu_pkgs=(qemu-system-x86 ovmf) ;;
aarch64) qemu_pkgs=(qemu-system-arm qemu-efi-aarch64) ;;
*)
	echo "runner-setup: unsupported architecture $(uname -m)" >&2
	exit 1
	;;
esac
sudo apt-get update
sudo apt-get install -y squashfs-tools podman "${qemu_pkgs[@]}" openssl \
	dosfstools mtools fakeroot crudini zstd python3-yaml patchelf golang-go git libglib2.0-bin \
	python3-pil librsvg2-bin binutils qemu-system-gui qemu-system-modules-opengl xvfb libegl1 libgl1-mesa-dri
if [ -e /dev/kvm ]; then
	echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' |
		sudo tee /etc/udev/rules.d/99-kvm.rules
	sudo udevadm control --reload-rules
	sudo udevadm trigger --name-match=kvm
	ls -l /dev/kvm
else
	echo "runner-setup: /dev/kvm not present; QEMU will fall back to TCG"
fi
podman --version
df -h /
