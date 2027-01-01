#!/bin/bash
# runner-setup.sh — host tools for snapper/ci.sh on a hosted ubuntu-26.04
# runner, and /dev/kvm for the boot gate (hosted runners expose it to the kvm
# group only).
set -euo pipefail
sudo apt-get update
sudo apt-get install -y squashfs-tools podman qemu-system-x86 ovmf openssl \
	dosfstools mtools fakeroot crudini zstd python3-yaml patchelf golang-go git libglib2.0-bin \
	python3-pil librsvg2-bin binutils qemu-system-gui qemu-system-modules-opengl xvfb libegl1 libgl1-mesa-dri
echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' |
	sudo tee /etc/udev/rules.d/99-kvm.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --name-match=kvm
ls -l /dev/kvm
podman --version
df -h /
