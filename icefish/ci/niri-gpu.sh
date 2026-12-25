#!/usr/bin/env bash
# niri on a runner with a render node (tuna-iso-gpu), inside a nixos/nix
# container that has /dev/kvm and /dev/dri/renderD128.
#
# niri refuses software EGL renderers, so on the hosted runners (virtio-gpu,
# no virgl) it runs but draws nothing. Here the VM gets virgl through the
# host's render node, and niri-install-boot-gl asserts niri did not refuse
# the renderer. Only then, on main, is ${IMAGE}:niri pushed.
#
# Env: PUSH=1 to push and sign; IMAGE, REGISTRY_TOKEN, GITHUB_ACTOR, the
# ACTIONS_ID_TOKEN_REQUEST_* pair for keyless cosign, and COSIGN_PRIVATE_KEY
# and COSIGN_PASSWORD for the key signature (sign-key.sh).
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
#
# The bare probe comes up, but the test's machine does not (run 47047668853).
# Its start script adds, on top: -cpu max -smp 4, 4 GiB of shared memfd RAM,
# q35 with SMM and secure pflash OVMF. Each stage below adds one of those, so
# the first stage that does not reach exit 124 names the option that kills
# QEMU. Use the test's own QEMU and OVMF, read from its start script.
start=$(grep -rhoE '/nix/store/[^ "]*/bin/run-machine-vm' gl-driver/ \
	$(grep -rhoE '/nix/store/[^ "]*driverConfiguration[^ "]*\.json' gl-driver/ 2>/dev/null | sort -u) \
	2>/dev/null | head -1)
qemu_bin=$(grep -oE '/nix/store/[^ ]*/bin/qemu-system-x86_64' "$start" | head -1)
ovmf_code=$(grep -oE '/nix/store/[^ ]*OVMF_CODE\.fd' "$start" | head -1)
ovmf_vars_src=$(grep -oE '/nix/store/[^ ]*OVMF_VARS\.fd' "$start" | head -1)
echo "probe QEMU: $qemu_bin; OVMF: $ovmf_code"
gl=(-vga none -device virtio-vga-gl -display egl-headless,rendernode=/dev/dri/renderD128)
mem=(-m 4096 -object memory-backend-memfd,id=mem0,size=4096M,share=on -machine memory-backend=mem0)
vars=$(mktemp)
cp "$ovmf_vars_src" "$vars" && chmod 0644 "$vars"
fw=(-machine q35,smm=on -global driver=cfi.pflash01,property=secure,value=on
	-drive "if=pflash,format=raw,unit=0,readonly=on,file=$ovmf_code"
	-drive "if=pflash,format=raw,unit=1,readonly=off,file=$vars")
probe_stage() {
	local name=$1
	shift
	timeout -k 5 10 "$qemu_bin" -nodefaults -machine accel=kvm:tcg -S \
		-monitor none -serial none "$@" >/tmp/probe-stage.log 2>&1
	echo "GL QEMU probe [$name] exit: $? $(grep -v 'terminating on signal' /tmp/probe-stage.log | tail -3 | tr '\n' ' ')"
}
set +e +o pipefail
probe_stage bare -machine q35 -m 256 "${gl[@]}"
probe_stage cpu -machine q35 -m 256 -cpu max -smp 4 "${gl[@]}"
probe_stage memfd -machine q35 "${mem[@]}" "${gl[@]}"
probe_stage firmware -m 256 "${fw[@]}" "${gl[@]}"
probe_stage all -cpu max -smp 4 "${mem[@]}" "${fw[@]}" "${gl[@]}"
probe_stage all-no-gl -cpu max -smp 4 "${mem[@]}" "${fw[@]}" -vga none -device virtio-gpu-pci
set -e -o pipefail

mkdir -p evidence/gl
set +e
./gl-driver/bin/nixos-test-driver -o evidence/gl 2>&1 | tee evidence/gl/log.txt
rc=${PIPESTATUS[0]}
set -e
if [ "$rc" -ne 0 ]; then
	# The driver drops QEMU's stderr when QEMU exits at start (run
	# 46981323234: the bare GL probe above stays up, the test's machine does
	# not). Run the machine's own start script for 10 s to show its command
	# line and error.
	# The start scripts are listed in the driver's wrapper or, in newer
	# drivers, in the driverConfiguration.json it points at.
	refs=$(grep -rhoE '/nix/store/[^ "]*driverConfiguration[^ "]*\.json' gl-driver/ 2>/dev/null | sort -u)
	start=$(grep -rhoE '/nix/store/[^ "]*/bin/run-machine-vm' gl-driver/ $refs 2>/dev/null | head -1)
	echo "driver configuration: ${refs:-none}; start script: ${start:-not found}"
	if [ -n "$start" ]; then
		# Diagnostics only: no errexit or pipefail here (run 47046491392 stopped
		# at `grep | head`, which pipefail reports as a failure).
		set +e +o pipefail
		echo "== $start"
		cat "$start"
		probe=$(mktemp -d)
		# The start script hands these to virtiofsd, which exits if they are missing
		# (run 47021727477: "shared does not exist").
		mkdir -p "$probe/shared" "$probe/xchg"
		# Output goes to a file, not a pipe: the start script's virtiofsd
		# outlives the timeout and would hold a pipe open (run 47021727477 hung
		# 3 h on `| tail`). Kill what it left behind afterwards.
		(cd "$probe" && TMPDIR="$probe" USE_TMPDIR=1 SHARED_DIR="$probe/shared" \
			timeout -k 5 10 "$start" >"$probe/start.log" 2>&1)
		echo "machine start script exit: $?"
		pkill -f "$probe" || true
		tail -40 "$probe/start.log"
	fi
	exit "$rc"
fi

if [ "${PUSH:-0}" = 1 ]; then
	nix build -L .#niri-image -o image
	# The nixos/nix container has no /etc/containers/policy.json, and skopeo
	# refuses to copy without one (run 47248960879). The image is built here
	# and signed with cosign below, so accept it as the hosted jobs' runners do.
	mkdir -p /etc/containers
	[ -e /etc/containers/policy.json ] ||
		echo '{"default":[{"type":"insecureAcceptAnything"}]}' >/etc/containers/policy.json
	# Run skopeo and cosign from this flake's locked nixpkgs rather than the
	# live nixpkgs# registry channel (tunaOS#5489).
	skopeo() { nix run .#skopeo -- "$@"; }
	cosign() { nix run .#cosign -- "$@"; }
	echo "$REGISTRY_TOKEN" | skopeo login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
	skopeo copy --digestfile digest oci:image:latest "docker://${IMAGE}:niri"
	skopeo copy oci:image:latest "docker://${IMAGE}:niri-$(date -u +%Y%m%d)"
	echo "$REGISTRY_TOKEN" | cosign login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
	cosign sign --yes "${IMAGE}@$(cat digest)"
	# sign-key.sh runs in its own bash and needs the locked cosign above.
	export -f cosign
	bash icefish/ci/sign-key.sh "${IMAGE}@$(cat digest)"
fi
