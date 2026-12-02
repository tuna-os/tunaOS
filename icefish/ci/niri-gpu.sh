#!/usr/bin/env bash
# niri on a runner with a render node (tuna-iso-gpu), inside a nixos/nix
# container that has /dev/kvm and /dev/dri/renderD128.
#
# niri refuses software EGL renderers, so on the hosted runners (virtio-gpu,
# no virgl) it runs but draws nothing. Here the VM gets virgl through the
# host's render node, and niri-install-boot-gl asserts niri did not refuse
# the renderer. Only then, on main, is ${IMAGE}:niri pushed.
#
# Env: PUSH=1 to push and sign; IMAGE, REGISTRY_TOKEN, GITHUB_ACTOR, and the
# ACTIONS_ID_TOKEN_REQUEST_* pair for keyless cosign.
set -euo pipefail

mkdir -p /etc/nix
cat >>/etc/nix/nix.conf <<'CONF'
experimental-features = nix-command flakes
system-features = kvm nixos-test big-parallel benchmark
max-jobs = auto
CONF
git config --global --add safe.directory '*'

ls -l /dev/kvm /dev/dri/renderD128

nix build -L .#checks.x86_64-linux.niri-install-boot-gl.driver -o gl-driver

# QEMU's EGL (egl-headless, virgl) needs a Mesa it can find. A NixOS host
# provides /run/opengl-driver; this container does not, so name Mesa's files.
mesa=$(nix build --no-link --print-out-paths .#mesa)
export __EGL_VENDOR_LIBRARY_FILENAMES="$mesa/share/glvnd/egl_vendor.d/50_mesa.json"
export GBM_BACKENDS_PATH="$mesa/lib/gbm"
export LIBGL_DRIVERS_PATH="$mesa/lib/dri"
# The driver adds -nographic when no DISPLAY is set, and -nographic after the
# test's -display egl-headless would drop the GPU display. Nothing connects
# to this DISPLAY; it only keeps the driver from adding the flag.
export DISPLAY=:icefish-headless

# The test driver does not show QEMU's stderr when QEMU exits at start (run
# 46964603346: "Connection reset by peer" on the QMP socket). Start the same
# display and device for 10 s first: exit 124 (killed by timeout) means QEMU
# came up; anything else prints why it did not.
qemu=$(nix build --no-link --print-out-paths --inputs-from . nixpkgs#qemu)
set +e
EGL_LOG_LEVEL=debug MESA_DEBUG=1 timeout 10 "$qemu/bin/qemu-system-x86_64" \
	-nodefaults -machine q35,accel=kvm -m 256 -S -monitor none -serial none \
	-vga none -device virtio-vga-gl \
	-display egl-headless,rendernode=/dev/dri/renderD128
echo "GL QEMU probe exit: $?"
set -e

mkdir -p evidence/gl
set +e
./gl-driver/bin/nixos-test-driver -o evidence/gl 2>&1 | tee evidence/gl/log.txt
rc=${PIPESTATUS[0]}
set -e
[ "$rc" -eq 0 ] || exit "$rc"

if [ "${PUSH:-0}" = 1 ]; then
	nix build -L .#niri-image -o image
	skopeo() { nix run nixpkgs#skopeo -- "$@"; }
	echo "$REGISTRY_TOKEN" | skopeo login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
	skopeo copy --digestfile digest oci:image:latest "docker://${IMAGE}:niri"
	skopeo copy oci:image:latest "docker://${IMAGE}:niri-$(date -u +%Y%m%d)"
	echo "$REGISTRY_TOKEN" | nix run nixpkgs#cosign -- login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
	nix run nixpkgs#cosign -- sign --yes "${IMAGE}@$(cat digest)"
fi
