#!/usr/bin/env bash
# Disable/refuse tracing BEFORE first credential expansion, protecting configured
# BASH_XTRACEFD and covering the entire lifecycle.
if [[ $- == *x* ]]; then
	set +x 2>/dev/null || exit 1
	if [[ (-n "${TUNAOS_E2E_INSTALL_PASSWORD:-}" && "${TUNAOS_E2E_INSTALL_PASSWORD}" != "tunaose2e") ||
		(-n "${E2E_INSTALL_PASSWORD:-}" && "${E2E_INSTALL_PASSWORD}" != "tunaose2e") ||
		(-n "${TUNAOS_E2E_LUKS_PASS:-}" && "${TUNAOS_E2E_LUKS_PASS}" != "tunaos-e2e-luks") ]]; then
		echo "ERROR: bash tracing (-x) is forbidden when a caller password override is configured" >&2
		exit 1
	fi
fi
# Unsetting BASH_XTRACEFD closes that descriptor. Preserve stdin/stdout/stderr;
# tracing is already disabled, so retaining a standard descriptor is safe.
if [[ "${BASH_XTRACEFD:-}" =~ ^[0-9]+$ ]] && ((BASH_XTRACEFD > 2)); then
	unset BASH_XTRACEFD
fi
# scripts/iso-e2e.sh — TunaOS live-ISO end-to-end smoke test.
#
# Boots a pre-built ISO in QEMU under OVMF/AAVMF (UEFI), waits for the TunaOS live
# readiness marker on the serial console, optionally runs an Anaconda
# kickstart install + reboots into the installed disk, and captures
# screenshots + serial logs for CI artifact upload.
#
# Modelled on projectbluefin/dakota-iso's luks-*-qemu recipes (see
# docs/IMPROVEMENT_PLAN.md §2 for design notes).
#
# Usage:
#   scripts/iso-e2e.sh <iso_path>
#       Boot-and-ready smoke only. Exits 0 if the live env reaches the
#       readiness marker within --timeout seconds.
#
#   scripts/iso-e2e.sh <iso_path> --kickstart <ks.cfg>
#       Boot, run an unattended Anaconda kickstart install onto a fresh
#       disk image, then boot the installed disk and confirm it reaches
#       multi-user.target.
#
#   scripts/iso-e2e.sh <iso_path> --ssh-only
#       Boot, then verify SSH connectivity to the live env. ISO must have
#       been built with ENABLE_SSHD=1 (e.g. `just iso dev=1`).
#
#   scripts/iso-e2e.sh <iso_path> --app-launch <app|list|auto>
#       Boot the live env, then launch and screenshot apps: a single
#       desktop id, a comma-separated list, or "auto" for the DE's default
#       matrix (derived from FLAVOR; openQA apps_startstop clone, verified
#       via VLM screenshots instead of needles). Exit = VLM failure count.
#
#   scripts/iso-e2e.sh <disk.qcow2> --disk
#       Boot a disk image (qcow2/raw) instead of an ISO and verify it
#       reaches a graphical session (serial marker or screenshot sanity).
#       Used to gate GHCR tag promotion on images actually booting.
#
#   scripts/iso-e2e.sh <iso_path> --luks
#   scripts/iso-e2e.sh <iso_path> --plain
#   scripts/iso-e2e.sh <iso_path> --published
#
# --plain is the unencrypted counterpart of --luks: install with
# encryption.type=none, then boot the installed disk (ISO detached).
#
# --published is the one mode that works on media a USER can download.
# Production ISOs ship sshd disabled, so every other mode here is
# dev-ISO-only; this one drives the GUI through the QEMU monitor.
#       Full LUKS e2e: boot the live ISO (needs ENABLE_SSHD=1), install via
#       fisherman (the same backend every TunaOS installer frontend uses)
#       with encryption.type=tpm2-luks-passphrase against an emulated TPM
#       2.0 (swtpm), then reboot the installed disk and confirm the
#       passphrase unlocks it and login is reached. Requires the swtpm
#       package.
#
#       TPM2 auto-unlock is enrolled by a fisherman#48 first-boot oneshot
#       against the INSTALLED system's own PCR 7 (not at install time — an
#       install-time seal measures the live ISO's boot chain instead, and
#       never unseals afterward; tunaOS#679/#680), so it is not proven by
#       the passphrase gate above. Set TUNAOS_E2E_VERIFY_TPM_AUTOUNLOCK=1
#       to additionally reboot a third time with no passphrase and confirm
#       the TPM unlocks it unattended — see Environment below.
#
# Options:
#   --timeout SEC         Per-phase timeout (default: 300)
#   --live-marker RE      Readiness regex for the serial log (env: LIVE_MARKER).
#                         Default TUNAOS_LIVE_READY|TBOX_LIVE_READY — ours and
#                         tacklebox's generic marker for non-tunaOS images.
#   --output DIR          Where serial logs / screenshots are written
#                         (default: ./iso-e2e-out)
#   --memory MIB          QEMU guest RAM (default: 4096)
#   --cpus N              QEMU guest vCPUs (default: 4)
#   --no-kvm              Force TCG even if /dev/kvm is available
#                         (CI on free runners: KVM works; nested VMs: no)
#   --keep-vm             Leave the QEMU instance running after exit (for
#                         debugging — use `socat - UNIX-CONNECT:<output>/monitor.sock`
#                         to drive it)
#
# Environment:
#   E2E_SMOKE_STRICT=1    Treat failures from the live-image smoke checks
#                         (scripts/e2e-smoke-checks.sh, TAP assertions adapted
#                         from frostyard/snosi) as fatal. Default: warn only.
#   TBOX_E2E_SSH_PORT     Host TCP port forwarded to the guest's sshd
#                         (default 2222; see SSH_PORT below).
#   TBOX_E2E_VSOCK_CID    AF_VSOCK guest CID for the SSH fallback (default
#                         SSH_PORT+1000). The harness reaches the guest over
#                         TCP as liveuser first; when nothing listens on guest
#                         TCP 22 (stock Fedora ships sshd.service disabled, so
#                         live media only has systemd-ssh-generator's AF_UNIX
#                         and AF_VSOCK listeners) it falls back to root over
#                         vsock, authenticated by a per-run keypair injected
#                         through the SMBIOS credential ssh.authorized_keys.root
#                         (tacklebox#178). See the Guest SSH transport section.
#   TBOX_E2E_IMAGE        Image ref for the generic (no-fisherman) install
#                         path, e.g. "ublue-os/aurora:stable" (bare org/name
#                         gets a ghcr.io/ prefix) or a fully qualified ref.
#                         When the live image ships no fisherman and this is
#                         set, run_install pulls it in the guest and installs
#                         with `bootc install to-disk` (tpm2-luks under
#                         --luks; the reboot gate then proves TPM auto-unlock
#                         instead of passphrase injection).
#   TUNAOS_E2E_VERIFY_TPM_AUTOUNLOCK=1
#                         --luks only. After the passphrase gate passes,
#                         reboot the fisherman-installed disk a third time
#                         with the same swtpm and NO passphrase injected,
#                         and require it to reach login unattended (proving
#                         the fisherman#48 first-boot enrollment oneshot
#                         actually sealed a working key against the
#                         installed system's real PCR 7). Default: 0 (off) —
#                         this is real added runtime + a new failure mode,
#                         so it is opt-in rather than folded into every
#                         --luks cell; docs/LUKS-TPM.md calls this "the
#                         per-variant TPM-enrollment test".
#   TUNAOS_E2E_SESSION_LOGIN=1
#                         --luks only. After the passphrase gate passes, log
#                         in at the INSTALLED system's greeter and require
#                         this flavor's compositor to be running as the
#                         account the recipe created — the check that
#                         separates a greeter that merely drew from a session
#                         that started. Turning it on also adds a `user` block
#                         to the fisherman recipe and a port forward to the
#                         installed boot, both of which exist only for this
#                         phase. Default 0: it changes the install shape, and
#                         user creation on a sealed/composefs image is its own
#                         question (fisherman internal/post/user.go).
#   TUNAOS_E2E_QUALIFY_ENCRYPTED=1
#                         --luks only. Independent encrypted acceptance:
#                         leave the installed BLS kargs untouched (Plymouth
#                         stays on), observe the real graphical passphrase
#                         prompt with screendump/VNC + OCR, type it with HMP
#                         sendkey, and prove GUI login on an ISO-detached cold
#                         boot and a distinct warm boot with guest egress
#                         disabled. Emits TUNAOS_LUKS_QUALIFY stage lines.
#                         Default 0 (off).
#   TUNAOS_E2E_QUALIFY_PLAIN=1
#                         --plain only. The unencrypted leg of the same
#                         acceptance: install with encryption.type=none, then
#                         require the installed disk to boot cold and warm
#                         with no passphrase prompt, the same source identity,
#                         distinct boot IDs, and GUI login. Emits
#                         TUNAOS_PLAIN_QUALIFY stage lines.
#                         Default 0 (off).
#   TUNAOS_E2E_REQUIRE_SESSION=1
#                         Make that phase fatal (exit 10) instead of advisory.
#   E2E_CHECKPOINT_STRICT=1
#                         Make the screen-checkpoint assertions
#                         (scripts/install-checkpoints.py against
#                         tests/install-pipeline-screens.yaml) fatal (exit 9)
#                         instead of a warning. See
#                         docs/INSTALL-PIPELINE-CHECKPOINTS.md.
#   TUNAOS_E2E_VISUAL_JOURNEY=1
#                         Opt-in one-image GNOME identity journey. Requires
#                         --luks, exact index/platform digests in
#                         TUNAOS_VISUAL_{INDEX,PLATFORM}_DIGEST, and a fresh
#                         output directory. Required missing evidence fails.
#   E2E_WALL_CLOCK_LIMIT  Seconds before the whole harness gives up and
#                         terminates itself with a diagnosis (default 10800,
#                         0 to disable). Relative to when this script starts.
#   E2E_WALL_CLOCK_DEADLINE
#                         Absolute epoch-seconds by which the harness must
#                         have given up, clamping E2E_WALL_CLOCK_LIMIT down
#                         when less time than that remains. Set this from a
#                         CI job's own timeout so the harness fails with
#                         evidence instead of being cancelled without it —
#                         a relative limit cannot do that, because it does
#                         not know how much of the job budget was already
#                         spent before it was called (#1100).
#
# Exit codes:
#   0  success
#   1  generic failure (see serial log)
#   2  readiness marker not seen within --timeout
#   3  kickstart install failed
#   4  installed system did not boot
#   5  SSH check failed
#   6  pixel gate failed — the installed system reached login but nothing
#      provably rendered (blank/absent capture, or zero timelapse frames on
#      a host where capture works). TUNAOS_PIXEL_GATE=0 downgrades to
#      advisory. See scripts/lib/pixel-gate.sh for the decision table.
#   7  desktop contract failed on the installed system — the DM/session
#      assertions run INSIDE the guest did not pass. Distinct from 6 on
#      purpose: 6 says nothing drew, 7 says the guest itself reports no
#      working desktop, and the two catch different holes (a greeter that
#      draws satisfies 6 and still fails 7). TUNAOS_DESKTOP_CONTRACT=0
#      downgrades to advisory.
#   8  TPM auto-unlock verification failed (only reachable with
#      TUNAOS_E2E_VERIFY_TPM_AUTOUNLOCK=1) — the third, no-passphrase boot
#      either still showed the cryptsetup passphrase prompt (the first-boot
#      enrollment oneshot did not seal a working key) or never reached
#      login within --timeout. See installed-tpm-autounlock-serial.log.
#   9  screen-checkpoint assertions failed — the frames this run captured do
#      not show the pipeline the checkpoint contract
#      (tests/install-pipeline-screens.yaml) requires: a stage went
#      unphotographed, rendered blank, showed the wrong screen, or showed
#      failure text (a panic, an emergency shell, a LUKS prompt still waiting
#      after the passphrase was accepted). Only reachable with
#      E2E_CHECKPOINT_STRICT=1; advisory otherwise. Distinct from 6 and 7 the
#      same way those are distinct from each other: 6 says nothing drew, 7
#      says the guest reports no working desktop, 9 says the thing that drew
#      is not the screen this stage was supposed to reach.
#   10 the installed system's greeter login could not be proven — only
#      reachable with TUNAOS_E2E_REQUIRE_SESSION=1, and only when the
#      greeter-login phase (TUNAOS_E2E_SESSION_LOGIN=1) is running at all.
#      Either sshd on the installed system never accepted the account the
#      recipe created, or no compositor for this flavor was running as it
#      after the password was typed at the greeter.
#   75 the job budget was already exhausted before the harness started
#      (E2E_WALL_CLOCK_DEADLINE in the past) — nothing was tested, and the
#      fix is upstream of here: whatever ran first is too slow, or the
#      caller's timeout is too small.
#   77 missing dependency (qemu, ovmf, etc.) — distinguishable for CI skip

set -euo pipefail

# ── Root context: never touch the invoking user's podman ────────────────────
# This script is run under `sudo -E` (the Justfile and CI both do it), which
# preserves HOME and XDG_RUNTIME_DIR. It makes exactly one host-side podman
# call -- the `podman image exists` probe in the installed-image path -- and
# with those variables preserved, root's podman writes into the INVOKING
# USER's stores instead of its own.
#
# MEASURED three times in one session: root-owned
# /run/user/1000/containers/overlay-layers/mountpoints.json, after which the
# user's rootless podman cannot start at all --
#   Error: loading primary layer store data: ... permission denied
# -- and the next `just build` dies with "unable to copy from source ...
# trying to reuse blob". Nothing in the harness reports it, because the
# harness itself runs fine; the damage only shows up the next time the user
# builds something.
#
# scripts/build-iso-tacklebox.sh pins the same variables for the same reason;
# this script needed its own copy, exactly like live-overlay.yml did.
if [[ $EUID -eq 0 ]]; then
	export HOME="${TUNAOS_ROOT_HOME:-/root}"
	unset XDG_RUNTIME_DIR XDG_DATA_HOME XDG_CONFIG_HOME
fi

# ── Argument parsing ────────────────────────────────────────────────────────

ISO_PATH=""
KICKSTART=""
APP_CMD=""
MODE="ready" # ready | install | kickstart | ssh | app-launch | published
TIMEOUT=300
LIVE_MARKER="${LIVE_MARKER:-TUNAOS_LIVE_READY|TBOX_LIVE_READY}"
OUTPUT_DIR="./iso-e2e-out"
MEMORY=4096
CPUS=4
# Host port forwarded to the guest's sshd. Overridable because the harness
# otherwise cannot coexist with anything else on 2222 — on a shared GPU host
# a rootless container already held it and QEMU died with
# "Could not set up host forwarding rule 'tcp::2222-:22'" — and because two
# runs on one host would collide with each other.
SSH_PORT="${TBOX_E2E_SSH_PORT:-2222}"

# The account fisherman creates on the installed system (see the recipe in
# run_install) and the credentials the greeter-login phase types. Lowercase,
# no separators: it has to be a valid user name on every base in the fleet.
E2E_INSTALL_USER="${TUNAOS_E2E_INSTALL_USER:-tunaose2e}"
E2E_INSTALL_PASSWORD="${TUNAOS_E2E_INSTALL_PASSWORD:-tunaose2e}"
NO_KVM=0
KEEP_VM=0
LUKS=0
PLAIN=0

while [[ $# -gt 0 ]]; do
	case "$1" in
	--kickstart)
		MODE="kickstart"
		KICKSTART="$2"
		shift 2
		;;
	--luks)
		# LUKS e2e: install to disk with tpm2-luks against an emulated TPM
		# (swtpm), then reboot and confirm the root volume auto-unlocks. Reuses
		# the ssh install-to-disk flow (bootc, not anaconda). Reaching the login
		# target on reboot proves the unlock worked — a wrong/absent TPM would
		# hang the boot in the initramfs at the cryptsetup prompt.
		MODE="install"
		LUKS=1
		shift
		;;
	--plain)
		# Unencrypted install (encryption.type=none), the plain counterpart of
		# --luks. Used with --luks by the changed-media qualification run.
		MODE="install"
		PLAIN=1
		shift
		;;
	--app-launch)
		MODE="app-launch"
		APP_CMD="$2"
		shift 2
		;;
	--published)
		# Test an ISO the way a USER gets it. Production media ships sshd
		# disabled on purpose, so every SSH-based mode below is unavailable
		# against the artifacts people actually download -- which means the
		# gate has only ever exercised dev ISOs. This mode drives the GUI
		# through the QEMU monitor instead: no guest agent, no sshd, nothing
		# the image has to opt into.
		MODE="published"
		shift
		;;
	--ssh-only)
		MODE="ssh"
		shift
		;;
	--disk)
		MODE="disk"
		shift
		;;
	--timeout)
		TIMEOUT="$2"
		shift 2
		;;
	--contract)
		# --disk only: which in-image contract marker gates the boot.
		# 'desktop' waits for TUNAOS_DESKTOP_CONTRACT_*, 'base' for
		# TUNAOS_BASE_CONTRACT_*. Validated where disk mode reads it.
		DISK_CONTRACT="$2"
		shift 2
		;;
	--live-marker)
		LIVE_MARKER="$2"
		shift 2
		;;
	--output)
		OUTPUT_DIR="$2"
		shift 2
		;;
	--memory)
		MEMORY="$2"
		shift 2
		;;
	--cpus)
		CPUS="$2"
		shift 2
		;;
	--no-kvm)
		NO_KVM=1
		shift
		;;
	--keep-vm)
		KEEP_VM=1
		shift
		;;
	-h | --help)
		# Print the entire leading comment block instead of a fixed line
		# range, which silently truncated help mid-sentence whenever the
		# docs above grew.
		awk 'NR > 1 { if (!/^#/) exit; print }' "$0"
		exit 0
		;;
	-*)
		echo "Unknown flag: $1" >&2
		exit 1
		;;
	*)
		if [[ -z "$ISO_PATH" ]]; then
			ISO_PATH="$1"
		else
			echo "Unexpected positional arg: $1" >&2
			exit 1
		fi
		shift
		;;
	esac
done

if [[ -z "$ISO_PATH" ]]; then
	echo "Usage: $0 <iso_path> [--kickstart KS | --luks | --plain | --ssh-only | --published] [options]" >&2
	exit 1
fi
if [[ "$LUKS" -eq 1 && "$PLAIN" -eq 1 ]]; then
	echo "ERROR: --luks and --plain are separate install modes; choose one" >&2
	exit 2
fi

if [[ ! -f "$ISO_PATH" ]]; then
	echo "ISO not found: $ISO_PATH" >&2
	exit 1
fi
ISO_PATH="$(realpath "$ISO_PATH")"

if [[ "$MODE" == "kickstart" ]] && [[ ! -f "$KICKSTART" ]]; then
	echo "Kickstart file not found: $KICKSTART" >&2
	exit 1
fi
[[ "$MODE" == "kickstart" ]] && KICKSTART="$(realpath "$KICKSTART")"
if [[ "${TUNAOS_E2E_QUALIFY_ENCRYPTED:-0}" -eq 1 || "${TUNAOS_E2E_QUALIFY_PLAIN:-0}" -eq 1 ]]; then
	# Acceptance is explicit: the installed boots must reach a real GUI
	# session, and an absent session is fatal rather than advisory. The
	# recipe must create the account those logins use. Each leg is its own
	# invocation of the same media so a plain result cannot be mistaken for
	# an encrypted one.
	if [[ "$KEEP_VM" -eq 1 || "${TUNAOS_E2E_VERIFY_TPM_AUTOUNLOCK:-0}" -eq 1 ||
		"${TUNAOS_E2E_VISUAL_JOURNEY:-0}" -eq 1 ]]; then
		echo "qualification requires owned cleanup and no visual journey or TPM auto-unlock boot" >&2
		exit 9
	fi
	if [[ "${TUNAOS_E2E_QUALIFY_ENCRYPTED:-0}" -eq 1 && "$LUKS" -ne 1 ]]; then
		echo "TUNAOS_E2E_QUALIFY_ENCRYPTED requires --luks" >&2
		exit 9
	fi
	if [[ "${TUNAOS_E2E_QUALIFY_PLAIN:-0}" -eq 1 && "$PLAIN" -ne 1 ]]; then
		echo "TUNAOS_E2E_QUALIFY_PLAIN requires --plain" >&2
		exit 9
	fi
	export TUNAOS_E2E_SESSION_LOGIN=1 TUNAOS_E2E_REQUIRE_SESSION=1
	export TUNAOS_E2E_INSTALL_USER="$E2E_INSTALL_USER"
	export TUNAOS_E2E_INSTALL_PASSWORD="$E2E_INSTALL_PASSWORD"
fi
if [[ "${TUNAOS_E2E_VISUAL_JOURNEY:-0}" -eq 1 ]]; then
	if [[ "$LUKS" -ne 1 || "${FLAVOR:-}" != "gnome" || "$KEEP_VM" -eq 1 ||
		"${TUNAOS_E2E_VERIFY_TPM_AUTOUNLOCK:-0}" -eq 1 ]]; then
		echo "visual journey requires --luks, GNOME, owned cleanup, and no extra TPM boot" >&2
		exit 9
	fi
	if [[ -d "$OUTPUT_DIR" && -n "$(find "$OUTPUT_DIR" -mindepth 1 -print -quit)" ]]; then
		echo "visual journey requires a fresh private output directory" >&2
		exit 9
	fi
	export TUNAOS_E2E_SESSION_LOGIN=1 TUNAOS_E2E_REQUIRE_SESSION=1 E2E_CHECKPOINT_STRICT=1
	export TUNAOS_E2E_INSTALL_USER="$E2E_INSTALL_USER"
	export TUNAOS_E2E_INSTALL_PASSWORD="$E2E_INSTALL_PASSWORD"
	export TUNAOS_VISUAL_ISO="$ISO_PATH" SSH_PORT
	umask 077
fi

mkdir -p "$OUTPUT_DIR"
OUTPUT_DIR="$(realpath "$OUTPUT_DIR")"
if [[ "${TUNAOS_E2E_VISUAL_JOURNEY:-0}" -eq 1 ]]; then
	chmod 700 "$OUTPUT_DIR"
	mkdir "${OUTPUT_DIR}/.visual-journey-owned" || exit 9
fi

# ConnectTimeout bounds the handshake; ServerAlive* bounds an already-open
# connection to a guest that stopped answering. Without the latter, ssh/scp
# block on a dead socket forever — three LUKS runs on 07-31 each burned
# 2h14m-2h42m of a runner inside one scp and had to be cancelled by hand
# (#939).
#
# Defined ONCE, at file scope, because the drift is the actual bug: check_ssh()
# carried ConnectTimeout=10 while the two arrays inside run_smoke_checks() and
# run_install() carried neither guard, so the same file behaved both ways
# depending on which path you were on. Two copies that must agree will stop
# agreeing; #940 fixed the values in both places and left the shape that let
# them diverge.
#
# ServerAliveCountMax=8 (~120s to declare a dead peer) rather than 4 (~60s):
# during a multi-GB transfer into a nested QEMU on a shared runner, sshd can
# plausibly go unresponsive for a minute under I/O pressure without being
# dead, and a false positive here kills a *working* run. Against a hang that
# previously ran for two hours, the extra 60s of detection latency costs
# nothing. Matches the value #940 landed.
E2E_SSH_OPTS=(
	-o StrictHostKeyChecking=no
	-o UserKnownHostsFile=/dev/null
	-o ConnectTimeout=10
	-o ServerAliveInterval=15
	-o ServerAliveCountMax=8
)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
. "${SCRIPT_DIR}/lib/common.sh"
# shellcheck source=lib/pixel-gate.sh
. "${SCRIPT_DIR}/lib/pixel-gate.sh"
# Visual capture and paint verification are isolated from VM lifecycle and
# orchestration so they can be tested without booting QEMU.
# shellcheck source=lib/e2e-visual.sh
. "${SCRIPT_DIR}/lib/e2e-visual.sh"

# Wrap screenshot to enforce the secret-entry capture guard: no screenshots while
# credentials or passphrase entry surfaces may be active.
_unprotected_screenshot=$(declare -f screenshot)
eval "_raw_${_unprotected_screenshot}"
screenshot() {
	local label="${1:-screenshot}"
	if [[ -f "${OUTPUT_DIR}/.visual-secret-entry-active" ]]; then
		echo "==> screenshot skipped: secret-entry capture guard is active (${label})" >&2
		return 0
	fi
	_raw_screenshot "$@"
}
# Extract VARIANT and FLAVOR from ISO filename for screenshot comparison and
# for the fisherman recipe's image ref (used only as a fallback — callers
# should set VARIANT/FLAVOR explicitly, e.g. luks-e2e.yml's env: block).
# Two conventions exist: the promotion-flow rename
# "<variant>-<flavor>-<version>-<arch>.iso" and build-iso-tacklebox.sh's raw
# tacklebox output "tunaos-<variant>-<flavor>.iso" — strip a leading
# "tunaos-" project prefix so both parse the same way.
ISO_BASENAME="$(basename "$ISO_PATH" .iso)"
ISO_BASENAME="${ISO_BASENAME#tunaos-}"
ISO_VARIANT="${ISO_BASENAME%%-*}"
ISO_FLAVOR="${ISO_BASENAME#*-}"
ISO_FLAVOR="${ISO_FLAVOR%%-*}"
: "${VARIANT:=${ISO_VARIANT}}"
: "${FLAVOR:=${ISO_FLAVOR}}"

# ── Dependency resolution ───────────────────────────────────────────────────

# Pick the QEMU binary and machine type for the host architecture. Artifact
# jobs run natively, so an aarch64 host must use the ARM system emulator and
# the ARM `virt` machine rather than the x86_64 emulator and `pc` machine.
HOST_ARCH="$(uname -m)"
QEMU="${QEMU:-}"
QEMU_MACHINE=""
case "$HOST_ARCH" in
aarch64 | arm64)
	QEMU_MACHINE="virt"
	QEMU_CANDIDATES=(/usr/bin/qemu-system-aarch64 /usr/local/bin/qemu-system-aarch64)
	;;
x86_64 | amd64)
	QEMU_MACHINE="pc"
	QEMU_CANDIDATES=(/usr/libexec/qemu-kvm /usr/bin/qemu-kvm /usr/bin/qemu-system-x86_64 /home/linuxbrew/.linuxbrew/bin/qemu-system-x86_64)
	;;
*)
	echo "ERROR: unsupported host architecture: $HOST_ARCH" >&2
	exit 77
	;;
esac
if [[ -z "${QEMU:-}" ]]; then
	for candidate in "${QEMU_CANDIDATES[@]}"; do
		if [[ -x "$candidate" ]]; then
			QEMU="$candidate"
			break
		fi
	done
fi
if [[ -z "${QEMU:-}" ]]; then
	echo "ERROR: no QEMU system emulator found for $HOST_ARCH" >&2
	exit 77
fi

# Every guest boot carries the system credential tunaos.e2e. The image runs
# its CI-only units on a boot that has it: tunaos-e2e-runtime-checks.service
# prints the TUNAOS_INSTALL_CHECKS_* block that harvest_install_checks and
# wait_for_ready read. A user's boot has no such credential, so the image
# prints none of it there (tunaOS#5193). Only a hypervisor sets SMBIOS
# credentials.
E2E_CREDENTIAL_ARGS=(-smbios "type=11,value=io.systemd.credential:tunaos.e2e=1")

# GPU/display selection. niri (and the other Smithay compositors — xfwl4,
# cosmic-comp) hard-require EGL_EXT_device_drm, which QEMU's plain virtio-gpu
# does NOT provide (blank screen, niri #322/#2567). If a DRM render node is
# present (an iGPU/dGPU host, e.g. the tailnet laptops) and this QEMU has
# virtio-vga-gl, use virgl + egl-headless so those compositors get real GL and
# actually render. Override with TBOX_E2E_GPU=virgl|plain.
#
# On a GPU-less runner we fall back to the plain 2D virtio device. This comment used to say
# that was "fine for cosmic/kde/gnome (software fallbacks)". It is not, and
# the claim cost weeks of misdirected debugging: cosmic and xfce are Smithay
# too, so on hosted runners they don't render blank — they never start at
# all. installer-smoke run 29914643652:
#
#   cosmic: libEGL: failed to create dri2 screen
#   xfce:   greetd: check_children: greeter exited without creating a session
#           greetd.service: Failed with result 'start-limit-hit'
#
# There is no software fallback for any of them. KDE is NOT the exception this
# comment previously claimed: plasmalogin's autologin session and its greeter
# both die instantly on a hosted runner (installer-smoke run 30234237855):
#
#   plasmalogin-helper: Starting Wayland user session ... startplasma-wayland
#   plasmalogin-helper: pam_unix(plasmalogin-autologin:session): session closed
#   plasmalogin: Auth: plasmalogin-helper exited with 5
#   ... then the same for the greeter, in a restart loop
#
# `eglinfo` on that runner lists no EGL_EXT_device_drm at all, so kwin_wayland
# is in the same position as the Smithay compositors.
#
# GNOME is the only desktop still believed verifiable without a render node,
# and that belief is now untested rather than demonstrated — the smoke matrix
# has never run gnome. For everything else use scripts/iso-e2e-gpu.sh on a
# host with a real render node.
#
# WHETHER OR NOT virgl engages, "GDM slow or black" under this GPU-less path
# is expected and is NOT a boot failure (tunaOS#581). The guest's display
# stack falls back to Mesa's llvmpipe software rasteriser, whose first frame
# can trail the serial contract markers by a minute or more on a 2-4 vCPU
# runner — the VM is healthy and simply has not painted yet. The boot gates
# therefore key off the serial markers (the #575 mitigation), and the
# evidence screenshot waits for paint (wait_for_paint / TBOX_E2E_PAINT_TIMEOUT)
# instead of a fixed sleep. Screendump reads the current scanout buffer, so
# while llvmpipe is mid-frame the capture is black; VT-switching to a tty
# other than the compositor's shows black for a different reason — the live
# squash runs getty only on tty1 and the serial console (ttyS0), so tty3 has
# no console to switch to; the Wayland compositor holds tty1. The serial log
# is the source of truth for "is it up", pixels are only for the gallery.
#
# The display device is per machine type, not per taste. `-vga virtio` is
# shorthand for virtio-vga: a virtio-gpu behind a VGA-compatible PCI region,
# and the VGA half only exists on targets that have legacy VGA — x86. On
# qemu-system-aarch64 the type does not exist, and QEMU says so in the least
# helpful way it can:
#
#   qemu-system-aarch64: type is NULL
#   qemu-system-aarch64: Virtio VGA not available. Perhaps you want to
#     install qemu-system-modules-opengl package?
#   ERROR: QEMU failed to daemonize
#
# (albacore:kde, iso:kde linux-arm64, run 34001369641 — with
# qemu-system-modules-opengl installed by the step before, so the hint is
# wrong. Ubuntu ships hw-display-virtio-vga.so for arm64 too, but the
# aarch64 binary's modinfo table registers no virtio-vga type, so the module
# on disk is inert there; it does register virtio-gpu-pci and
# virtio-gpu-gl-pci.) The `virt` machine's devices are the VGA-less
# virtio-gpu-pci and, for virgl, virtio-gpu-gl-pci. screendump reads the scanout of either, so
# nothing downstream changes; only the device name does. QEMU_MACHINE is
# decided with the emulator above, the same way CPU_ARG keys off it below.
if [[ "$QEMU_MACHINE" == "virt" ]]; then
	_gpu_plain_args=(-device virtio-gpu-pci)
	_gpu_gl_device="virtio-gpu-gl-pci"
else
	_gpu_plain_args=(-vga virtio)
	_gpu_gl_device="virtio-vga-gl"
fi
_gpu_mode="${TBOX_E2E_GPU:-auto}"
QEMU_GPU_ARGS=("${_gpu_plain_args[@]}" -display none)
if [[ "$_gpu_mode" != "plain" ]] && { [[ "$_gpu_mode" == "virgl" ]] || [[ -e /dev/dri/renderD128 ]]; } &&
	"$QEMU" -device help 2>/dev/null | grep -qF "$_gpu_gl_device"; then
	# egl-headless is NOT a display in its own right — it renders GL locally and
	# expects another UI to present the result. Without one, `screendump` fails:
	#
	#   (qemu) screendump /path/shot.ppm
	#   Error: no surface
	#
	# That is silent in practice: iso-e2e.sh, installer-walkthrough.py,
	# run-walkthrough.sh and the weekly screenshot workflows are ALL built on
	# screendump, and their callers `|| true` past a failure — so switching to
	# a GPU host would have produced zero screenshots while still reporting
	# success. The gap never showed up because virgl only engages on a host
	# with a render node, which CI runners do not have.
	#
	# -vnc is what makes capture possible at all, but note it does NOT rescue
	# screendump: under GL scanout the monitor still answers "no surface". It
	# is the VNC *client* path that works, because the server reads the texture
	# back for its clients — see screenshot() below. A unix socket rather than
	# a :N display keeps this off the network and avoids collisions between
	# concurrent runs.
	# The -vnc argument needs OUTPUT_DIR, which is defined further down, so it
	# is appended there rather than here.
	QEMU_GPU_ARGS=(-device "$_gpu_gl_device" -display "egl-headless,rendernode=/dev/dri/renderD128")
	QEMU_NEEDS_VNC_SURFACE=1
	echo "==> GPU: virgl (${_gpu_gl_device} + egl-headless /dev/dri/renderD128 + vnc surface) — Smithay compositors can render"
else
	echo "==> GPU: ${_gpu_plain_args[*]} headless (virgl unavailable) — guest software rendering required"
	# Tell the screen checkpoints to REPORT rather than enforce the pixel
	# assertions for the desktops listed under needs_virgl in
	# tests/install-pipeline-screens.yaml. Without this every such cell fails
	# its live-desktop checkpoint on every CI runner, none of which has a
	# render node.
	#
	# Measured caveat worth keeping: cosmic is on that list but does NOT in
	# fact need virgl — cosmic-comp drew fine on a host with no virtio-vga-gl
	# (framebuffer stddev 0.13, and the calibrated keywords matched). The blank
	# cosmic frames that motivated the list were greetd's source_profile hang,
	# not the GPU. Trimming the list would make the gate real for cosmic; it is
	# left alone here because that belongs with a CI measurement, not with this
	# merge.
	TUNAOS_CHECKPOINT_NO_GPU=1
fi

# Locate architecture-appropriate UEFI firmware. Path varies across distros
# (Debian/Ubuntu, Fedora, RHEL, Brew). We also need a writable copy of the
# variables file for UEFI to persist its NVRAM during boot.
UEFI_CODE="${UEFI_CODE:-}"
UEFI_VARS_SRC="${UEFI_VARS_SRC:-}"
if [[ "$QEMU_MACHINE" == "virt" ]]; then
	UEFI_CODE_CANDIDATES=(
		/usr/share/AAVMF/AAVMF_CODE.fd
		/usr/share/AAVMF/AAVMF_CODE.ms.fd
		/usr/share/qemu-efi-aarch64/QEMU_EFI.fd
	)
	UEFI_VARS_CANDIDATES=(
		/usr/share/AAVMF/AAVMF_VARS.fd
		/usr/share/AAVMF/AAVMF_VARS.ms.fd
		/usr/share/qemu-efi-aarch64/vars-template-pflash.raw
	)
else
	UEFI_CODE_CANDIDATES=(
		/usr/share/OVMF/OVMF_CODE_4M.fd
		/usr/share/OVMF/OVMF_CODE.fd
		/usr/share/edk2/ovmf/OVMF_CODE.fd
		/usr/share/edk2-ovmf/x64/OVMF_CODE.fd
		/usr/share/ovmf/OVMF.fd
		/home/linuxbrew/.linuxbrew/Cellar/qemu/*/share/qemu/edk2-x86_64-code.fd
	)
	UEFI_VARS_CANDIDATES=(
		/usr/share/OVMF/OVMF_VARS_4M.fd
		/usr/share/OVMF/OVMF_VARS.fd
		/usr/share/edk2/ovmf/OVMF_VARS.fd
		/usr/share/edk2-ovmf/x64/OVMF_VARS.fd
	)
fi
if [[ -z "${UEFI_CODE:-}" ]]; then
	for f in "${UEFI_CODE_CANDIDATES[@]}"; do
		if [[ -f "$f" ]]; then
			UEFI_CODE="$f"
			break
		fi
	done
fi
if [[ -z "${UEFI_VARS_SRC:-}" ]]; then
	for f in "${UEFI_VARS_CANDIDATES[@]}"; do
		if [[ -f "$f" ]]; then
			UEFI_VARS_SRC="$f"
			break
		fi
	done
fi
if [[ -z "${UEFI_CODE:-}" ]]; then
	echo "ERROR: UEFI firmware not found for $HOST_ARCH — install the architecture's OVMF/AAVMF package" >&2
	exit 77
fi

# Decide on acceleration. /dev/kvm requires both presence and the calling
# user having r/w on it. Some CI runners gate KVM behind a sysctl + cgroup
# config that succeeds on access check but blocks at instantiation, so we
# allow --no-kvm to fall back to TCG.
ACCEL="tcg"
if [[ "$NO_KVM" -eq 0 ]] && [[ -r /dev/kvm ]] && [[ -w /dev/kvm ]]; then
	ACCEL="kvm"
fi
CPU_ARG="max"
if [[ "$ACCEL" == "kvm" ]]; then
	CPU_ARG="host"
elif [[ "$QEMU_MACHINE" == "pc" ]]; then
	# Broaden the TCG CPU to include modern extensions that post-2020
	# shim/GRUB binaries require. The default qemu64 omits SSE4, AES-NI,
	# XSAVE, and AVX, causing #UD crashes when loading EFI bootloaders
	# from newer distros (e.g. AlmaLinux Kitten 10 / yellowfin).
	CPU_ARG="qemu64,+sse4.1,+sse4.2,+aes,+xsave,+xsaveopt,+xsavec,+xsaves,+popcnt,+avx,+avx2"
fi

# Fail early and legibly if the forward port is taken. QEMU's own error —
# "Could not set up host forwarding rule 'tcp::2222-:22'" — arrives after the
# disk image is created and reads like a QEMU fault rather than "something
# else is already listening".
if command -v ss &>/dev/null && ss -tln 2>/dev/null | grep -q ":${SSH_PORT} "; then
	echo "ERROR: port ${SSH_PORT} is already in use; the guest SSH forward cannot bind." >&2
	echo "       Set TBOX_E2E_SSH_PORT to a free port, e.g.:" >&2
	echo "         TBOX_E2E_SSH_PORT=2322 $0 $*" >&2
	exit 77
fi

# ── Per-run scratch files ───────────────────────────────────────────────────

OVMF_VARS="${OUTPUT_DIR}/UEFI_VARS.fd"
MONITOR_SOCK="${OUTPUT_DIR}/monitor.sock"
SERIAL_LOG="${OUTPUT_DIR}/serial.log"
LIVE_SERIAL_LOG="${OUTPUT_DIR}/live-serial.log"
LUKS_EVIDENCE_LOG="${OUTPUT_DIR}/luks-evidence.log"
INSTALL_DISK="${OUTPUT_DIR}/install-disk.qcow2"
QEMU_PIDFILE="${OUTPUT_DIR}/qemu.pid"

# What the run is currently waiting on, as a file rather than a variable: the
# wall-clock watchdog below runs in a background subshell forked before any of
# this happens, so it has a frozen copy of every variable and can only learn
# the current phase by reading it back off disk. Without that, a watchdog
# firing can say "it hung" but not "it hung waiting for X", which is most of
# the value (#1100).
PHASE_FILE="${OUTPUT_DIR}/current-phase.txt"
: >"$PHASE_FILE"

# Announce a phase AND record it for the watchdog. Same output as the plain
# `echo "==> ..."` it replaces, so nothing that greps this log changes.
e2e_phase() {
	printf '%s | %s\n' "$(date -u +%H:%M:%SZ)" "$*" >"$PHASE_FILE"
	echo "==> $*"
}

# A dedicated swap disk for the live guest, attached only to the install boot.
#
# The composefs install path cannot use fisherman's bootcDirect shortcut: bootc
# has to run in a container, so podman first copies the exported OCI layout
# into a scratch store, and podman's anonymous memory during that copy scales
# with the image, not with a fixed buffer. Measured on run 30730744132
# (sailfin:gnome, 8192 MiB guest, no swap):
#
#   Out of memory: Killed process 2978 (podman) total-vm:9250052kB,
#   anon-rss:7147396kB ... Free swap = 0kB / Total swap = 0kB
#
# It was still growing when the kernel killed it, i.e. raising --memory alone
# only moves the cliff: the guest has to have somewhere to push cold pages.
#
# CORRECTION (tunaOS#972). That allocation was not the OCI copy. The live root
# listed /var/lib/superiso-store in /etc/containers/mounts.conf, and podman's
# mounts.conf handling reads the entire source tree into memory and copies it
# into the container's runroot — a tmpfs here — so every install container
# duplicated the payload store twice over. Run 30731534696 (10240 MiB + this
# swap disk) proved it by failing the same way with ENOSPC on /run instead of
# an OOM. customize-live.sh no longer writes that file. The swap disk stays as
# cheap headroom for the real staging copies, but it is no longer load-bearing.
# The live root cannot hold a swapfile (its writable layer is a tmpfs, so a
# swapfile there is memory backed by memory), and the target disk is about to
# be repartitioned, so swap needs a disk of its own. Sparse qcow2: it only
# occupies what the guest actually pages out.
#
# Addressed by serial (/dev/disk/by-id/virtio-e2eswap), never by /dev/vdX: the
# fisherman recipe installs to /dev/vda and this disk must never be confused
# with it.
SWAP_DISK="${OUTPUT_DIR}/swap-disk.qcow2"
SWAP_DISK_SERIAL="e2eswap"
SWAP_DISK_BYID="/dev/disk/by-id/virtio-${SWAP_DISK_SERIAL}"

# A scratch disk for the generic (no-fisherman) install path's container
# storage. The live overlay's upperdir is an 8G tmpfs backed by guest RAM +
# swap, so a stock-image pull (aurora ≈ 9G uncompressed) physically cannot
# land there — the same wall #941 measured from the other direction.
# Attached to every live boot (a sparse qcow2 costs nothing unless written)
# and only formatted/mounted by run_install_generic; addressed by serial for
# the same never-confuse-with-vda reason as the swap disk.
SCRATCH_DISK="${OUTPUT_DIR}/scratch-disk.qcow2"
SCRATCH_DISK_SERIAL="e2escratch"
SCRATCH_DISK_BYID="/dev/disk/by-id/virtio-${SCRATCH_DISK_SERIAL}"

# QEMU writes the guest console into SERIAL_LOG, and several code paths below
# tee ssh output into that same file. `-serial file:PATH` opens the file
# O_WRONLY|O_CREAT|O_TRUNC and writes at QEMU's OWN offset, so the moment a
# tee appends, every later console write lands back in the middle of the file
# and overwrites whatever the tee put there (and vice versa).
#
# That is not theoretical. run 30729902967's serial.log carries a shredded
# `ot ok - network connectivity` line, and the guest console goes silent from
# the first tee onward, which is exactly the window (the bootc install) where
# an OOM report, hung-task splat or panic would have explained why the guest
# stopped answering ssh. The evidence was overwritten, so the failure could
# not be diagnosed from the artifact at all.
#
# append=on opens O_APPEND instead: both writers always land at EOF, so the
# console and the ssh transcript interleave instead of eating each other.
# Nothing relies on QEMU truncating: the log is rm -f'd per run below and
# explicitly truncated before the installed boot.
E2E_SERIAL_ARGS=(
	-chardev "file,id=e2eserial,path=${SERIAL_LOG},append=on"
	-serial chardev:e2eserial
)

# See the egl-headless block above: it renders GL but presents nothing, so
# screendump has no surface and every screenshot in this repo silently fails.
# (VNC alone does not fix screendump under GL scanout — see screenshot().)
# VNC on a unix socket materialises the framebuffer without opening a port.
if [[ "${QEMU_NEEDS_VNC_SURFACE:-0}" == "1" ]]; then
	QEMU_GPU_ARGS+=(-vnc "unix:${OUTPUT_DIR}/vnc.sock")
fi

# ── Guest SSH transport ─────────────────────────────────────────────────────
# Everything that talks to the guest goes through GUEST_SSH/GUEST_SCP, set
# here once (the per-function copies used to drift — see E2E_SSH_OPTS above).
# Two transports exist:
#
#   tcp   (default) sshpass as liveuser through QEMU's hostfwd on
#         127.0.0.1:${SSH_PORT}. Requires the image to ship a TCP sshd and a
#         liveuser with password "live" — true for every tunaOS live ISO.
#   vsock root over AF_VSOCK. Stock Fedora — and therefore the non-tunaOS
#         reference images (aurora, bluefin) — ships sshd.service disabled;
#         on live media only systemd-ssh-generator's AF_UNIX + AF_VSOCK
#         listeners exist, so every hostfwd connection is reset and the tcp
#         probe loops to timeout (tacklebox#178, iso-builder run 31105807882).
#         The generator's vsock listener is purpose-built for exactly this
#         kind of VM access, and systemd's tmpfiles provision.conf (v254+)
#         imports the SMBIOS credential ssh.authorized_keys.root into
#         /root/.ssh/authorized_keys at boot — so a per-run keypair passed on
#         the QEMU command line authenticates root with zero image changes.
#
# check_ssh() probes tcp first and only switches to vsock when tcp fails but
# the vsock listener answers, so tunaOS images keep the exact path they have
# always had. Once chosen, the transport sticks for the rest of the run.
SSH_TRANSPORT="tcp"
GUEST_HOME="/home/liveuser"
GUEST_SCP_DEST="liveuser@127.0.0.1"
GUEST_SSH=()
GUEST_SCP=()
VSOCK_WHY=""

# Guest CIDs 0-2 are reserved (hypervisor/loopback/host). Deriving the CID
# from the (already collision-managed) SSH port keeps two concurrent runs on
# one host from fighting over a CID the same way they would over port 2222.
VSOCK_CID="${TBOX_E2E_VSOCK_CID:-$((SSH_PORT + 1000))}"
VSOCK_SSH_KEY="${OUTPUT_DIR}/vsock-ssh-key"
VSOCK_ARGS=()

use_tcp_transport() {
	SSH_TRANSPORT="tcp"
	GUEST_HOME="/home/liveuser"
	GUEST_SCP_DEST="liveuser@127.0.0.1"
	GUEST_SSH=(sshpass -p live ssh "${E2E_SSH_OPTS[@]}" -p "$SSH_PORT" liveuser@127.0.0.1)
	# scp takes -P (capital) for the port; sharing one array with ssh's -p
	# is how #941's "stat local 2222" bug happened. Keep them separate.
	GUEST_SCP=(sshpass -p live scp "${E2E_SSH_OPTS[@]}" -P "$SSH_PORT")
}

use_vsock_transport() {
	SSH_TRANSPORT="vsock"
	GUEST_HOME="/root"
	# The hostname is never resolved (ProxyCommand carries the connection);
	# it only names the guest in known-hosts noise and scp destinations.
	GUEST_SCP_DEST="root@e2e-vsock"
	local -a common=(
		-i "$VSOCK_SSH_KEY" -o IdentitiesOnly=yes -o BatchMode=yes
		-o "ProxyCommand=socat - VSOCK-CONNECT:${VSOCK_CID}:22"
	)
	GUEST_SSH=(ssh "${common[@]}" "${E2E_SSH_OPTS[@]}" root@e2e-vsock)
	GUEST_SCP=(scp "${common[@]}" "${E2E_SSH_OPTS[@]}")
}
use_tcp_transport

# Host-side requirements for the fallback: a writable /dev/vhost-vsock (the
# module is usually shipped but not loaded — in CI this script runs as root,
# so load it here rather than asking every workflow to), a vsock-capable
# socat for the ProxyCommand, and ssh-keygen for the per-run key. Missing any
# of them just leaves VSOCK_ARGS empty: the QEMU command line is unchanged
# and the harness behaves exactly as before the fallback existed.
setup_vsock() {
	if [[ ! -e /dev/vhost-vsock ]]; then
		modprobe vhost_vsock 2>/dev/null || sudo -n modprobe vhost_vsock 2>/dev/null || true
	fi
	if [[ ! -w /dev/vhost-vsock ]]; then
		echo "==> vsock SSH fallback unavailable (no writable /dev/vhost-vsock) — TCP only"
		return 0
	fi
	if ! command -v socat &>/dev/null || ! socat -V 2>/dev/null | grep -qi vsock; then
		echo "==> vsock SSH fallback unavailable (no vsock-capable socat) — TCP only"
		return 0
	fi
	command -v ssh-keygen &>/dev/null || return 0
	rm -f "$VSOCK_SSH_KEY" "${VSOCK_SSH_KEY}.pub"
	ssh-keygen -q -t ed25519 -N "" -C "tunaos-iso-e2e" -f "$VSOCK_SSH_KEY"
	# base64 without -w0 for macOS compatibility; the credential value must
	# be one SMBIOS string, so strip the wrapping newlines. The base64
	# alphabet contains no commas, so no QEMU option-escaping is needed.
	local pub_b64
	pub_b64=$(base64 <"${VSOCK_SSH_KEY}.pub" | tr -d '\n')
	# The key rides under TWO credential names because they are consumed by
	# different mechanisms and only the second one is known to work on the
	# aurora-shaped images this fallback exists for:
	#
	#   ssh.authorized_keys.root — tmpfiles provision.conf writes it to
	#     /root/.ssh/authorized_keys. On bootc/ostree images /root is a
	#     symlink into /var/roothome, and aurora attempt 7 (iso-builder run
	#     31115116876) proved the file never lands: the vsock handshake
	#     completed and sshd answered "Permission denied (publickey)".
	#     Kept because it is the documented generic mechanism and costs one
	#     SMBIOS string.
	#   ssh.ephemeral-authorized_keys-all — imported by the generated
	#     sshd-vsock/sshd-unix-local instances themselves (verified in
	#     aurora's systemd-ssh-generator: AuthorizedKeysFile
	#     ${CREDENTIALS_DIRECTORY}/ssh.ephemeral-authorized_keys-all),
	#     valid for every user with no home-directory involvement — exactly
	#     the listener this fallback dials.
	VSOCK_ARGS=(
		-device "vhost-vsock-pci,guest-cid=${VSOCK_CID}"
		-smbios "type=11,value=io.systemd.credential.binary:ssh.authorized_keys.root=${pub_b64}"
		-smbios "type=11,value=io.systemd.credential.binary:ssh.ephemeral-authorized_keys-all=${pub_b64}"
	)
	echo "==> vsock SSH fallback armed (guest-cid=${VSOCK_CID})"
}
setup_vsock

record_luks_evidence() {
	[[ "$LUKS" -eq 1 ]] || return 0
	echo "$1" | tee -a "$LUKS_EVIDENCE_LOG"
	# The qualification report is one file for both legs; the plain leg has
	# LUKS=0 and records through record_qualification instead.
	if [[ "${TUNAOS_E2E_QUALIFY_ENCRYPTED:-0}" -eq 1 ]]; then
		echo "$1" >>"${OUTPUT_DIR}/qualification-evidence.log"
	fi
}

# Independent qualification evidence. Unlike record_luks_evidence this also
# records the plain leg, where LUKS=0 would otherwise suppress every line.
record_qualification() {
	echo "$1" | tee -a "${OUTPUT_DIR}/qualification-evidence.log"
}

# ── Emulated TPM 2.0 (swtpm) — LUKS mode only ───────────────────────────────
# Every boot that needs the TPM — the generic (--block-setup tpm2-luks)
# path's install-time enrollment, fisherman's first-boot enrollment oneshot
# (tunaOS#680), and any later unlock/verification boot — must see the SAME
# swtpm STATE, so TPM_DIR is created once and reused (start_swtpm keep)
# across boots. The swtpm PROCESS itself does not survive a boot on its own,
# though: it exits when the QEMU it is attached to disconnects, so each
# caller that needs it on a later boot restarts it against the preserved
# state dir rather than assuming it is still running. TPM_ARGS is empty
# unless --luks is set, so non-LUKS modes are byte-for-byte unchanged.
TPM_DIR="${OUTPUT_DIR}/swtpm"
TPM_SOCK="${TPM_DIR}/swtpm-sock"
TPM_PIDFILE="${TPM_DIR}/swtpm.pid"
TPM_ARGS=""

start_swtpm() {
	# "keep": preserve the TPM state dir. swtpm exits when its QEMU
	# disconnects, so the generic path's auto-unlock reboot has to restart
	# it — and the LUKS key bootc sealed at install time only unseals
	# against that same state.
	local keep="${1:-}"
	command -v swtpm &>/dev/null || {
		echo "ERROR: --luks requires swtpm (install the 'swtpm' package)" >&2
		return 77
	}
	[[ "$keep" == "keep" ]] || rm -rf "$TPM_DIR"
	rm -f "$TPM_SOCK" "$TPM_PIDFILE"
	mkdir -p "$TPM_DIR"
	echo "==> Starting swtpm (TPM 2.0) at ${TPM_SOCK}"
	swtpm socket \
		--tpmstate "dir=${TPM_DIR}" \
		--ctrl "type=unixio,path=${TPM_SOCK}" \
		--tpm2 \
		--flags startup-clear \
		--daemon \
		--pid "file=${TPM_PIDFILE}"
	for _ in $(seq 1 20); do
		[[ -S "$TPM_SOCK" ]] && break
		sleep 0.5
	done
	[[ -S "$TPM_SOCK" ]] || {
		echo "ERROR: swtpm socket did not appear" >&2
		return 1
	}
	# tpm-crb is the CRB interface OVMF/edk2 measures into; works on q35 and pc.
	TPM_ARGS="-chardev socket,id=chrtpm,path=${TPM_SOCK} -tpmdev emulator,id=tpm0,chardev=chrtpm -device tpm-crb,tpmdev=tpm0"
}

# Fresh OVMF NVRAM each run — UEFI writes state during install (boot order,
# secure-boot vars). Reusing a stale one masks regressions.
if [[ -n "$UEFI_VARS_SRC" ]]; then
	cp -f "$UEFI_VARS_SRC" "$OVMF_VARS"
else
	# Some packaging only ships a combined OVMF.fd; create empty vars file
	# as a fallback (UEFI will populate it).
	truncate -s 4M "$OVMF_VARS"
fi
rm -f "$MONITOR_SOCK" "$SERIAL_LOG" "$QEMU_PIDFILE"

# ── Cleanup on exit ─────────────────────────────────────────────────────────

# SLIRP netdev value for the live/installer VM. With restrict=on the
# hostfwd SSH forward still works but the guest has no route out, so a
# successful install is itself the proof that it ran offline (#4903).
# TBOX_E2E_OFFLINE=0 keeps the full outbound route. The default is 1 in
# install mode (the lane that proves an offline install) and 0 elsewhere.
e2e_offline() {
	local default=0
	[[ "${MODE:-}" == install ]] && default=1
	if [[ "${TBOX_E2E_OFFLINE:-$default}" == 1 ]]; then echo 1; else echo 0; fi
}

e2e_netdev() {
	local nd="user,id=net0,hostfwd=tcp::${SSH_PORT}-:22"
	[[ "$(e2e_offline)" == 1 ]] && nd="${nd/user,/user,restrict=on,}"
	echo "$nd"
}

# Clear the unix sockets a previous QEMU left behind, immediately before
# launching the next one. This is bug 1 of #946.
#
# QEMU does not unlink a stale unix socket before binding, and — critically —
# it does not fail either: it logs nothing and boots on with no VNC server.
# So the installed-boot VM silently had no VNC at all, socat got "Connection
# refused", the capture fell back to screendump, and screendump cannot read a
# GL scanout — hence `rendered=absent` on the only host configuration where
# the render path can work at all.
#
# Called from every launcher rather than from cleanup_vm: cleanup runs on the
# way out, and the run that matters is the one that starts next.
reset_qemu_sockets() {
	rm -f "${OUTPUT_DIR}/vnc.sock" "$MONITOR_SOCK"
}

# shellcheck disable=SC2329  # invoked via `trap cleanup_vm EXIT`
cleanup_vm() {
	# Stop the timelapse FIRST, while QEMU is still alive: the recorder reads
	# frames through the monitor socket, and everything below this point is
	# dedicated to killing the process that serves it. Assembly itself needs
	# no VM, but a recorder still looping against a dead socket would spin
	# until the trap finished.
	#
	# Unconditional and non-fatal. record-timelapse.sh returns 0 when there is
	# nothing to assemble, and this runs on the EXIT trap — an error here would
	# overwrite the exit status of the test that actually ran.
	if [[ -n "${TIMELAPSE_DIR:-}" ]]; then
		bash "${SCRIPT_DIR}/record-timelapse.sh" stop "$TIMELAPSE_DIR" || true
	fi
	# `|| true` is load-bearing under `set -e`: once the watchdog has FIRED it
	# has already exited, so this kill fails, and without the guard the
	# non-zero status aborts cleanup_vm right here — skipping the QEMU and
	# swtpm teardown below in precisely the case that needs it most, leaving
	# both orphaned on the runner. Verified by running the pattern both ways.
	if [[ -n "${WATCHDOG_PID:-}" ]]; then
		kill "$WATCHDOG_PID" 2>/dev/null || true
	fi
	if [[ "$KEEP_VM" -eq 1 ]]; then
		echo "==> --keep-vm set; VM left running (monitor: ${MONITOR_SOCK})"
		return
	fi
	if [[ -f "$QEMU_PIDFILE" ]]; then
		local pid
		pid=$(cat "$QEMU_PIDFILE" 2>/dev/null || true)
		if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
			# Polite shutdown first; SIGKILL after 5s if still alive.
			if [[ -S "$MONITOR_SOCK" ]] && command -v socat &>/dev/null; then
				echo "system_powerdown" | socat - "UNIX-CONNECT:${MONITOR_SOCK}" 2>/dev/null || true
				sleep 5
			fi
			kill -TERM "$pid" 2>/dev/null || true
			sleep 2
			kill -KILL "$pid" 2>/dev/null || true
		fi
	fi
	# Tear down the emulated TPM (LUKS mode).
	if [[ -f "$TPM_PIDFILE" ]]; then
		local tpid
		tpid=$(cat "$TPM_PIDFILE" 2>/dev/null || true)
		[[ -n "$tpid" ]] && kill "$tpid" 2>/dev/null || true
	fi
}
# ── Agent debugging instructions ────────────────────────────────────────────
# Printed on ANY non-zero exit, from the EXIT trap, so every one of this
# script's 60-odd failure paths gets it without each having to remember.
#
# Written because an agent (me) burned real time on this harness working out
# facts that were never printed anywhere: that the serial console goes to
# serial.log inside the output dir rather than to stdout; that the SSH-based
# modes cannot work on published media because production images disable sshd;
# that the image ref is parsed from the ISO FILENAME, so a renamed download
# fails for a reason unrelated to the ISO; and that the output directory holds
# screenshots and a boot-diagnostics dump that nothing mentions. A failing gate
# that does not say where its evidence lives makes every consumer rediscover
# the layout.
#
# Keep this factual and current. A stale pointer is worse than none, because it
# sends the reader somewhere confidently wrong.
_agent_debug_instructions() {
	local rc="$1"
	[[ "$rc" -eq 0 ]] && return 0
	# Only the outermost invocation should print; nested subshells inherit the
	# trap and would repeat this several times per failure.
	[[ "${_AGENT_HINT_PRINTED:-0}" -eq 1 ]] && return 0
	_AGENT_HINT_PRINTED=1

	printf '\n'
	echo "════════════════════════════════════════════════════════════════════"
	echo "AGENT DEBUG INSTRUCTIONS — iso-e2e.sh exited ${rc} (mode=${MODE:-?} variant=${VARIANT:-?} flavor=${FLAVOR:-?})"
	echo "════════════════════════════════════════════════════════════════════"
	echo "Evidence lives in the output directory, NOT in this log:"
	echo "  ${OUTPUT_DIR:-<unset>}"
	echo
	echo "Read these first, in this order:"
	echo "  serial.log                     guest kernel + systemd console AND the"
	echo "                                 forwarded journal (each unit's own stderr)"
	echo "  installed-serial.log           the same for the post-install boot (LUKS/install modes)"
	echo "  current-phase.txt              which phase was in flight when it died"
	echo "  boot-diagnostics.txt           failed-unit status/journal/coredump, when"
	echo "                                 collected — needs SSH, which the worst"
	echo "                                 failures break; serial.log always has it"
	echo "  *.ppm / *.png                  framebuffer captures (00-boot, 10-ready, 30-installed)"
	echo "  walkthrough/                   per-step installer frames + TAP (published mode)"
	echo
	echo "Useful commands:"
	echo "  grep -aE 'not ok - |TUNAOS_' \"${OUTPUT_DIR:-.}\"/serial.log"
	echo "  tesseract <frame>.png stdout --psm 6      # read a screenshot"
	echo
	echo "Facts that are not obvious and have cost time before:"
	echo "  * Exit codes: 2 = never became ready, 3 = install/contract failed."
	echo "  * The image ref is derived from the ISO FILENAME (<variant>-<flavor>-...)."
	echo "    Renaming a download makes this probe the wrong image and fail for an"
	echo "    unrelated reason."
	echo "  * --luks/--ssh-only/--kickstart/--app-launch need sshd IN THE GUEST."
	echo "    Production ISOs ship it disabled, so those modes only work on dev"
	echo "    ISOs. For published media use --published, which drives the GUI"
	echo "    through the QEMU monitor instead."
	echo "  * A blank framebuffer (stddev 0) means the compositor never painted;"
	echo "    check serial.log for the display manager before suspecting the ISO."
	echo
	echo "Known-failure catalogue, symptom-indexed:"
	echo "  docs/ci-troubleshooting/"
	echo "════════════════════════════════════════════════════════════════════"
}

_on_exit() {
	local rc=$?
	cleanup_vm
	if [[ -n "${VISUAL_SECRET_RECIPE:-}" ]]; then
		rm -f "$VISUAL_SECRET_RECIPE"
	fi
	if [[ "${TUNAOS_E2E_VISUAL_JOURNEY:-0}" -eq 1 && -f "${OUTPUT_DIR}/visual-journey.json" ]]; then
		local cleanup_rc=0
		python3 "${SCRIPT_DIR}/install-checkpoints.py" "$OUTPUT_DIR" \
			--variant "$VARIANT" --flavor "$FLAVOR" --journey-stage cleanup || cleanup_rc=$?
		if [[ "$cleanup_rc" -ne 0 && "$rc" -eq 0 ]]; then
			rc=9
		fi
	fi
	_agent_debug_instructions "$rc"
	[[ "${TUNAOS_E2E_VISUAL_JOURNEY:-0}" -eq 1 ]] && exit "$rc"
	return "$rc"
}
trap _on_exit EXIT
# Without this, SIGTERM kills the shell outright and the EXIT trap never runs,
# so the watchdog below would leave QEMU and swtpm orphaned on the runner.
trap 'exit 143' TERM

# ── Wall-clock backstop ───────────────────────────────────────────────────
# #940 bounded the scp and added keepalives, which fixes the hang we know
# about. This bounds the harness as a WHOLE, which is a different guarantee:
# per-call `timeout` wrappers keep getting missed one at a time, and that is
# precisely how the scp in run_install() went unguarded while both its
# neighbours — the `podman load` after it and `timeout 1800` on fisherman —
# were bounded. Nobody omitted it on purpose.
#
# `--timeout 1200` does not cover this: it is per-phase, consulted only at the
# readiness marker and the graphical-session wait, so the workflow passing it
# bought nothing during the transfer.
#
# The point is the failure MODE, not the specific bug. With this, the next
# missed guard produces a red cell with evidence and a pointer to the line it
# hung on. Without it, three runs held runners for 2h14m-2h42m and left no
# diagnosis at all — the log had to be recovered by cancelling them by hand,
# because GitHub returns BlobNotFound for a running job.
#
# Deliberately generous. 10800 is not arbitrary: it is what this script's own
# per-call guards can legitimately add up to on the slowest path (1800 pull +
# 1800 podman run + 1800 scp + 1800 podman load + 3600 fisherman install), so
# anything shorter as a fixed value could cut off a working-but-slow run.
# Set E2E_WALL_CLOCK_LIMIT=0 to disable.
E2E_WALL_CLOCK_LIMIT="${E2E_WALL_CLOCK_LIMIT:-10800}"

# ...but "generous" is only safe if the job actually has that much time left,
# and the old comment here reasoned that 10800s sits "well under
# timeout-minutes: 240" — comparing the script's budget against the WHOLE
# job's budget while ignoring everything the job does before calling us.
# luks-e2e.yml spends a dev-ISO build first, and that is not small: guppy:xfce
# takes ~133 min there (runs 31232170155 and 31242742608, 133m30s and
# 132m18s), leaving ~105 min of the 240. A 180-minute relative backstop cannot
# fire inside 105 minutes, so on those cells this watchdog was dead code and
# the job-level timeout won instead — which cancels the job and takes the
# `if: always()` Collect/Upload evidence steps with it. That is precisely the
# outcome this backstop exists to prevent (#1100).
#
# So take an ABSOLUTE deadline from the caller and clamp to whichever comes
# first. This can only ever shorten the budget to something the job was never
# going to grant anyway — the job would have been killed at that point
# regardless, just without a diagnosis — so it introduces no risk of failing a
# run that would otherwise have passed.
if [[ -n "${E2E_WALL_CLOCK_DEADLINE:-}" ]]; then
	_remaining=$((E2E_WALL_CLOCK_DEADLINE - $(date +%s)))
	if ((_remaining <= 0)); then
		echo "ERROR: no time left in the job budget before iso-e2e.sh even started" >&2
		echo "       (E2E_WALL_CLOCK_DEADLINE=${E2E_WALL_CLOCK_DEADLINE} is already past)." >&2
		echo "       Everything before this step consumed the job's timeout-minutes." >&2
		exit 75
	fi
	# A deadline arms the watchdog even when the relative limit was disabled:
	# E2E_WALL_CLOCK_LIMIT=0 says "I don't want an arbitrary cap", not "let
	# the job get killed undiagnosed".
	if [[ "$E2E_WALL_CLOCK_LIMIT" -eq 0 ]]; then
		echo "==> Wall-clock backstop armed at ${_remaining}s by the job deadline (relative limit disabled)"
		E2E_WALL_CLOCK_LIMIT="$_remaining"
	elif ((_remaining < E2E_WALL_CLOCK_LIMIT)); then
		echo "==> Wall-clock backstop clamped to ${_remaining}s by the job deadline (was ${E2E_WALL_CLOCK_LIMIT}s)"
		E2E_WALL_CLOCK_LIMIT="$_remaining"
	fi
fi

# What the watchdog prints when it fires. Defined HERE, above the fork, because
# the subshell only has the functions and variables that existed when it was
# forked. "It hung" is not a diagnosis; the phase it hung in and the tail of
# the console it went quiet on are.
dump_hang_diagnosis() {
	local phase="(never recorded)" log
	[[ -s "$PHASE_FILE" ]] && phase="$(cat "$PHASE_FILE")"
	echo "===== iso-e2e.sh hang diagnosis ====================================="
	echo "waiting on : ${phase}"
	echo "mode       : ${MODE}  luks=${LUKS}  variant=${VARIANT:-?}:${FLAVOR:-?}"
	if [[ -f "$QEMU_PIDFILE" ]] && kill -0 "$(cat "$QEMU_PIDFILE" 2>/dev/null)" 2>/dev/null; then
		echo "qemu       : alive (pid $(cat "$QEMU_PIDFILE")) — the guest stopped talking, not QEMU"
	else
		echo "qemu       : not running — the guest died or was never started"
	fi
	for log in "$SERIAL_LOG" "$LIVE_SERIAL_LOG" \
		"${OUTPUT_DIR}/installed-serial.log" \
		"${OUTPUT_DIR}/installed-tpm-autounlock-serial.log"; do
		[[ -s "$log" ]] || continue
		echo "----- last 40 lines of ${log##*/} ($(wc -c <"$log") bytes) -----"
		tail -n 40 "$log" | tr -d '\r'
	done
	echo "====================================================================="
}

WATCHDOG_PID=""
if [[ "$E2E_WALL_CLOCK_LIMIT" -gt 0 ]]; then
	(
		sleep "$E2E_WALL_CLOCK_LIMIT"
		echo "ERROR: iso-e2e.sh exceeded its ${E2E_WALL_CLOCK_LIMIT}s wall-clock limit — terminating" >&2
		# Both destinations on purpose: stderr reaches the job log, and the
		# evidence log reaches the uploaded artifact. The job log is the one
		# that is NOT retrievable while a run is still going (GitHub answers
		# BlobNotFound), which is how the 07-31 hangs left nothing behind.
		dump_hang_diagnosis 2>&1 | tee -a "$LUKS_EVIDENCE_LOG" >&2
		echo "       See tunaOS#939 and tunaOS#1100." >&2
		kill -TERM "$$" 2>/dev/null || true
	) &
	WATCHDOG_PID=$!
fi

# Bring up the emulated TPM before any QEMU launch so both the install boot and
# the post-install reboot attach the same TPM state.
if [[ "$LUKS" -eq 1 ]]; then
	start_swtpm || exit $?
fi

# ── Boot the live ISO ───────────────────────────────────────────────────────

boot_live_iso() {
	# qemu-img lives in the qemu-utils Debian/Ubuntu package, which the
	# `qemu-system-x86` package depends on only as Recommends. If the
	# workflow's apt install line forgets it, every diagnostic ends up
	# baffling ("QEMU failed to daemonize" with no further detail).
	# Surface the missing-binary case before we try to use it.
	if ! command -v qemu-img &>/dev/null; then
		echo "ERROR: qemu-img not found (install qemu-utils on Debian/Ubuntu)" >&2
		return 77
	fi
	# Create install disk on first call; reuse if exists (kickstart path).
	if [[ ! -f "$INSTALL_DISK" ]]; then
		# fisherman refuses disks under 50 GiB (disk_too_small), so this
		# must stay above that. The qcow2 is sparse; size costs no runner disk.
		echo "==> Creating ${INSTALL_DISK_SIZE:-64G} install disk: ${INSTALL_DISK}"
		if ! qemu-img create -f qcow2 "$INSTALL_DISK" "${INSTALL_DISK_SIZE:-64G}"; then
			echo "ERROR: qemu-img create failed" >&2
			return 1
		fi
	fi

	# See SWAP_DISK above. Attached to the live/install boot only; the
	# installed system is booted without it and never records it in fstab.
	if [[ ! -f "$SWAP_DISK" ]]; then
		echo "==> Creating 8G swap disk: ${SWAP_DISK}"
		if ! qemu-img create -f qcow2 "$SWAP_DISK" 8G; then
			echo "ERROR: qemu-img create failed for the swap disk" >&2
			return 1
		fi
	fi

	# See SCRATCH_DISK above. Live boot only, like the swap disk.
	if [[ ! -f "$SCRATCH_DISK" ]]; then
		echo "==> Creating 32G scratch disk: ${SCRATCH_DISK}"
		if ! qemu-img create -f qcow2 "$SCRATCH_DISK" 32G; then
			echo "ERROR: qemu-img create failed for the scratch disk" >&2
			return 1
		fi
	fi

	# Kernel cmdline override: append `console=ttyS0` so the live env's
	# tunaos-live-ready.service marker reaches the serial log. We do this
	# via the OVMF boot menu's cmdline editing path, which the ISO's
	# grub.cfg accepts via the standard "e" key — but in unattended mode
	# we instead rely on the ISO's default cmdline already enabling
	# console=ttyS0 (livesys-config does this in upstream).

	e2e_phase "Booting ISO: ${ISO_PATH}"
	echo "==> Accel: ${ACCEL}, CPU: ${CPU_ARG}, MEM: ${MEMORY}M, CPUS: ${CPUS}"

	# shellcheck disable=SC2086  # TPM_ARGS is intentionally word-split (empty unless --luks)
	reset_qemu_sockets
	"$QEMU" \
		-smbios type=1,product=tunaos-countme-disabled \
		"${E2E_CREDENTIAL_ARGS[@]}" \
		-name "tunaos-iso-e2e" \
		-machine "$QEMU_MACHINE" \
		-cpu "$CPU_ARG" \
		-accel "$ACCEL" \
		-m "$MEMORY" \
		-smp "$CPUS" \
		${TPM_ARGS} \
		-drive "if=pflash,format=raw,readonly=on,file=${UEFI_CODE}" \
		-drive "if=pflash,format=raw,file=${OVMF_VARS}" \
		-drive "if=none,id=iso,file=${ISO_PATH},media=cdrom,readonly=on,format=raw" \
		-device virtio-scsi-pci,id=scsi \
		-device scsi-cd,drive=iso \
		-drive "if=none,id=disk,file=${INSTALL_DISK},format=qcow2" \
		-device virtio-blk-pci,drive=disk \
		-drive "if=none,id=swapdisk,file=${SWAP_DISK},format=qcow2" \
		-device "virtio-blk-pci,drive=swapdisk,serial=${SWAP_DISK_SERIAL}" \
		-drive "if=none,id=scratchdisk,file=${SCRATCH_DISK},format=qcow2" \
		-device "virtio-blk-pci,drive=scratchdisk,serial=${SCRATCH_DISK_SERIAL}" \
		-netdev "$(e2e_netdev)" \
		-device virtio-net-pci,netdev=net0 \
		${VSOCK_ARGS[@]+"${VSOCK_ARGS[@]}"} \
		-monitor "unix:${MONITOR_SOCK},server,nowait" \
		"${E2E_SERIAL_ARGS[@]}" \
		"${QEMU_GPU_ARGS[@]}" \
		-pidfile "$QEMU_PIDFILE" \
		-daemonize

	# Daemonized launch writes the pidfile then returns. Confirm.
	for _ in $(seq 1 30); do
		if [[ -s "$QEMU_PIDFILE" ]] && kill -0 "$(cat "$QEMU_PIDFILE")" 2>/dev/null; then
			echo "==> QEMU pid=$(cat "$QEMU_PIDFILE")"
			return 0
		fi
		sleep 1
	done
	echo "ERROR: QEMU failed to daemonize" >&2
	return 1
}

# A desktop image runs BOTH contracts: tunaos-base-contract.service at
# multi-user and the desktop contract at graphical. The disk Gate waited for
# the desktop marker alone, so a machine whose base contract had already
# failed still passed. yellowfin:kde (run 35957716969) and skipjack:kde (run
# 34705564876) promoted with dbus-broker and dbus.socket failed: SDDM starts
# without the system bus, so the desktop contract printed OK anyway
# (tunaOS#2664, #2485). verify-base-contract.sh fails on narrow, machine-level
# faults only (no system bus, `bootc status` broken, maintenance/offline), so
# a FAIL from it is never a per-variant opinion.
#
# Returns 0 when the base contract FAILED on this boot, 1 otherwise. The base
# unit can still be running when the desktop marker lands (both are in the
# boot transaction), so wait up to a grace period for its verdict. No marker
# at all is a warning, not a failure: an image built before the unit existed
# has none.
base_contract_failed_on_serial() {
	local serial="$1" grace="${2:-120}" deadline
	deadline=$(($(date +%s) + grace))
	while ! grep -qE "TUNAOS_BASE_CONTRACT_(OK|FAIL)" "$serial" 2>/dev/null; do
		if (($(date +%s) >= deadline)); then
			echo "WARN: no TUNAOS_BASE_CONTRACT_* marker within ${grace}s of the desktop marker; system bus unverified" >&2
			return 1
		fi
		sleep "${DISK_POLL_INTERVAL:-1}"
	done
	if grep -q "TUNAOS_BASE_CONTRACT_FAIL" "$serial" 2>/dev/null; then
		grep "TUNAOS_BASE_CONTRACT_FAIL" "$serial" | tr -d '\r' >&2
		return 0
	fi
	return 1
}

# Did the serial log say, in so many words, that the boot failed?
#
# The screenshot fallback below exists because bootc base kernels ship
# CONFIG_SERIAL_8250=m and a healthy live session often cannot get
# the readiness marker onto the serial console. What it cannot distinguish is a
# healthy session from a dracut emergency shell: that renders text too, so
# the framebuffer is "sane" and the run passes.
#
# That is not hypothetical. marlin:kde-cachyos sat in `Dracut Emergency
# Shell` after `/run/tacklebox-live-done does not exist` / `Could not boot`,
# and this script still exited 0. A gate that green-lights an ISO in an
# emergency shell is worse than no gate, especially as the input to a LUKS
# matrix where every cell would inherit the same false pass.
#
# So: absence of the marker stays recoverable, but *evidence of failure* does
# not. These signatures are unambiguous — no healthy boot prints them.
boot_failed_on_serial() {
	[[ -f "$SERIAL_LOG" ]] || return 1
	local sig
	for sig in \
		"Entering emergency mode" \
		"Dracut Emergency Shell" \
		"Warning: Could not boot" \
		"Kernel panic" \
		"You are in emergency mode"; do
		if grep -qF "$sig" "$SERIAL_LOG" 2>/dev/null; then
			echo "ERROR: serial log shows a failed boot: ${sig}" >&2
			echo "       refusing to pass on the screenshot fallback." >&2
			return 0
		fi
	done
	return 1
}

# Wait for the live env to print its readiness marker.
wait_for_ready() {
	local deadline=$(($(date +%s) + TIMEOUT))
	local last_size=0
	e2e_phase "Waiting up to ${TIMEOUT}s for readiness marker (${LIVE_MARKER})..."
	while (($(date +%s) < deadline)); do
		if [[ -f "$SERIAL_LOG" ]] && grep -qE -- "$LIVE_MARKER" "$SERIAL_LOG" 2>/dev/null; then
			echo "==> Readiness marker found"
			return 0
		fi
		# Fallback: if SSH is available (dev ISOs), check whether the guest
		# is at least alive and whether tunaos-live-ready.service exists.
		# Use same timeout/pattern as check_ssh but don't block the loop.
		if command -v sshpass &>/dev/null; then
			local ssh_opts="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=3"
			if sshpass -p live ssh $ssh_opts liveuser@127.0.0.1 -p "$SSH_PORT" true 2>/dev/null; then
				echo "    [ssh: guest is alive — checking why marker hasn't fired]"
				sshpass -p live ssh $ssh_opts liveuser@127.0.0.1 -p "$SSH_PORT" \
					"systemctl status tunaos-live-ready.service 2>&1 || true; echo '---'; systemctl is-active graphical.target 2>&1 || true" \
					>>"$SERIAL_LOG" 2>/dev/null || true
				# Also try grepping serial log for an install-checks result as
				# a backup readiness signal — it means the system is well past
				# boot and the marker just didn't fire.
				if [[ -f "$SERIAL_LOG" ]] && grep -q "TUNAOS_INSTALL_CHECKS_RESULT" "$SERIAL_LOG" 2>/dev/null; then
					echo "==> Readiness assumed from TUNAOS_INSTALL_CHECKS_RESULT (marker service missing/failed)"
					return 0
				fi
			fi
		fi
		# Periodic progress: print serial-log size growth so a CI viewer
		# knows the VM is making forward progress vs. hung.
		local now_size=0
		[[ -f "$SERIAL_LOG" ]] && now_size=$(stat -c%s "$SERIAL_LOG" 2>/dev/null || echo 0)
		if [[ "$now_size" -ne "$last_size" ]]; then
			echo "    [serial: ${now_size} bytes]"
			last_size="$now_size"
		fi
		sleep 5
	done
	echo "ERROR: readiness marker not seen within ${TIMEOUT}s" >&2
	echo "--- last 50 lines of serial log ---" >&2
	tail -50 "$SERIAL_LOG" 2>/dev/null >&2 || true
	# Last-resort diagnostic: try SSH to see if guest is alive but marker-less.
	if command -v sshpass &>/dev/null; then
		echo "--- SSH diagnostic (last resort) ---" >&2
		local ssh_opts="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=5"
		sshpass -p live ssh $ssh_opts liveuser@127.0.0.1 -p "$SSH_PORT" \
			"echo 'guest uptime:'; uptime; echo '--- systemd state:'; systemctl list-units --state=failed 2>&1 || true; echo '--- tunaos-live-ready:'; systemctl status tunaos-live-ready.service 2>&1 || true; echo '--- graphical.target:'; systemctl status graphical.target 2>&1 || true" \
			2>&1 >&2 || echo "SSH unreachable" >&2
	fi
	return 2
}

# Probe the vsock listener as root with the SMBIOS-provisioned key. On
# success the transport is switched (and sticks) for everything downstream.
check_ssh_vsock() {
	local err
	err=$(mktemp)
	if ssh -i "$VSOCK_SSH_KEY" -o IdentitiesOnly=yes -o BatchMode=yes \
		-o "ProxyCommand=socat - VSOCK-CONNECT:${VSOCK_CID}:22" \
		"${E2E_SSH_OPTS[@]}" root@e2e-vsock true 2>"$err"; then
		rm -f "$err"
		if [[ "$SSH_TRANSPORT" != "vsock" ]]; then
			echo "==> no TCP sshd on guest; switching to root over AF_VSOCK (systemd-ssh-generator image — tacklebox#178)"
			use_vsock_transport
		fi
		echo "==> SSH OK (vsock cid=${VSOCK_CID})"
		return 0
	fi
	VSOCK_WHY=$(tr -d '\r' <"$err" | grep -v '^Warning: Permanently added' | tr '\n' ' ' | sed 's/  */ /g') || true
	rm -f "$err"
	return 5
}

# Verify SSH connectivity and pick the transport. The tcp path needs an ISO
# built with ENABLE_SSHD=1 (tunaOS live media); generic images without a TCP
# sshd fall back to vsock — see the Guest SSH transport section.
check_ssh() {
	if [[ "$SSH_TRANSPORT" == "vsock" ]]; then
		check_ssh_vsock
		return $?
	fi
	if ! command -v sshpass &>/dev/null; then
		echo "ERROR: sshpass required for --ssh-only; install it" >&2
		return 77
	fi
	local err
	err=$(mktemp)
	if sshpass -p live ssh "${E2E_SSH_OPTS[@]}" liveuser@127.0.0.1 -p "$SSH_PORT" true 2>"$err"; then
		rm -f "$err"
		echo "==> SSH OK"
		return 0
	fi
	# tcp failed. Before reporting, try the vsock fallback: a guest whose
	# only listeners are systemd-ssh-generator's resets every hostfwd
	# connection, and without this the loop above just replays that failure
	# to timeout. Success here flips the transport for the whole run.
	if [[ ${#VSOCK_ARGS[@]} -gt 0 ]] && check_ssh_vsock; then
		rm -f "$err"
		return 0
	fi
	# Say WHY. This used to be `2>/dev/null` with a bare "SSH check failed",
	# repeated up to 30 times — 30 identical lines carrying no more
	# information than one, and none of it the reason.
	#
	# The distinction the discarded stderr carries is the whole diagnosis:
	#   Connection refused   -> nothing listening: port-forward or sshd down
	#   Connection reset     -> sshd is there and rejected the connection
	#   Permission denied    -> reached sshd, auth failed (user/password)
	#   Operation timed out  -> the guest is wedged, not the daemon
	#
	# Measured need: grouper LUKS cells fail here while the guest serial shows
	# "Started ssh.service - OpenBSD Secure Shell server" and the host keys
	# generated (run 30692913767). The daemon is UP and we still cannot say
	# what the client saw, so the same wall has now been hit three times and
	# three separate hypotheses were proposed against zero client-side
	# evidence.
	#
	# The filter can legitimately match nothing (empty stderr, or nothing but
	# the known-hosts warning), and under `pipefail` that grep exits 1. Keep
	# the status off the caller's path with `|| true`, and never emit the bare
	# "SSH check failed:" this whole change exists to eliminate.
	local why=""
	why=$(tr -d '\r' <"$err" | grep -v '^Warning: Permanently added' | tr '\n' ' ' | sed 's/  */ /g') || true
	[[ -n "${why// /}" ]] || why="(no ssh stderr beyond the known-hosts warning)"
	# Both transports were tried; report both reasons or the diagnosis is
	# half-blind (the tcp reset is expected on generic images — the vsock
	# line is the one that says what actually went wrong there).
	if [[ ${#VSOCK_ARGS[@]} -gt 0 && -n "${VSOCK_WHY// /}" ]]; then
		why="tcp: ${why} | vsock: ${VSOCK_WHY}"
	fi
	echo "ERROR: SSH check failed: $why" >&2
	rm -f "$err"
	return 5
}

# A gate that DID NOT RUN is not a gate that found problems, and only one of
# those two is tolerable in non-strict mode.
#
# e2e-installer-gui-checks.sh resolved its assertion helpers to a path the
# guest does not have, so `source` failed, `check` was never defined, and
# every assertion evaporated into command-not-found on stderr. The script
# exited 127 -- bash for command-not-found -- and this harness printed
#
#   ::warning::installer GUI checks reported 127 failure(s) for gnome
#
# as a WARNING, in a mode that tolerates warnings. So the compositor and
# installer-frontend assertions have never once executed, on any flavor, in
# any smoke run, and the workflow stayed green through it (run 32681262659).
#
# The discriminator is the TAP summary. print_summary is the only thing that
# emits `# Results:`, and it is the last statement of every check script, so
# its ABSENCE means the script did not reach the end -- whatever the exit
# code says. Missing summary is a hard failure in every mode; E2E_*_STRICT
# governs failed assertions, not an absent gate.
checks_ran() {
	local output="$1" rc="$2" label="$3"
	if [[ "$output" == *"# Results:"* ]]; then
		return 0
	fi
	echo "ERROR: ${label} checks did not run to completion (exit ${rc}); no TAP summary was emitted." >&2
	echo "  This is NOT a count of failed assertions -- the script did not finish," >&2
	echo "  so nothing it claims to verify was verified. Strict mode does not apply." >&2
	if [[ "$output" == *"Bail out!"* ]]; then
		echo "$output" | grep "Bail out!" | sed "s/^/  /" >&2
	fi
	return 1
}

# Upload and run the TAP-style live-image smoke checks (assertions adapted
# from frostyard/snosi's tiered on-VM test scripts) over SSH. Non-fatal by
# default — the TAP output is CI evidence; set E2E_SMOKE_STRICT=1 to turn
# any failed assertion into a hard failure once the checks have proven
# stable across the matrix.
run_smoke_checks() {
	local script_dir
	script_dir="$(dirname "${BASH_SOURCE[0]}")"
	# Transport-aware guest access (keepalive rationale on E2E_SSH_OPTS;
	# transport selection in the Guest SSH transport section).
	local ssh_cmd=("${GUEST_SSH[@]}")
	local scp_cmd=("${GUEST_SCP[@]}")

	"${scp_cmd[@]}" "${script_dir}/lib/e2e-assert.sh" "${GUEST_SCP_DEST}:${GUEST_HOME}/e2e-assert.sh"
	"${scp_cmd[@]}" "${script_dir}/e2e-smoke-checks.sh" "${GUEST_SCP_DEST}:${GUEST_HOME}/e2e-smoke-checks.sh"

	local smoke_output smoke_rc=0
	smoke_output=$("${ssh_cmd[@]}" "TEST_LIB_DIR=${GUEST_HOME} bash ${GUEST_HOME}/e2e-smoke-checks.sh" 2>&1) || smoke_rc=$?
	echo "$smoke_output" | tee -a "${SERIAL_LOG}"
	checks_ran "$smoke_output" "$smoke_rc" "live-image smoke" || return 1
	if [[ "$smoke_rc" -ne 0 ]]; then
		echo "::warning::live-image smoke checks reported ${smoke_rc} failure(s)"
		if [[ "${E2E_SMOKE_STRICT:-0}" -eq 1 ]]; then
			echo "ERROR: E2E_SMOKE_STRICT=1 and smoke checks failed" >&2
			return 1
		fi
	fi
	return 0
}

# Upload and run the TAP-style installer GUI verification checks (tunaOS#678).
# Runs the per-flavor compositor + installer-frontend + readiness-stamp
# assertions inside the live guest, same TAP format as the smoke checks.
# Non-fatal by default; set E2E_INSTALLER_GUI_STRICT=1 to make any failed
# assertion a hard failure.
run_installer_gui_checks() {
	local script_dir
	script_dir="$(dirname "${BASH_SOURCE[0]}")"
	local ssh_cmd=("${GUEST_SSH[@]}")
	local scp_cmd=("${GUEST_SCP[@]}")

	"${scp_cmd[@]}" "${script_dir}/lib/e2e-assert.sh" "${GUEST_SCP_DEST}:${GUEST_HOME}/e2e-assert.sh"
	"${scp_cmd[@]}" "${script_dir}/e2e-installer-gui-checks.sh" "${GUEST_SCP_DEST}:${GUEST_HOME}/e2e-installer-gui-checks.sh"

	local gui_output gui_rc=0
	gui_output=$("${ssh_cmd[@]}" "FLAVOR=${FLAVOR:-gnome} TEST_LIB_DIR=${GUEST_HOME} bash ${GUEST_HOME}/e2e-installer-gui-checks.sh" 2>&1) || gui_rc=$?
	echo "$gui_output" | tee -a "${SERIAL_LOG}"
	checks_ran "$gui_output" "$gui_rc" "installer GUI" || return 1
	if [[ "$gui_rc" -ne 0 ]]; then
		echo "::warning::installer GUI checks reported ${gui_rc} failure(s) for ${FLAVOR:-gnome}"
		if [[ "${E2E_INSTALLER_GUI_STRICT:-0}" -eq 1 ]]; then
			echo "ERROR: E2E_INSTALLER_GUI_STRICT=1 and installer GUI checks failed" >&2
			return 1
		fi
	fi
	return 0
}

# Type at the QEMU monitor: one HMP command, no reply needed. socat when
# present, else python3's socket module (as luks-first-boot.py does), so the
# harness-owned system_powerdown on the LUKS path is not silently skipped
# on a host without socat.
monitor_cmd() {
	[[ -S "$MONITOR_SOCK" ]] || return 1
	if command -v socat &>/dev/null; then
		echo "$1" | socat - "UNIX-CONNECT:${MONITOR_SOCK}" >/dev/null 2>&1 || return 1
		return 0
	fi
	command -v python3 &>/dev/null || return 1
	python3 - "$MONITOR_SOCK" "$1" >/dev/null 2>&1 <<'PY' || return 1
import socket, sys
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.settimeout(5)
s.connect(sys.argv[1])
s.sendall(sys.argv[2].encode() + b"\n")
s.close()
PY
}

# Type a string as hardware key events. Compositor-agnostic: a greeter cannot
# be driven over the serial console (it is graphical) and the installed system
# has no automation agent, so sendkey is the only way in. Mapping copied from
# projectbluefin/utah's luks-e2e.sh send_keys, which drives GDM the same way.
send_text() {
	set +x 2>/dev/null || true
	local text="$1" ch key i
	for ((i = 0; i < ${#text}; i++)); do
		ch="${text:i:1}"
		case "$ch" in
		[a-z0-9]) key="$ch" ;;
		[A-Z]) key="shift-$(printf '%s' "$ch" | tr '[:upper:]' '[:lower:]')" ;;
		"-") key="minus" ;;
		"_") key="shift-minus" ;;
		".") key="dot" ;;
		" ") key="spc" ;;
		*)
			echo "ERROR: unsupported secret-entry key; input aborted" >&2
			return 1
			;;
		esac
		monitor_cmd "sendkey ${key}" || return 1
		sleep 0.05
	done
	return 0
}

# Log in at the INSTALLED system's greeter and prove a real session starts.
#
# The installed-desktop screenshot proves something rendered; it cannot tell a
# drawn greeter from a running desktop, and that comment says so. The
# discriminator the live path uses — `pgrep -x <compositor>` over SSH — was
# unavailable here only because the recipe created no account. It does now, so:
#
#   1. reach sshd on the installed system as that account,
#   2. assert its display manager is active,
#   3. type the password at the greeter (Enter first: GDM offers the single
#      account already selected and Enter opens its password field; SDDM,
#      lightdm and cosmic-greeter focus the field already, where a leading
#      Enter is harmless),
#   4. wait for THIS desktop's compositor to be running as that user,
#   5. photograph the session.
#
# Advisory unless TUNAOS_E2E_REQUIRE_SESSION=1: an installed system whose sshd
# is not enabled (any non-dev image) cannot answer step 1 at all, and reporting
# that as a product failure would be wrong.
run_installed_session_login() {
	set +x 2>/dev/null || true
	local user="$E2E_INSTALL_USER" pass="$E2E_INSTALL_PASSWORD"
	local ssh_installed=(env SSHPASS="$pass" sshpass -e ssh
		-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null
		-o ConnectTimeout=10 -o LogLevel=ERROR
		-p "$SSH_PORT" "${user}@127.0.0.1")
	if [[ "${TUNAOS_E2E_VISUAL_JOURNEY:-0}" -eq 1 ]]; then
		local adapter=(python3 "${SCRIPT_DIR}/install-checkpoints.py" "$OUTPUT_DIR"
			--variant "$VARIANT" --flavor "$FLAVOR")
		# The post-unlock pre-auth observation already retained the first frame.
		monitor_cmd "sendkey ret" || return 9
		# Empty password field only: this last pre-secret capture establishes
		# actual field readiness instead of sleeping a guessed number of seconds.
		"${adapter[@]}" --journey-stage password-ready || return 9
		: >"${OUTPUT_DIR}/.visual-secret-entry-active"
		send_text "$pass" || return 9
		monitor_cmd "sendkey ret" || return 9
		# Only the adapter's proven, unlocked active graphical session may clear
		# the capture guard. Timeout/abort keeps it armed and takes no screenshot.
		"${adapter[@]}" --journey-stage session || return 9
		return 0
	fi

	if ! command -v sshpass &>/dev/null; then
		echo "==> installed-session: sshpass not installed — cannot prove the login"
		record_luks_evidence "TUNAOS_LUKS_E2E_INSTALLED_SESSION result=unavailable reason=no-sshpass"
		[[ "${TUNAOS_E2E_REQUIRE_SESSION:-0}" -eq 1 ]] && return 10
		return 0
	fi

	echo "==> installed-session: waiting for sshd as ${user}..."
	# 60s, not the 150s the compositor wait below gets: sshd on the installed
	# system is either enabled in the image or it is not, and the "not"
	# case (any non-dev image) must not cost two and a half minutes per cell.
	local reachable=0 i
	for i in $(seq 1 20); do
		if "${ssh_installed[@]}" true 2>/dev/null; then
			reachable=1
			break
		fi
		sleep 3
	done
	if [[ "$reachable" -ne 1 ]]; then
		echo "::warning::installed system did not accept SSH as ${user} — cannot prove a session started"
		record_luks_evidence "TUNAOS_LUKS_E2E_INSTALLED_SESSION result=unavailable reason=no-ssh"
		[[ "${TUNAOS_E2E_REQUIRE_SESSION:-0}" -eq 1 ]] && return 10
		return 0
	fi

	local dm
	dm=$("${ssh_installed[@]}" "systemctl is-active display-manager.service" 2>/dev/null || true)
	echo "==> installed-session: display-manager.service is ${dm:-unknown}"

	echo "==> installed-session: typing the password at the greeter..."
	# No screenshot/recorder may observe secret entry. The guard is cleared
	# only after a real compositor is observed as this user; a failed login
	# keeps it armed rather than photographing passphrase bullets.
	: >"${OUTPUT_DIR}/.visual-secret-entry-active"
	monitor_cmd "sendkey ret" || true
	sleep 3
	send_text "$pass" || true
	monitor_cmd "sendkey ret" || true

	# The compositor this flavor's session must run, same mapping as
	# scripts/e2e-installer-gui-checks.sh — a generic "any compositor" check
	# would accept the greeter's own.
	local comps
	case "$(printf '%s' "${FLAVOR:-gnome}" | cut -d- -f1)" in
	kde) comps="kwin_wayland plasmashell" ;;
	cosmic) comps="cosmic-comp" ;;
	niri) comps="niri" ;;
	xfce) comps="xfwl4 labwc wayfire xfwm4" ;;
	*) comps="gnome-shell" ;;
	esac

	local found=""
	for i in $(seq 1 36); do
		for c in $comps; do
			if "${ssh_installed[@]}" "pgrep -u ${user} -x ${c} >/dev/null" 2>/dev/null; then
				found="$c"
				break 2
			fi
		done
		sleep 5
	done

	if [[ -z "$found" ]]; then
		echo "::warning::no session compositor (${comps}) running as ${user} after greeter login"
		"${ssh_installed[@]}" "loginctl list-sessions --no-legend" 2>/dev/null || true
		record_luks_evidence "TUNAOS_LUKS_E2E_INSTALLED_SESSION result=fail dm=${dm:-unknown}"
		[[ "${TUNAOS_E2E_REQUIRE_SESSION:-0}" -eq 1 ]] && return 10
		return 0
	fi
	# A running session is the first post-secret surface safe to capture.
	rm -f "${OUTPUT_DIR}/.visual-secret-entry-active"
	screenshot "installed-session" || true
	echo "==> installed-session: ${found} is running as ${user}"
	record_luks_evidence "TUNAOS_LUKS_E2E_INSTALLED_SESSION result=pass compositor=${found} dm=${dm:-unknown}"
	return 0
}

# Print the guest's own diagnostics dump out of the serial log.
#
# tunaos-live-debug.service (dev/E2E ISOs only) writes fenced sections to the
# console — the display manager's journal, sshd's, the failed units, the
# autologin config — precisely because the interesting live-session failures
# leave no other trace: marlin:kde reaches its readiness marker with
# graphical.target inactive and a framebuffer measuring exactly 0, and both
# ways into that guest are shut (sshd resets every connection; the serial
# chardev is a write-only file). Reading the sections back out of the serial
# log is what turns that from "it was blank" into a cause.
dump_live_debug_sections() {
	local log
	for log in "${SERIAL_LOG}" "${OUTPUT_DIR}/live-serial.log"; do
		[[ -s "$log" ]] || continue
		grep -q "TUNAOS_LIVE_DEBUG_START" "$log" || continue
		echo "==> Guest diagnostics from $(basename "$log"):"
		sed -n '/TUNAOS_LIVE_DEBUG_START/,/TUNAOS_LIVE_DEBUG_DONE/p' "$log" |
			sed 's/^/    /'
		return 0
	done
	echo "==> No guest diagnostics in the serial log (tunaos-live-debug runs on dev ISOs only)"
	return 0
}

# OCR-assert the frames this run captured against the pipeline checkpoint
# contract (tests/install-pipeline-screens.yaml) — see
# scripts/install-checkpoints.py for what each assertion means.
#
# Every screenshot this harness takes was, until now, evidence only a human
# could read: the run uploads a PNG and nothing checks what is in it. The
# failures that matters most here all photograph cleanly — a compositor that
# never started, a black screen behind a running installer, an installed disk
# sitting in an emergency shell or still at a passphrase prompt — so the
# serial-marker gates above can pass on an image whose screen is wrong.
#
# Advisory by default, for the same reason the GUI checks are: OCR of a
# framebuffer is noisy, and a keyword contract wants a few real runs behind it
# before it can fail a build. E2E_CHECKPOINT_STRICT=1 makes it a gate (exit 9).
run_checkpoint_asserts() {
	local script_dir
	script_dir="$(dirname "${BASH_SOURCE[0]}")"
	local py="${script_dir}/install-checkpoints.py"
	[[ -f "$py" ]] || return 0

	local args=(--flavor "${FLAVOR:-gnome}" --variant "${VARIANT:-}")
	[[ "${TUNAOS_E2E_VISUAL_JOURNEY:-0}" -eq 1 ]] && args+=(--visual-journey)
	[[ "${TUNAOS_CHECKPOINT_NO_GPU:-0}" -eq 1 ]] && args+=(--no-gpu)
	# The live phase is the only one a boot-only run can satisfy; asserting
	# the installed phases there would report a missing 30-installed frame as
	# a failure of a run that never claimed to install anything.
	case "$MODE" in
	ready | ssh | app-launch) args+=(--phase live) ;;
	esac

	local out rc=0
	out=$(python3 "$py" "$OUTPUT_DIR" "${args[@]}" 2>&1) || rc=$?

	# Re-capture and re-check while the desktop is still settling.
	#
	# wait_for_paint stops at "something drew", and on KDE the first thing
	# that draws is the Plasma splash — MEASURED on a fixed marlin:kde dev
	# ISO: splash at stddev 0.0448, the installer's welcome page at 0.0909 a
	# short while later. Judging the stage on the splash frame reports "the
	# installer is not on screen" about a session that is simply mid-start,
	# and a gate that cries wolf on every KDE run is a gate someone will turn
	# off. Bounded, and only on the live-only modes: the install modes have
	# already driven the session by the time they check.
	# 240s: MEASURED lower bound only. On this workstation a fixed marlin:kde
	# ISO was still showing the Plasma splash after a full 90s of settling,
	# and the installer was on screen when the guest was looked at again
	# later — so 90 was demonstrably too short and the true figure is
	# somewhere above it. KDE composites through llvmpipe here, so a CI runner
	# will not be faster. The loop exits the moment the contract passes, so
	# this budget costs nothing on a session that comes up promptly and only
	# spends time on the runs that would otherwise report a false failure.
	local settle="${TBOX_E2E_CHECKPOINT_SETTLE:-240}"
	case "$MODE" in
	ready | ssh)
		local waited=0 label="10-ready"
		[[ "$MODE" == "ssh" ]] && label="20-ssh"
		while [[ "$rc" -ne 0 && "$waited" -lt "$settle" ]]; do
			sleep 15
			waited=$((waited + 15))
			screenshot "$label" || true
			rc=0
			out=$(python3 "$py" "$OUTPUT_DIR" "${args[@]}" 2>&1) || rc=$?
		done
		[[ "$waited" -gt 0 ]] &&
			echo "==> screen checkpoints settled after ${waited}s"
		;;
	esac
	echo "$out" | tee -a "${SERIAL_LOG}"

	# 77 is "tesseract or PyYAML is missing" — a fact about the host, not
	# about the image. Never let it colour the verdict.
	if [[ "$rc" -eq 77 ]]; then
		[[ "${TUNAOS_E2E_VISUAL_JOURNEY:-0}" -eq 1 ]] && return 9
		echo "::warning::screen checkpoints skipped — missing dependency (see above)"
		return 0
	fi
	if [[ "$rc" -ne 0 ]]; then
		echo "::warning::screen checkpoints reported ${rc} failure(s) for ${VARIANT:-?}:${FLAVOR:-gnome}"
		# A failed screen checkpoint is the case the dev ISO's own
		# diagnostics dump exists for (live-iso/common/src/customize-live.sh,
		# tunaos-live-debug.service). It lands in the serial log; surface it
		# in the job log too, because the whole point is to explain a wrong
		# screen without anyone downloading an artifact or booting a guest.
		dump_live_debug_sections
		if [[ "${E2E_CHECKPOINT_STRICT:-0}" -eq 1 ]]; then
			echo "ERROR: E2E_CHECKPOINT_STRICT=1 and screen checkpoints failed" >&2
			return 9
		fi
	fi
	return 0
}

# Harvest the installed-system TAP checks from the serial console. The
# installed system has no SSH user, so the snosi-derived assertions are baked
# into the image (build_scripts/checks/e2e-runtime-checks.sh, run by
# tunaos-e2e-runtime-checks.service when the boot has the tunaos.e2e
# credential, E2E_CREDENTIAL_ARGS) and emit grep-able markers on ttyS0:
# TUNAOS_INSTALL_CHECKS_BEGIN ... TUNAOS_INSTALL_CHECKS_RESULT pass=N fail=M.
# The checks unit starts right after the contract marker, so wait
# briefly for the RESULT line; images built before the checks existed emit
# nothing — tolerate that so old tags can still be gated/promoted. An image
# that has the unit says so on its contract marker (e2e_checks=installed); for
# it a missing RESULT line means the credential did not reach the guest, and
# that fails the run rather than skipping the checks (tunaOS#5193).
harvest_install_checks() {
	local deadline=$(($(date +%s) + ${INSTALL_CHECKS_WAIT:-90})) found=0
	while true; do
		if grep -q "TUNAOS_INSTALL_CHECKS_RESULT" "$SERIAL_LOG" 2>/dev/null; then
			found=1
			break
		fi
		(($(date +%s) < deadline)) || break
		sleep 3
	done
	if [[ "$found" -ne 1 ]]; then
		if grep -qE "TUNAOS_DESKTOP_CONTRACT_OK .*e2e_checks=installed" "$SERIAL_LOG" 2>/dev/null; then
			echo "ERROR: the image has tunaos-e2e-runtime-checks.service (e2e_checks=installed), but no TUNAOS_INSTALL_CHECKS_RESULT reached the serial console." >&2
			echo "ERROR: the guest did not get the tunaos.e2e credential (E2E_CREDENTIAL_ARGS), or the checks unit did not finish." >&2
			return 1
		fi
		echo "==> No installed-system TAP checks on serial (image predates e2e-runtime-checks) — skipping"
		return 0
	fi
	echo "==> Installed-system TAP checks (from serial console):"
	sed -n '/TUNAOS_INSTALL_CHECKS_BEGIN/,/TUNAOS_INSTALL_CHECKS_RESULT/p' "$SERIAL_LOG" | tr -d '\r'
	local fail
	fail=$(grep -o "TUNAOS_INSTALL_CHECKS_RESULT pass=[0-9]* fail=[0-9]*" "$SERIAL_LOG" | tail -1 | grep -o "fail=[0-9]*" | cut -d= -f2)
	if [[ -n "$fail" && "$fail" -gt 0 ]]; then
		echo "::warning::installed-system checks reported ${fail} failure(s)"
		if [[ "${E2E_SMOKE_STRICT:-0}" -eq 1 ]]; then
			echo "ERROR: E2E_SMOKE_STRICT=1 and installed-system checks failed" >&2
			return 1
		fi
	fi
	return 0
}

# ── Guest heartbeat, on the console rather than over ssh ─────────────────
# The install is the one phase where the guest can stop answering while
# QEMU stays up, and `Timeout, server 127.0.0.1 not responding.` on its
# own does not say why: a wedged guest and a live guest whose sshd
# stalled under I/O look identical from the host. Everything else we log
# comes back over the same ssh channel that just died, so it stops
# exactly when the interesting part starts.
#
# This writes to /dev/console (i.e. the serial log) from a process
# setsid'd out of the ssh session, so it keeps reporting after that
# channel is gone. The last line before the silence is the diagnosis:
# memavail collapsing means the guest is out of RAM (raise --memory),
# memavail AND swapfree both collapsing means it is genuinely out of
# memory rather than merely short of it (run 30730744132 killed podman
# that way), target_free collapsing means the disk is, and one that keeps
# ticking through the timeout means the guest was alive all along and
# only sshd stalled.
start_guest_heartbeat() {
	local HB_LOCAL="${OUTPUT_DIR}/e2e-heartbeat.sh"
	cat >"$HB_LOCAL" <<-'HBEOF'
		#!/bin/sh
		while :; do
			printf 'TUNAOS_E2E_HEARTBEAT memavail_kb=%s swapfree_kb=%s dirty_kb=%s writeback_kb=%s target_free_kb=%s load=%s\n' \
				"$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)" \
				"$(awk '/^SwapFree:/{print $2}' /proc/meminfo)" \
				"$(awk '/^Dirty:/{print $2}' /proc/meminfo)" \
				"$(awk '/^Writeback:/{print $2}' /proc/meminfo)" \
				"$(df -Pk /mnt/fisherman-target 2>/dev/null | awk 'NR==2{print $4}')" \
				"$(cut -d' ' -f1-3 /proc/loadavg)" >/dev/console 2>/dev/null
			sleep 15
		done
	HBEOF
	if "${GUEST_SCP[@]}" "$HB_LOCAL" "${GUEST_SCP_DEST}:${GUEST_HOME}/e2e-heartbeat.sh"; then
		"${GUEST_SSH[@]}" "sudo install -m0755 ${GUEST_HOME}/e2e-heartbeat.sh /usr/local/bin/tunaos-e2e-heartbeat && \
			sudo setsid --fork /usr/local/bin/tunaos-e2e-heartbeat </dev/null >/dev/null 2>&1" ||
			echo "WARN: guest heartbeat did not start (continuing)"
	else
		echo "WARN: guest heartbeat could not be uploaded (continuing)"
	fi
}

# E2E-only kargs on the installed system's BLS entries (the live env can
# still mount the unencrypted ESP/boot). systemd.journald.forward_to_console=1
# puts a failed unit's actual error on the serial log when a dead system bus
# takes down logind and NetworkManager too, leaving no SSH route for journal
# collection. The installed boot keeps its normal `rhgb quiet` command line:
# the LUKS gate observes the passphrase prompt on the framebuffer, not by
# suppressing Plymouth and reading a text prompt on serial (tunaOS#4090).
# The function also dumps the ESP: whether the install produced a
# *bootable* disk is only knowable from the ESP, and the ESP is gone the
# moment this VM powers off. sailfin (composefs + systemd-boot) gets no
# NVRAM entry — bootctl refuses to touch efivars from inside the install
# container — so the firmware can only find it via the removable fallback
# \EFI\BOOT\BOOTX64.EFI (or BOOTAA64.EFI on ARM); when that file is missing
# the disk is unbootable
# no matter what the boot order says, and from the serial log alone the
# failure looks identical to a boot-order bug.
append_installed_serial_kargs() {
	echo "==> Appending E2E journal kargs to installed BLS entries (Plymouth and console unchanged)..."
	"${GUEST_SSH[@]}" 'sudo bash -s' <<-'BLSEOF' 2>&1 | tee -a "$SERIAL_LOG" || echo "WARN: BLS karg append failed (continuing)"
		for p in /dev/vda1 /dev/vda2 /dev/vda3; do
			[ -b "$p" ] || continue
			mkdir -p /mnt/tbx-bls
			mount "$p" /mnt/tbx-bls 2>/dev/null || continue
			found=0
			for f in /mnt/tbx-bls/loader/entries/*.conf /mnt/tbx-bls/boot/loader/entries/*.conf; do
				[ -f "$f" ] || continue
				# The LUKS gate must qualify the boot the user gets. Do not add
				# console=ttyS0, rd.plymouth=0 or plymouth.enable=0: they replace
				# the graphical passphrase prompt with serial text.
				for karg in \
					tunaos.countme=0 \
					systemd.journald.forward_to_console=1; do
					grep -Fqw -- "$karg" "$f" || sed -i "s|^options .*|& $karg|" "$f"
				done
				echo "kargs ensured: $f"
				found=1
			done
			if [ "$found" = 1 ]; then
				echo "--- ESP contents ($p) ---"
				find /mnt/tbx-bls -maxdepth 3 2>/dev/null | sort || ls -lR /mnt/tbx-bls || true
				fallback_efi="BOOTX64.EFI"
				[[ "$(uname -m)" == "aarch64" ]] && fallback_efi="BOOTAA64.EFI"
				if [ -f "/mnt/tbx-bls/EFI/BOOT/${fallback_efi}" ]; then
					echo "esp: removable fallback present (EFI/BOOT/${fallback_efi})"
				else
					echo "WARN: esp has NO EFI/BOOT/${fallback_efi}; firmware has no fallback to boot"
				fi
			fi
			umount /mnt/tbx-bls
			[ "$found" = 1 ] && break
		done
	BLSEOF
}

# Wait up to $2 seconds for pid $1 to leave the process table. 0 = it is gone.
wait_pid_gone() {
	local pid="$1" secs="$2" i
	for ((i = 0; i < secs; i++)); do
		kill -0 "$pid" 2>/dev/null || return 0
		sleep 1
	done
	! kill -0 "$pid" 2>/dev/null
}

# Shut the guest down and do not return while its QEMU is still alive.
#
# Both callers launch the installed-disk boot immediately afterwards, reusing
# $QEMU_PIDFILE — and QEMU holds an exclusive lock on that file for its entire
# life. So a guest that overstays its poweroff does not merely delay the next
# boot, it makes it impossible:
#
#   qemu-system-x86_64: cannot create PID file: Cannot lock pid file:
#   Resource temporarily unavailable
#
# which under `set -e` ends the cell right there, minutes after the install it
# was testing had already reported "Installation complete!" (run 31140233496,
# albacore:cosmic). The generic path has a second stake in this: swtpm only
# exits when its QEMU disconnects, and the TPM gate below restarts it.
#
# A guest can overstay for reasons that have nothing to do with the install.
# In that run fisherman had just logged `cryptsetup luksClose: Device
# fisherman-root is still in use`, and a busy dm device is exactly what
# systemd-shutdown spends its shutdown retrying — on top of systemd's own 90s
# DefaultTimeoutStopSec, which the previous 70s window could not outlast.
# Hence: wait long enough for a slow-but-healthy shutdown, then stop asking.
POWEROFF_WAIT_SECS="${TUNAOS_E2E_POWEROFF_WAIT:-180}"

poweroff_and_wait_vm() {
	if ! "${GUEST_SSH[@]}" "sudo systemctl poweroff" 2>/dev/null; then
		# Not fatal: the guest may be going down already (sshd dies mid-command
		# often enough), and ACPI below is a second way in. But it changes what
		# a long wait MEANS, so it must not be silent.
		echo "==> note: 'systemctl poweroff' over ssh did not return cleanly" >&2
	fi
	sleep 10
	[[ -f "$QEMU_PIDFILE" ]] || return 0
	local pid
	pid=$(cat "$QEMU_PIDFILE" 2>/dev/null || true)
	[[ -n "$pid" ]] || return 0
	kill -0 "$pid" 2>/dev/null || return 0

	e2e_phase "Waiting for VM to shut down..."
	wait_pid_gone "$pid" "$POWEROFF_WAIT_SECS" && return 0

	# The install is finished by here — fisherman/bootc have unmounted, frozen
	# and flushed the target filesystem — so ending the guest ourselves costs
	# nothing the following boot needs. The ladder still gives it two chances
	# to end itself first, and only escalates when it will not.
	echo "==> VM did not power off within ${POWEROFF_WAIT_SECS}s; forcing it down" >&2
	if [[ -S "$MONITOR_SOCK" ]] && command -v socat &>/dev/null; then
		echo "system_powerdown" | socat - "UNIX-CONNECT:${MONITOR_SOCK}" 2>/dev/null || true
		wait_pid_gone "$pid" 20 && return 0
	fi
	kill -TERM "$pid" 2>/dev/null || true
	if ! wait_pid_gone "$pid" 10; then
		kill -KILL "$pid" 2>/dev/null || true
		wait_pid_gone "$pid" 5 || true
	fi
	if kill -0 "$pid" 2>/dev/null; then
		echo "ERROR: QEMU pid ${pid} survived SIGKILL; the installed-disk boot cannot" >&2
		echo "       take the ${QEMU_PIDFILE} lock while it holds it." >&2
		return 6
	fi
	# QEMU unlinks its own pidfile when it exits normally and did not get the
	# chance here. Leaving a dead pid behind would have cleanup_vm signalling
	# whatever recycles the number, and would hide that the next launch is
	# starting from a corpse.
	rm -f "$QEMU_PIDFILE"
}

# Prefix a bare "org/name:tag" image path with the default registry; a ref
# whose first path component contains a dot already names its registry host
# and passes through untouched.
qualify_imgref() {
	local ref="$1"
	if [[ "${ref%%/*}" == *"."* ]]; then
		echo "$ref"
	else
		echo "ghcr.io/${ref}"
	fi
}

# Does the embedded offline store's image index record this exact ref?
#
# Takes the index as text rather than a path because it is read out of the guest
# once, over SSH, and answered on the HOST. The guest side of that is `cat`;
# everything that needs a parser runs here, where jq is a declared dependency.
# The previous form asked the guest for `jq`, and a guest that ships neither jq
# nor podman — guppy, whose Gentoo base emerges skopeo for bootc's
# containers-image-proxy and neither of those two — could not answer either
# probe, so a store holding the image read as empty.
#
# `names`, never `names-history`: containers-storage resolves a ref only while
# it is a current name, and a ref that appears solely in the history was
# retagged away. Answering yes for one would send bootc after an image it
# cannot resolve, which is the same dead end by a different road.
store_records_image() {
	local images_json="$1" ref="$2"
	[[ -n "$images_json" && -n "$ref" ]] || return 1
	if command -v jq >/dev/null 2>&1; then
		jq -e --arg ref "$ref" \
			'.[]? | select(.names != null) | select(.names | index($ref))' \
			>/dev/null 2>&1 <<<"$images_json"
		return
	fi
	# No jq on this host either (a bare local run). Match the `names` arrays
	# textually — `"names":` cannot match `"names-history":`, whose next
	# character is `-` — so a missing jq degrades the probe instead of
	# silently turning it off.
	grep -o '"names":\[[^]]*\]' <<<"$images_json" | grep -Fq "\"${ref}\""
}

# Generic install path for live media built from images that ship no
# fisherman — the reference cells (aurora, bluefin) and any stock bootc
# image (tacklebox#178's ladder). Everything tunaOS-specific is skipped: no
# offline store, no recipe, no first-boot passphrase enrollment. Instead:
#
#   - the image named by TBOX_E2E_IMAGE is pulled from its registry into
#     container storage staged on the scratch disk (the live overlay's
#     upperdir is an 8G tmpfs — a multi-GB store physically cannot land
#     there, #941's lesson from the other direction),
#   - bootc install to-disk --wipe runs from the pulled container — the
#     designed non-live install path — with --block-setup tpm2-luks under
#     --luks, and the serial/plymouth kargs baked via --karg,
#   - the LUKS evidence checks reuse scripts/e2e-luks-checks.sh: unlike
#     fisherman's post-install enrollment model, bootc's tpm2-luks enrolls
#     a systemd-tpm2 token at install time, so both TAP checks apply,
#   - the reboot gate boots the installed disk WITH the same swtpm state
#     and expects the TPM to auto-unlock the root. There is no known
#     passphrase to inject (bootc generates and seals its own), so
#     reaching a login prompt on serial IS the unlock proof: a missing or
#     wrong TPM hangs the boot in the initramfs at the cryptsetup prompt.
run_install_generic() {
	local imgref
	imgref="$(qualify_imgref "$TBOX_E2E_IMAGE")"
	echo "==> Generic bootc install path (no fisherman): ${imgref}"
	record_luks_evidence "TUNAOS_LUKS_E2E_GENERIC_PATH image=${imgref}"

	local ssh_cmd=("${GUEST_SSH[@]}")
	local scp_cmd=("${GUEST_SCP[@]}")
	local script_dir
	script_dir="$(dirname "${BASH_SOURCE[0]}")"

	# Same SLIRP PMTU blackhole as the fisherman path (bug #20 there): clamp
	# the guest MTU before the registry pull, or a large layer hangs forever.
	# shellcheck disable=SC2016  # $(...) must expand on the guest
	"${ssh_cmd[@]}" 'for i in $(ls /sys/class/net | grep -v ^lo$); do sudo ip link set "$i" mtu 1400; done; ip -o link show' || true

	echo "==> Running live-image smoke checks..."
	run_smoke_checks || return 3

	echo "==> Staging container storage on ${SCRATCH_DISK_BYID}..."
	"${ssh_cmd[@]}" "sudo sh -c 'test -b ${SCRATCH_DISK_BYID} && mkfs.ext4 -q -L tbxscratch ${SCRATCH_DISK_BYID} && mkdir -p /var/lib/containers && mount ${SCRATCH_DISK_BYID} /var/lib/containers && df -h /var/lib/containers'" || {
		echo "ERROR: could not stage container storage on the scratch disk" >&2
		return 3
	}

	# Swap too — podman's staging allocates anonymous memory on the order of
	# layer size even with the store itself on a real disk (see SWAP_DISK).
	echo "==> Enabling guest swap on ${SWAP_DISK_BYID}..."
	"${ssh_cmd[@]}" "sudo sh -c 'test -b ${SWAP_DISK_BYID} && mkswap -L tunaos-e2e-swap ${SWAP_DISK_BYID} >/dev/null && swapon ${SWAP_DISK_BYID}' && free -m" ||
		echo "WARN: guest swap not enabled (continuing without it)"

	start_guest_heartbeat

	e2e_phase "Pulling ${imgref} in the guest (bounded 1800s)..."
	if ! timeout 1800 "${ssh_cmd[@]}" "sudo podman pull ${imgref} 2>&1" 2>&1 | tee -a "${SERIAL_LOG}"; then
		echo "ERROR: podman pull failed or timed out" >&2
		return 3
	fi

	local block_setup="" luks_cfg_mount=""
	if [[ "$LUKS" -eq 1 ]]; then
		block_setup="--block-setup tpm2-luks"
		# bootc refuses --block-setup tpm2-luks unless the image's install
		# config opts in: "Block setup Tpm2Luks is not enabled in
		# installation config" (attempt 11, iso-builder run 31125136026 —
		# it wiped /dev/vda and stopped one line later). Stock images ship
		# no such opt-in, and it is install-time POLICY, not image content:
		# stage a config drop-in on the scratch disk and bind-mount it into
		# the installing container instead of mutating the image. "direct"
		# stays in the list so the default path remains enabled too.
		"${ssh_cmd[@]}" "printf '[install]\nblock = [\"direct\", \"tpm2-luks\"]\n' | sudo tee /var/lib/containers/tbox-install-luks.toml >/dev/null" || {
			echo "ERROR: could not stage the bootc install-config drop-in" >&2
			return 3
		}
		luks_cfg_mount="-v /var/lib/containers/tbox-install-luks.toml:/usr/lib/bootc/install/90-tbox-luks.toml:ro"
	fi
	echo "==> Running bootc install to-disk on /dev/vda..."
	# The canonical containerized install (bootc docs): privileged, host pid,
	# /dev and the store bind-mounted. The kargs the passphrase-gate path
	# appends post-install are baked here instead — bootc owns the BLS
	# entries it writes, and --karg is the supported way in.
	#
	# systemd.journald.forward_to_console=1 is what makes a FAILED boot
	# diagnosable at all. collect_disk_boot_diagnostics reaches the guest over
	# SSH, and the failures worth diagnosing are exactly the ones that stop SSH
	# from working: dbus-broker fails, so systemd-logind fails, so sshd cannot
	# open a PAM session, and NetworkManager never comes up either. The gate
	# then records the one line it can:
	#
	#   WARNING: guest SSH unavailable; could not collect boot diagnostics
	#
	# and the evidence for a real boot failure is a screenshot and systemd's
	# terse "[FAILED] Failed to start dbus-broker.service ... See 'systemctl
	# status' for details" — pointing at a command nobody can run, on a guest
	# nobody can reach (yellowfin:gnome and skipjack:gnome, 2026-09-11).
	#
	# The serial console is the one channel that survives, because it needs no
	# service inside the guest. Forwarding the journal to it puts each unit's
	# actual stderr into serial.log, which is already captured and uploaded as
	# evidence whether or not the guest is reachable. SSH collection stays as
	# it is: richer where it works, and this costs nothing when it does.
	# The generic path's auto-unlock gate reads the serial console, so its
	# installed boot keeps the text-prompt kargs. The screen-gated
	# qualification path is for fisherman GUI installs, which use the other
	# branch of run_install.
	local kargs_note="--karg tunaos.countme=0 --karg console=ttyS0,115200n8 --karg rd.plymouth=0 --karg plymouth.enable=0 --karg systemd.journald.forward_to_console=1"
	if ! timeout 1800 "${ssh_cmd[@]}" "sudo podman run --rm --privileged --pid=host \
		-v /var/lib/containers:/var/lib/containers -v /dev:/dev \
		${luks_cfg_mount} \
		--security-opt label=type:unconfined_t \
		${imgref} \
		bootc install to-disk --wipe ${block_setup} \
		${kargs_note} \
		/dev/vda 2>&1" 2>&1 | tee -a "${SERIAL_LOG}"; then
		echo "ERROR: bootc install to-disk failed or timed out" >&2
		return 3
	fi
	"${ssh_cmd[@]}" "sudo pkill -f tunaos-e2e-heartbeat" >/dev/null 2>&1 || true

	if [[ "$LUKS" -eq 1 ]]; then
		"${scp_cmd[@]}" "${script_dir}/lib/e2e-assert.sh" "${GUEST_SCP_DEST}:${GUEST_HOME}/e2e-assert.sh"
		"${scp_cmd[@]}" "${script_dir}/e2e-luks-checks.sh" "${GUEST_SCP_DEST}:${GUEST_HOME}/e2e-luks-checks.sh"
		local luks_check_output
		luks_check_output=$("${ssh_cmd[@]}" "TEST_LIB_DIR=${GUEST_HOME} bash ${GUEST_HOME}/e2e-luks-checks.sh" 2>&1) || true
		echo "$luks_check_output" | tee -a "$LUKS_EVIDENCE_LOG"
		if echo "$luks_check_output" | grep -q "^ok - installed disk has a crypto_LUKS partition"; then
			record_luks_evidence "TUNAOS_LUKS_E2E_ENCRYPTED_DISK_CONFIRMED"
		else
			echo "ERROR: installed disk has no crypto_LUKS partition" >&2
			return 3
		fi
		# bootc enrolls the TPM at install time, so unlike the fisherman
		# path the token's absence here would mean the enrollment failed.
		if echo "$luks_check_output" | grep -q "^ok - LUKS header has a systemd-tpm2 enrollment token"; then
			record_luks_evidence "TUNAOS_LUKS_E2E_TPM_ENROLLMENT_CONFIRMED"
		else
			echo "ERROR: bootc tpm2-luks install has no systemd-tpm2 enrollment token" >&2
			return 3
		fi
	fi

	# The generic path installs bootc directly, not through fisherman's GUI.
	# It is the CI/reference-image lane, and its auto-unlock gate reads the
	# serial console. Keep its serial/text kargs.
	# Best-effort: bootc already baked the kargs; this run is for the ESP
	# evidence dump (and is a no-op on the karg side).
	append_installed_serial_kargs

	echo "==> bootc install complete. Shutting down..."
	poweroff_and_wait_vm

	# Same discipline as the fisherman path: the installed-boot gate must
	# never match live-environment output.
	mv -f "$SERIAL_LOG" "$LIVE_SERIAL_LOG"
	: >"$SERIAL_LOG"

	# ── TPM auto-unlock gate ─────────────────────────────────────────────
	if [[ "$LUKS" -eq 1 ]]; then
		# swtpm exits when its QEMU disconnects; restart it on the SAME
		# state dir so the sealed key still unseals.
		local tpid
		tpid=$(cat "$TPM_PIDFILE" 2>/dev/null || true)
		if [[ -z "$tpid" ]] || ! kill -0 "$tpid" 2>/dev/null; then
			echo "==> Restarting swtpm with preserved state for the unlock boot..."
			start_swtpm keep || return 77
		fi
	fi
	e2e_phase "Booting installed disk (TPM auto-unlock), expecting a login prompt..."
	# shellcheck disable=SC2086  # TPM_ARGS is intentionally word-split (empty unless --luks)
	reset_qemu_sockets
	"$QEMU" -smbios type=1,product=tunaos-countme-disabled -name "tunaos-iso-e2e-installed" -machine "$QEMU_MACHINE" -cpu "$CPU_ARG" \
		"${E2E_CREDENTIAL_ARGS[@]}" \
		-accel "$ACCEL" -m "$MEMORY" -smp "$CPUS" \
		${TPM_ARGS} \
		-drive "if=pflash,format=raw,readonly=on,file=${UEFI_CODE}" \
		-drive "if=pflash,format=raw,file=${OVMF_VARS}" \
		-drive "if=none,id=disk,file=${INSTALL_DISK},format=qcow2" \
		-device virtio-blk-pci,drive=disk,bootindex=0 \
		-netdev "user,id=net0" -device virtio-net-pci,netdev=net0 \
		-monitor "unix:${MONITOR_SOCK},server,nowait" \
		"${E2E_SERIAL_ARGS[@]}" \
		"${QEMU_GPU_ARGS[@]}" \
		-pidfile "$QEMU_PIDFILE" -daemonize

	# Generic images carry no TUNAOS_DESKTOP_CONTRACT service; the gate is
	# the serial getty (console=ttyS0 spawns serial-getty@ttyS0) or a
	# reached systemd target. A locked root never gets there — the boot
	# hangs in the initramfs at the cryptsetup prompt instead.
	local deadline=$(($(date +%s) + TIMEOUT))
	while (($(date +%s) < deadline)); do
		if grep -qaE "login:|Reached target.*(Graphical|Multi-User)" "$SERIAL_LOG" 2>/dev/null; then
			echo "==> Installed system booted (root auto-unlocked via TPM)"
			record_luks_evidence "TUNAOS_LUKS_E2E_PASS encrypted=1 tpm_unlock=1 installed_boot=1 desktop_contract=0"
			screenshot "30-installed" || true
			return 0
		fi
		if [[ -f "$QEMU_PIDFILE" ]] && ! kill -0 "$(cat "$QEMU_PIDFILE")" 2>/dev/null; then
			echo "ERROR: installed VM exited during boot" >&2
			return 4
		fi
		sleep 5
	done
	echo "ERROR: installed system did not reach a login prompt within ${TIMEOUT}s" >&2
	echo "--- last 50 lines of installed-boot serial ---" >&2
	tail -50 "$SERIAL_LOG" 2>/dev/null >&2 || true
	screenshot "installed-desktop-failed" || true
	return 4
}

# ── Screen-gated installed unlock (tunaOS#4090) ──────────────────────────────
# The installed system keeps `rhgb quiet` and no serial console, so Plymouth
# paints the passphrase prompt only on the framebuffer. These helpers drive
# that prompt with HMP sendkey and read it through screendump/VNC + OCR.
# `luks-first-boot.py` keeps the serial transcript as an independent signal
# and refuses to type into it in screen mode.

screen_prompt_outcome() {
	# $1 = helper transcript. Only the gate's own line counts.
	sed -n 's/^LUKS_SCREEN prompt=//p' "$1" 2>/dev/null | tail -1
}

require_branded_screen_prompt() {
	# $1 = helper transcript, $2 = cold|warm. A text-console prompt means the
	# splash failed; an absent one means the disk was never proven locked.
	local outcome
	outcome="$(screen_prompt_outcome "$1")"
	echo "==> ${2} screen prompt: ${outcome:-absent}"
	if [[ "$outcome" == "prompt_observed_branded" ]]; then
		return 0
	fi
	echo "ERROR: ${2} boot did not show the branded Plymouth passphrase prompt on screen (${outcome:-absent})" >&2
	return 1
}

start_installed_unlock_vm() {
	# $1 = cold|warm. Boots the installed disk with the ISO detached (there is
	# no cdrom device at all), the same TPM state, and — in qualification mode
	# — no guest egress. Sets UNLOCK_SERIAL_SOCK for the caller.
	# Only the encrypted qualification uses the screen-unlock helper; the plain
	# qualification uses start_installed_plain_vm.
	local phase="$1"
	local serial_sock="${OUTPUT_DIR}/installed-${phase}-serial.sock"
	rm -f "$serial_sock" "${OUTPUT_DIR}/installed-${phase}-serial-raw.log"
	UNLOCK_SERIAL_SOCK="$serial_sock"
	# Qualification must prove the PASSPHRASE unlock on both boots. A TPM
	# enrolled by the first boot would auto-unlock the warm one and hide the
	# prompt this acceptance exists to observe, so the qualification boots
	# attach no TPM (TPM auto-unlock is a separate scope). The default gate
	# keeps the TPM the install-phase boot used.
	local -a tpm_args=()
	if [[ "${TUNAOS_E2E_QUALIFY_ENCRYPTED:-0}" -ne 1 ]]; then
		# The default gate keeps the TPM the install-phase boot used.
		local tpid
		tpid=$(cat "$TPM_PIDFILE" 2>/dev/null || true)
		if [[ -z "$tpid" ]] || ! kill -0 "$tpid" 2>/dev/null; then
			echo "==> Restarting swtpm with preserved state for the ${phase} installed boot..."
			start_swtpm keep || return 77
		fi
		if [[ -n "${TPM_ARGS:-}" ]]; then
			read -r -a tpm_args <<<"$TPM_ARGS"
		fi
	fi
	local netdev="user,id=net0"
	if [[ "${TUNAOS_E2E_QUALIFY_ENCRYPTED:-0}" -eq 1 ]]; then
		netdev="user,id=net0,restrict=on"
		[[ "${TUNAOS_E2E_SESSION_LOGIN:-0}" -eq 1 ]] &&
			netdev="${netdev},hostfwd=tcp::${SSH_PORT}-:22"
	fi
	reset_qemu_sockets
	"$QEMU" -smbios type=1,product=tunaos-countme-disabled \
		-name "tunaos-iso-e2e-installed" -machine "$QEMU_MACHINE" -cpu "$CPU_ARG" \
		"${E2E_CREDENTIAL_ARGS[@]}" \
		-accel "$ACCEL" -m "$MEMORY" -smp "$CPUS" \
		"${tpm_args[@]}" \
		-drive "if=pflash,format=raw,readonly=on,file=${UEFI_CODE}" \
		-drive "if=pflash,format=raw,file=${OVMF_VARS}" \
		-drive "if=none,id=disk,file=${INSTALL_DISK},format=qcow2" \
		-device virtio-blk-pci,drive=disk,bootindex=0 \
		-netdev "$netdev" -device virtio-net-pci,netdev=net0 \
		-monitor "unix:${MONITOR_SOCK},server,nowait" \
		-chardev "socket,id=unlockSerial,path=${serial_sock},server=on,wait=off,logfile=${OUTPUT_DIR}/installed-${phase}-serial-raw.log,logappend=on" \
		-serial chardev:unlockSerial \
		"${QEMU_GPU_ARGS[@]}" -pidfile "$QEMU_PIDFILE" -daemonize || {
		echo "ERROR: QEMU would not start for the ${phase} installed unlock" >&2
		return 5
	}
	for _ in $(seq 1 30); do
		if [[ -s "$QEMU_PIDFILE" ]] && kill -0 "$(cat "$QEMU_PIDFILE")" 2>/dev/null; then
			return 0
		fi
		sleep 1
	done
	echo "ERROR: QEMU did not stay up for the ${phase} installed unlock" >&2
	return 5
}

unlock_installed_screen() {
	# $1 = cold|warm, $2 = transcript, $3 = wrong-first 0|1,
	# $4 = observe-only 0|1, $5 = passphrase. The passphrase arrives on stdin,
	# never argv; no observer may capture while a secret is typed.
	local phase="$1" log="$2" wrong_first="$3" observe_only="$4" pass="$5"
	local out="${OUTPUT_DIR}/luks-${phase}-screen"
	rm -rf "$out"
	TUNAOS_LUKS_NO_POWEROFF=1 \
		TUNAOS_LUKS_SCREEN_OUTPUT="$out" \
		TUNAOS_LUKS_SCREEN_VNC="${OUTPUT_DIR}/vnc.sock" \
		TUNAOS_LUKS_SCREEN_WRONG_FIRST="$wrong_first" \
		TUNAOS_LUKS_SCREEN_OBSERVE_ONLY="$observe_only" \
		python3 "$(dirname "${BASH_SOURCE[0]}")/luks-first-boot.py" \
		"$UNLOCK_SERIAL_SOCK" "$MONITOR_SOCK" --passphrase-stdin 900 300 \
		<<<"$pass" 2>&1 | tee "$log"
}

run_installed_gui_login() {
	# $1 = cold|warm. Reuse the harness's established greeter login, which
	# types the test account's password and waits for this flavor's compositor
	# as that user over SSH. Qualification mode sets
	# TUNAOS_E2E_REQUIRE_SESSION=1, so an absent session is fatal; the
	# per-phase evidence line is what the acceptance report counts.
	local phase="$1" rc=0 prefix="TUNAOS_LUKS_QUALIFY"
	[[ "${TUNAOS_E2E_QUALIFY_PLAIN:-0}" -eq 1 ]] && prefix="TUNAOS_PLAIN_QUALIFY"
	e2e_phase "Installed ${phase} GUI login"
	run_installed_session_login || rc=$?
	if [[ "$rc" -ne 0 ]]; then
		record_qualification "${prefix} stage=${phase}_session status=fail reason=session-login"
		return "$rc"
	fi
	record_qualification "${prefix} stage=${phase}_session status=pass"
	return 0
}

qualified_boot_identity() {
	# $1 = helper transcript, $2 = raw serial log. Sets QUALIFIED_BOOT_ID and
	# QUALIFIED_IDENTITY. The raw log is a QEMU chardev logfile, so it keeps
	# recording after the helper exits; the helper transcript is the fallback.
	local value
	value="$(sed -nE 's/^TUNAOS_BOOT_ID ([0-9a-f-]{36}).*/\1/p' "$2" "$1" 2>/dev/null | tail -1 | tr -d '\r')"
	QUALIFIED_BOOT_ID="$value"
	value="$(sed -nE 's/^TUNAOS_IMAGE_IDENTITY digest=(sha256:[0-9a-f]{64}) targetImgref=([^[:space:]]+).*/\1 \2/p' "$2" "$1" 2>/dev/null | tail -1 | tr -d '\r')"
	QUALIFIED_IDENTITY="$value"
}

wait_qualified_boot_identity() {
	# $1 = phase, $2 = helper transcript. The helper exits once the desktop
	# contract marker arrives; the runtime checks can print the boot id just
	# after it. Wait briefly on the independent raw serial log before judging.
	# Also sets QUALIFIED_CONTRACT=ok|fail|absent: an unlocked disk that never
	# reached a working desktop is not a qualified boot.
	local phase="$1" transcript="$2"
	local raw="${OUTPUT_DIR}/installed-${phase}-serial-raw.log"
	local deadline=$((SECONDS + 60))
	while ((SECONDS < deadline)); do
		qualified_boot_identity "$transcript" "$raw"
		QUALIFIED_CONTRACT="$(qualified_desktop_contract "$raw" "$transcript")"
		if [[ -n "$QUALIFIED_BOOT_ID" && -n "$QUALIFIED_IDENTITY" && "$QUALIFIED_CONTRACT" != "absent" ]]; then
			break
		fi
		sleep 2
	done
	qualified_boot_identity "$transcript" "$raw"
	QUALIFIED_CONTRACT="$(qualified_desktop_contract "$raw" "$transcript")"
	[[ -n "$QUALIFIED_BOOT_ID" && -n "$QUALIFIED_IDENTITY" ]]
}

qualified_desktop_contract() {
	# $@ = logs. The last contract verdict wins, but a FAIL is never hidden by
	# an earlier OK on a different boot in the same file.
	local result="absent" line
	while IFS= read -r line; do
		case "$line" in
		*TUNAOS_DESKTOP_CONTRACT_OK*) result="ok" ;;
		*TUNAOS_DESKTOP_CONTRACT_FAIL*) result="fail" ;;
		esac
	done < <(grep -ahE 'TUNAOS_DESKTOP_CONTRACT_(OK|FAIL)' "$@" 2>/dev/null || true)
	echo "$result"
}

require_qualified_desktop_contract() {
	# $1 = phase. Missing/failed desktop is a distinct failure from a disk
	# that unlocked but never reached a session.
	if [[ "$QUALIFIED_CONTRACT" == "ok" ]]; then
		return 0
	fi
	echo "ERROR: ${1} installed desktop contract ${QUALIFIED_CONTRACT:-absent}" >&2
	return 1
}

run_qualified_luks_boot() {
	# $1 = cold|warm, $2 = wrong-first 0|1. One ISO-detached, network-disabled
	# installed boot with the real passphrase prompt, then GUI login.
	local phase="$1" wrong_first="$2"
	local started
	started=$(date +%s)
	QUALIFIED_BOOT_ID=""
	QUALIFIED_IDENTITY=""
	e2e_phase "Qualified ${phase} boot: ISO detached, egress disabled, screen unlock"
	if ! start_installed_unlock_vm "$phase"; then
		record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=${phase}_boot status=fail reason=qemu-launch"
		return 5
	fi
	local log="${OUTPUT_DIR}/installed-${phase}-serial.log"
	[[ "$phase" == cold ]] && log="${OUTPUT_DIR}/installed-serial.log"
	local unlock_rc=0
	unlock_installed_screen "$phase" "$log" "$wrong_first" 0 "$E2E_LUKS_PASS" || unlock_rc=$?
	if [[ "$unlock_rc" -ne 0 ]]; then
		echo "ERROR: ${phase} encrypted boot did not unlock on screen (rc=${unlock_rc})" >&2
		record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=${phase}_boot status=fail reason=unlock-rc-${unlock_rc}"
		# No failure screenshot: the helper may have stopped mid-entry, with
		# passphrase bullets on screen. The retained pre-entry frame in
		# luks-${phase}-screen/ is the safe diagnostic artifact.
		[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
		return 4
	fi
	if ! require_branded_screen_prompt "$log" "$phase"; then
		record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=${phase}_boot status=fail reason=prompt-not-branded"
		[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
		return 4
	fi
	wait_qualified_boot_identity "$phase" "$log" || true
	if [[ -z "$QUALIFIED_BOOT_ID" || -z "$QUALIFIED_IDENTITY" ]]; then
		echo "ERROR: ${phase} installed boot did not report identity/boot id on serial" >&2
		record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=${phase}_boot status=fail reason=identity-absent"
		[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
		return 4
	fi
	if ! require_qualified_desktop_contract "$phase"; then
		record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=${phase}_boot status=fail reason=desktop-contract-${QUALIFIED_CONTRACT:-absent}"
		[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
		return 7
	fi
	screenshot "${phase}-installed-desktop" || true
	[[ "$phase" == cold ]] && screenshot "installed-desktop" || true
	local session_rc=0
	run_installed_gui_login "$phase" || session_rc=$?
	local boot_s=$(($(date +%s) - started))
	monitor_cmd "system_powerdown" || true
	sleep 8
	[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
	if [[ "$session_rc" -ne 0 ]]; then
		record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=${phase}_boot status=fail reason=gui-login"
		return "$session_rc"
	fi
	record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=${phase}_boot status=pass boot_id=${QUALIFIED_BOOT_ID} ${QUALIFIED_IDENTITY} duration_s=${boot_s}"
	return 0
}

start_installed_plain_vm() {
	# $1 = cold|warm. Boots the installed disk with the ISO detached, guest
	# egress disabled, and a serial socket. No TPM, no passphrase, no karg
	# edits: the plain install must boot as the user would boot it.
	local phase="$1"
	local serial_sock="${OUTPUT_DIR}/installed-${phase}-serial.sock"
	rm -f "$serial_sock" "${OUTPUT_DIR}/installed-${phase}-serial-raw.log"
	UNLOCK_SERIAL_SOCK="$serial_sock"
	local netdev="user,id=net0,restrict=on"
	[[ "${TUNAOS_E2E_SESSION_LOGIN:-0}" -eq 1 ]] &&
		netdev="${netdev},hostfwd=tcp::${SSH_PORT}-:22"
	reset_qemu_sockets
	"$QEMU" -smbios type=1,product=tunaos-countme-disabled \
		-name "tunaos-iso-e2e-installed" -machine "$QEMU_MACHINE" -cpu "$CPU_ARG" \
		"${E2E_CREDENTIAL_ARGS[@]}" \
		-accel "$ACCEL" -m "$MEMORY" -smp "$CPUS" \
		-drive "if=pflash,format=raw,readonly=on,file=${UEFI_CODE}" \
		-drive "if=pflash,format=raw,file=${OVMF_VARS}" \
		-drive "if=none,id=disk,file=${INSTALL_DISK},format=qcow2" \
		-device virtio-blk-pci,drive=disk,bootindex=0 \
		-netdev "$netdev" -device virtio-net-pci,netdev=net0 \
		-monitor "unix:${MONITOR_SOCK},server,nowait" \
		-chardev "socket,id=plainSerial,path=${serial_sock},server=on,wait=off,logfile=${OUTPUT_DIR}/installed-${phase}-serial-raw.log,logappend=on" \
		-serial chardev:plainSerial \
		"${QEMU_GPU_ARGS[@]}" -pidfile "$QEMU_PIDFILE" -daemonize || {
		echo "ERROR: QEMU would not start for the ${phase} plain boot" >&2
		return 5
	}
	for _ in $(seq 1 30); do
		if [[ -s "$QEMU_PIDFILE" ]] && kill -0 "$(cat "$QEMU_PIDFILE")" 2>/dev/null; then
			return 0
		fi
		sleep 1
	done
	echo "ERROR: QEMU did not stay up for the ${phase} plain boot" >&2
	return 5
}

run_qualified_plain_boot() {
	# $1 = cold|warm. Boot the unencrypted installed disk with the ISO detached
	# and egress disabled; a passphrase prompt is a failure, a desktop contract
	# and GUI login are required.
	local phase="$1"
	local started
	started=$(date +%s)
	QUALIFIED_BOOT_ID=""
	QUALIFIED_IDENTITY=""
	e2e_phase "Qualified ${phase} plain boot: ISO detached, egress disabled"
	if ! start_installed_plain_vm "$phase"; then
		record_qualification "TUNAOS_PLAIN_QUALIFY stage=${phase}_boot status=fail reason=qemu-launch"
		return 5
	fi
	local log="${OUTPUT_DIR}/installed-${phase}-serial.log"
	[[ "$phase" == cold ]] && log="${OUTPUT_DIR}/installed-serial.log"
	# No prompt may appear on a plain install. The helper's observe-only mode
	# is the independent check; the raw serial log is the second signal.
	local observe_rc=0
	rm -rf "${OUTPUT_DIR}/plain-${phase}-screen"
	TUNAOS_LUKS_SCREEN_OUTPUT="${OUTPUT_DIR}/plain-${phase}-screen" \
		TUNAOS_LUKS_SCREEN_VNC="${OUTPUT_DIR}/vnc.sock" \
		TUNAOS_LUKS_SCREEN_OBSERVE_ONLY=1 \
		python3 "$(dirname "${BASH_SOURCE[0]}")/luks-first-boot.py" \
		"$UNLOCK_SERIAL_SOCK" "$MONITOR_SOCK" --passphrase-stdin "$TIMEOUT" 0 \
		<<<"not-used-in-observe-only-mode" >"$log" 2>&1 || observe_rc=$?
	if [[ "$observe_rc" -ne 0 ]]; then
		echo "ERROR: ${phase} plain boot failed the no-prompt observation (rc=${observe_rc})" >&2
		record_qualification "TUNAOS_PLAIN_QUALIFY stage=${phase}_boot status=fail reason=prompt-or-no-root"
		[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
		return 4
	fi
	wait_qualified_boot_identity "$phase" "$log" || true
	if [[ -z "$QUALIFIED_BOOT_ID" || -z "$QUALIFIED_IDENTITY" ]]; then
		echo "ERROR: ${phase} plain boot did not report identity/boot id on serial" >&2
		record_qualification "TUNAOS_PLAIN_QUALIFY stage=${phase}_boot status=fail reason=identity-absent"
		[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
		return 4
	fi
	if ! require_qualified_desktop_contract "$phase"; then
		record_qualification "TUNAOS_PLAIN_QUALIFY stage=${phase}_boot status=fail reason=desktop-contract-${QUALIFIED_CONTRACT:-absent}"
		[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
		return 7
	fi
	screenshot "${phase}-plain-desktop" || true
	local session_rc=0
	run_installed_gui_login "$phase" || session_rc=$?
	local boot_s=$(($(date +%s) - started))
	monitor_cmd "system_powerdown" || true
	sleep 8
	[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
	if [[ "$session_rc" -ne 0 ]]; then
		record_qualification "TUNAOS_PLAIN_QUALIFY stage=${phase}_boot status=fail reason=gui-login"
		return "$session_rc"
	fi
	record_qualification "TUNAOS_PLAIN_QUALIFY stage=${phase}_boot status=pass boot_id=${QUALIFIED_BOOT_ID} ${QUALIFIED_IDENTITY} duration_s=${boot_s}"
	return 0
}

run_qualified_plain_campaign() {
	# The unencrypted leg of the changed-media acceptance: offline install,
	# ISO-detached cold and warm boots, no passphrase prompt, GUI login.
	e2e_phase "Qualification: plain install + detached cold/warm boots"
	if [[ -n "${TIMELAPSE_DIR:-}" ]]; then
		bash "${SCRIPT_DIR}/record-timelapse.sh" stop "$TIMELAPSE_DIR" || true
	fi
	if [[ "$(e2e_offline)" -ne 1 ]]; then
		echo "ERROR: plain qualification requires guest egress disabled" >&2
		record_qualification "TUNAOS_PLAIN_QUALIFY stage=install status=fail reason=network-online"
		return 2
	fi
	# run_install already refused a crypto_LUKS header on the plain disk.
	record_qualification "TUNAOS_PLAIN_QUALIFY stage=install status=pass encrypted_header=no network_offline=1"
	local cold_rc=0 warm_rc=0
	local cold_boot_id="" warm_boot_id="" cold_identity="" warm_identity=""
	run_qualified_plain_boot cold || cold_rc=$?
	cold_boot_id="$QUALIFIED_BOOT_ID"
	cold_identity="$QUALIFIED_IDENTITY"
	if [[ "$cold_rc" -eq 0 ]]; then
		run_qualified_plain_boot warm || warm_rc=$?
		warm_boot_id="$QUALIFIED_BOOT_ID"
		warm_identity="$QUALIFIED_IDENTITY"
	else
		record_qualification "TUNAOS_PLAIN_QUALIFY stage=warm_boot status=skipped reason=cold-failed"
		record_qualification "TUNAOS_PLAIN_QUALIFY stage=warm_session status=skipped reason=cold-failed"
		warm_rc=4
	fi
	if [[ "$cold_rc" -eq 0 && "$warm_rc" -eq 0 ]]; then
		if [[ "$cold_boot_id" == "$warm_boot_id" ]]; then
			echo "ERROR: warm boot reused the cold kernel boot ID" >&2
			record_qualification "TUNAOS_PLAIN_QUALIFY stage=warm_boot status=fail reason=same-boot-id"
			warm_rc=4
		fi
		if [[ "$cold_identity" != "$warm_identity" ]]; then
			echo "ERROR: warm boot has a different installed source identity" >&2
			record_qualification "TUNAOS_PLAIN_QUALIFY stage=warm_boot status=fail reason=identity-changed"
			warm_rc=4
		fi
	fi
	if [[ "$cold_rc" -eq 0 && "$warm_rc" -eq 0 ]]; then
		record_qualification "TUNAOS_PLAIN_QUALIFY stage=complete status=pass cold_boot_id=${cold_boot_id} warm_boot_id=${warm_boot_id}"
		return 0
	fi
	[[ "$cold_rc" -eq 0 ]] || return "$cold_rc"
	return "$warm_rc"
}

run_qualified_luks_campaign() {
	# The independent encrypted acceptance: offline install evidence,
	# ISO-detached cold and warm boots, prompt/unlock, and GUI login per boot.
	e2e_phase "Qualification: encrypted install + detached cold/warm unlock"
	# The install timelapse shares the QEMU monitor. Stop it before the first
	# unlock key exists: its screendumps would otherwise photograph secret
	# entry, which the screen gate deliberately never does.
	if [[ -n "${TIMELAPSE_DIR:-}" ]]; then
		bash "${SCRIPT_DIR}/record-timelapse.sh" stop "$TIMELAPSE_DIR" || true
	fi
	if [[ "$(e2e_offline)" -ne 1 ]]; then
		echo "ERROR: encrypted qualification requires guest egress disabled" >&2
		record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=install status=fail reason=network-online"
		return 2
	fi
	# run_install already refused to get here without a crypto_LUKS header.
	record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=install status=pass encrypted_header=yes network_offline=1"
	local cold_rc=0 warm_rc=0
	local cold_boot_id="" warm_boot_id="" cold_identity="" warm_identity=""
	run_qualified_luks_boot cold 1 || cold_rc=$?
	cold_boot_id="$QUALIFIED_BOOT_ID"
	cold_identity="$QUALIFIED_IDENTITY"
	if [[ "$cold_rc" -eq 0 ]]; then
		run_qualified_luks_boot warm 0 || warm_rc=$?
		warm_boot_id="$QUALIFIED_BOOT_ID"
		warm_identity="$QUALIFIED_IDENTITY"
	else
		record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=warm_boot status=skipped reason=cold-failed"
		record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=warm_session status=skipped reason=cold-failed"
		warm_rc=4
	fi
	if [[ "$cold_rc" -eq 0 && "$warm_rc" -eq 0 ]]; then
		if [[ "$cold_boot_id" == "$warm_boot_id" ]]; then
			echo "ERROR: warm boot reused the cold kernel boot ID" >&2
			record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=warm_boot status=fail reason=same-boot-id"
			warm_rc=4
		fi
		if [[ "$cold_identity" != "$warm_identity" ]]; then
			echo "ERROR: warm boot has a different installed source identity" >&2
			record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=warm_boot status=fail reason=identity-changed"
			warm_rc=4
		fi
	fi
	if [[ "$cold_rc" -eq 0 && "$warm_rc" -eq 0 ]]; then
		# Keep the workflow's anchored PASS line only when every stage passed.
		record_luks_evidence "TUNAOS_LUKS_E2E_PASS encrypted=1 passphrase_unlock=1 installed_boot=1"
		record_luks_evidence "TUNAOS_LUKS_QUALIFY stage=complete status=pass cold_boot_id=${cold_boot_id} warm_boot_id=${warm_boot_id}"
		return 0
	fi
	[[ "$cold_rc" -eq 0 ]] || return "$cold_rc"
	return "$warm_rc"
}

# Run bootc install-to-disk via SSH, then reboot and verify the installed system.
# This replaces the Anaconda kickstart approach (TunaOS uses bootc, not anaconda).
run_install() {
	# A previous interrupted run may have left the secret-entry capture guard
	# behind; it must not suppress this run's evidence.
	rm -f "${OUTPUT_DIR}/.visual-secret-entry-active"
	record_luks_evidence "TUNAOS_LUKS_E2E_INSTALL_STARTED luks=${LUKS}"
	record_luks_evidence "TUNAOS_LUKS_E2E_NETWORK offline=$(e2e_offline)"
	# Film the install. Started here rather than at boot so the recording is
	# the install itself, not the minutes of live-ISO boot that precede it,
	# and stopped by cleanup_vm's EXIT trap so it ends however the cell ends.
	#
	# Best-effort throughout: record-timelapse.sh returns 0 when it cannot
	# capture (no ffmpeg, or a virgl host where screendump has no surface), so
	# a cell that installs correctly but cannot be filmed stays green.
	TIMELAPSE_DIR="${OUTPUT_DIR}/timelapse"
	bash "${SCRIPT_DIR}/record-timelapse.sh" start "$MONITOR_SOCK" "$TIMELAPSE_DIR" || true
	if [[ "${TUNAOS_E2E_VISUAL_JOURNEY:-0}" -eq 1 && -s "${TIMELAPSE_DIR}/.recorder.pid" ]]; then
		export TUNAOS_VISUAL_RECORDER_PID TUNAOS_VISUAL_RECORDER_START_TICKS
		TUNAOS_VISUAL_RECORDER_PID="$(cat "${TIMELAPSE_DIR}/.recorder.pid")"
		TUNAOS_VISUAL_RECORDER_START_TICKS="$(cut -d ' ' -f 22 "/proc/${TUNAOS_VISUAL_RECORDER_PID}/stat")" || return 9
	fi
	echo "==> Waiting up to 60s for SSH..."
	for _ in $(seq 1 30); do
		check_ssh && break
		sleep 2
	done
	check_ssh || {
		echo "ERROR: SSH not available" >&2
		# One shot with full verbosity before giving up. The retry loop above
		# is deliberately quiet-ish; this is the frame that gets read when the
		# cell is triaged, and it costs one connection attempt.
		echo "--- ssh -vvv (final attempt, for diagnosis) ---" >&2
		sshpass -p live ssh -vvv \
			-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
			-o ConnectTimeout=10 liveuser@127.0.0.1 -p "$SSH_PORT" true 2>&1 |
			tail -30 >&2 || true
		echo "--- guest-side sshd evidence from serial ---" >&2
		grep -aiE "ssh\.service|sshd|host keys" "$SERIAL_LOG" 2>/dev/null |
			tr -d '\r' | tail -10 >&2 || true
		return 5
	}

	# Transport-aware guest access, resolved by the check_ssh loop above
	# (keepalive rationale on E2E_SSH_OPTS; the ssh -p / scp -P split and
	# transport selection live in the Guest SSH transport section). This is
	# the command the multi-GB image transfer below uses, so it is the one
	# that actually hung the runners in #939.
	local ssh_cmd=("${GUEST_SSH[@]}")
	local scp_cmd=("${GUEST_SCP[@]}")

	# Bug #20: fisherman's network pull stalled indefinitely mid-blob (layer
	# 42/65, no error, no further output) after dozens of smaller layers
	# pulled fine in under a minute. Classic QEMU SLIRP Path-MTU-Discovery
	# blackhole: SLIRP's usermode NAT often drops the ICMP "fragmentation
	# needed" replies PMTUD depends on — especially likely here since the
	# QEMU guest is itself nested inside the GitHub Actions runner's own
	# virtualized network, which may already clamp the effective MTU below
	# what the guest assumes. Small blobs fit in a packet or two and never
	# trigger fragmentation; a large layer does, and the connection just
	# hangs with no error on either end. Clamp the guest's own interface
	# MTU down before pulling anything, so packets never need fragmenting
	# in the first place — sidesteps PMTUD entirely instead of relying on
	# it working correctly.
	"${ssh_cmd[@]}" 'for i in $(ls /sys/class/net | grep -v ^lo$); do sudo ip link set "$i" mtu 1400; done; ip -o link show' || true

	# Mirrors projectbluefin/dakota-iso's luks-install-qemu.sh: install via
	# fisherman (the same backend every TunaOS installer frontend uses,
	# gnome included — customize-live.sh symlinks it from each flavor's
	# installer Flatpak), not a raw `bootc install to-disk`. fisherman does
	# its own partitioning, LUKS setup + TPM enrollment, and BLS kernel-arg
	# patching (rd.luks.name=...) so the installed system actually knows how
	# to unlock at boot — logic that `bootc install to-disk
	# --block-setup tpm2-luks` doesn't cover the same way and that real users
	# never exercise directly. See the fisherman entries in
	# docs/ci-troubleshooting/boot-diagnostics.md (glossary).
	# Does THIS IMAGE ship fisherman? Probed once, before the override lands,
	# because two separate decisions read it and they need different answers.
	#
	# Generic (non-tunaOS) images ship no fisherman. When the caller names
	# the image (TBOX_E2E_IMAGE), install it with plain bootc instead — see
	# run_install_generic. Without a named image the hard error stands:
	# guessing a registry ref from an ISO filename is exactly the mistake
	# the published-image-ref.sh resolver below exists to prevent.
	#
	# That choice is about the image, not about what this function copied onto
	# it a moment ago. Reading it off /usr/local/bin/fisherman *after* the
	# override installs would hand every TBOX_E2E_IMAGE caller the fisherman
	# path instead, and recipe_image below resolves a *tunaOS* ref from
	# VARIANT/FLAVOR — so a caller-named generic image would be silently
	# swapped for a tunaOS one. Probe first, decide, then override.
	local image_has_fisherman=1
	"${ssh_cmd[@]}" "command -v /usr/local/bin/fisherman" &>/dev/null || image_has_fisherman=0
	if [[ "$image_has_fisherman" -eq 0 && -n "${TBOX_E2E_IMAGE:-}" ]]; then
		run_install_generic
		return $?
	fi

	# An image that ships no fisherman ships no installer GUI either: the
	# flatpak that carries the binary is the same one that carries the
	# frontend, and customize-live.sh downgrades a failed install of it to a
	# warning on dev/E2E media (`.enable-sshd`). The override below makes the
	# LUKS install path testable anyway, which is right — but say out loud
	# what this cell then does NOT cover.
	if [[ "$image_has_fisherman" -eq 0 ]]; then
		echo "::warning::live image ships no /usr/local/bin/fisherman (the installer flatpak is missing from the squash) — this cell tests the LUKS install with the caller's binary, not that ISO's own installer"
	fi

	# Install the override BEFORE the presence check below, not after it.
	#
	# This block used to live ~260 lines further down, next to the recipe.
	# That is too late: the check is a hard `return 3`, so on any image that
	# ships no fisherman the run died without ever installing the binary the
	# job had just built for it. guppy:xfce, LUKS run 31131624108:
	#
	#   ERROR: fisherman not found on live image (VARIANT=guppy FLAVOR=xfce)
	#   ERROR: and TBOX_E2E_IMAGE is unset, so the generic bootc path cannot
	#          name an image ref
	#
	# 55 seconds into the LUKS step, after a 65-minute Gentoo build, with
	# FISHERMAN_OVERRIDE=/tmp/fisherman-bin sitting on the runner and the
	# workflow's own "Build fisherman in a golang container" step green
	# immediately above it. All three guppy cells fail this way.
	#
	# Overriding first is also what the flag means: "use this fisherman", not
	# "use this fisherman provided the image already had one". The bundled
	# installer-flatpak fisherman is pinned to a release, which is why the
	# override exists at all.
	if [[ -n "${FISHERMAN_OVERRIDE:-}" && -f "${FISHERMAN_OVERRIDE}" ]]; then
		echo "==> Overriding fisherman with ${FISHERMAN_OVERRIDE}"
		"${scp_cmd[@]}" "${FISHERMAN_OVERRIDE}" "${GUEST_SCP_DEST}:${GUEST_HOME}/fisherman-override"
		# Create the directory separately rather than letting `install -D` do
		# it. Now that the override also has to work on an image that shipped
		# none, /usr/local/bin may not exist — and on the ostree layout
		# /usr/local is a symlink to a ../var/usrlocal that the image does not
		# contain, where mkdir -p (which is what -D uses) refuses to create
		# *through* a dangling symlink and dies with the confusing
		#
		#   mkdir: cannot create directory '/usr/local': File exists
		#
		# `readlink -m` canonicalises without requiring the path to exist, so
		# this creates /var/usrlocal/bin on the symlinked layout and
		# /usr/local/bin on the plain one, and the install below resolves
		# through the symlink either way. Same trick, same reason, as the
		# symlink customize-live.sh makes at build time.
		"${ssh_cmd[@]}" "sudo mkdir -p \$(readlink -m /usr/local/bin)"
		"${ssh_cmd[@]}" "sudo install -m0755 ${GUEST_HOME}/fisherman-override /usr/local/bin/fisherman"
	fi

	if ! "${ssh_cmd[@]}" "command -v /usr/local/bin/fisherman" &>/dev/null; then
		echo "ERROR: fisherman not found on live image (VARIANT=${VARIANT:-} FLAVOR=${FLAVOR:-})" >&2
		# Only true when the caller named no image: with TBOX_E2E_IMAGE set,
		# an image that shipped no fisherman took the generic path above, so
		# reaching here means the override clobbered a binary that was there.
		if [[ -z "${TBOX_E2E_IMAGE:-}" ]]; then
			echo "ERROR: and TBOX_E2E_IMAGE is unset, so the generic bootc path cannot name an image ref" >&2
		fi
		if [[ -n "${FISHERMAN_OVERRIDE:-}" ]]; then
			echo "ERROR: FISHERMAN_OVERRIDE=${FISHERMAN_OVERRIDE} was set but did not land —" >&2
			echo "ERROR: $([[ -f "${FISHERMAN_OVERRIDE}" ]] && echo 'the file exists, so the scp/install above failed' || echo 'that path does not exist on the runner')" >&2
		fi
		return 3
	fi

	# Pre-install evidence: the live squash boots the same bootc image that
	# fisherman is about to install, so snosi-style smoke assertions here
	# catch a broken image before the (much slower) install/reboot phases.
	echo "==> Running live-image smoke checks..."
	run_smoke_checks || return 3

	# Diagnostics (previous commit) confirmed decisively: `podman images -a`
	# on the live VM is completely empty (only the header row), and neither
	# offline-store path customize-live.sh references even exists. There is
	# no local copy of the image anywhere on this live squash to reference
	# by name — TunaOS's tacklebox pipeline doesn't embed an
	# additionalimagestore the way dakota-iso's does. The system boots as a
	# deployed ostree/bootc filesystem directly; it never runs "as a
	# container" with a queryable local copy.
	#
	# All four prior guesses failed because they all assumed SOME local
	# image existed to reference (bugs #13/#14/#16/#18). The actual fix:
	# set `image` (not just `targetImgref`) to a real registry ref. That
	# makes fisherman's Image field non-empty, which triggers
	# bootcViaContainer — fisherman's CheckImage() sees nothing local
	# (NeedsPull=true), actually `podman pull`s the image for real, and
	# only then runs bootc inside that freshly pulled container. This is
	# fisherman's normal, designed, non-live-ISO install path — the one a
	# real production install machine (with no embedded local store) uses
	# too. Requires network access, which the LUKS E2E runner already has
	# (and already does a GHCR login earlier in the job).
	# The published ref is NOT always ghcr.io/tuna-os/<variant>:<flavor>.
	# build-config.yml gives bonito-rawhide `publish_name: bonito` +
	# `tag_suffix: rawhide`, so it ships as bonito:<flavor>-rawhide; flounder-sid
	# is flounder:<flavor>-sid. Constructing the ref by hand here meant we probed
	# the embedded offline store for a name it never contained, concluded the
	# image was absent, and fell back to a network pull of a tag that does not
	# exist — four retries ten minutes apart, then a 40-minute-late failure that
	# looked like a flaky registry. All nine such cells had already passed their
	# live-ISO checks ("13 passed, 0 failed") before this hit.
	#
	# published-image-ref.sh is the same resolver build-variant.yml and
	# publish-iso-groups.yml use, so there is one definition of the mapping.
	local published_ref=""
	if ! published_ref=$(
		"${SCRIPT_DIR}/published-image-ref.sh" "${VARIANT:-}" "${FLAVOR:-}" ghcr
	) || [[ -z "$published_ref" ]]; then
		echo "ERROR: cannot resolve the published image; fix the config before installation." >&2
		return 1
	fi

	local target_imgref="$published_ref"
	local local_ref="localhost/${VARIANT:-}:${FLAVOR:-}" # dev=1 ISO
	local prod_ref="$published_ref"                      # production ISO
	local recipe_image=""                                # set below after probing the VM
	local composefs_backend="false" bootloader="grub2" root_filesystem="xfs"
	# Probed from IMAGE CONTENT, never from the variant name. This used to be
	# `[[ "$VARIANT" == "grouper" ]]`, so sailfin, marlin, flounder,
	# flounder-sid, guppy and gurnard — every other composefs variant — were
	# installed down the ostree/grub2 path they cannot boot. See
	# probe_image_backend() in scripts/lib/backend.sh (tunaOS#954).
	# Probe the image that will actually be INSTALLED. In the dev/e2e flow that
	# is the locally rebuilt one, and the published tag may be months stale or
	# absent entirely for a variant whose Gate has been failing — probing it
	# would answer for an artifact nobody is testing.
	local _probe _probe_ref="$target_imgref"
	if podman image exists "$local_ref" 2>/dev/null; then
		_probe_ref="$local_ref"
	fi
	if _probe=$(probe_image_backend "$_probe_ref" 2>/dev/null); then
		echo "==> image probe: $(echo "$_probe" | tr '\n' ' ')"
		if grep -q '^BACKEND=composefs-native$' <<<"$_probe"; then
			composefs_backend="true"
			bootloader="systemd"
		fi
		# SEALED decides the ROOT FILESYSTEM, and it is a separate question
		# from the backend — which is why it gets its own branch rather than
		# riding along inside the one above.
		#
		# A composefs-sealed rootfs is verified with fs-verity. XFS has no
		# fs-verity, so a sealed image installed onto XFS fails
		# initrd-switch-root and lands in a dracut emergency shell — see the
		# warning in system_files/usr/lib/bootc/install/00-tunaos.toml and
		# tuna-os/wootc payload/deployer/deploy.sh. ext4 is the proven sealed
		# filesystem (btrfs has fs-verity but its ostree deployment fails to
		# mount, wootc#35).
		#
		# Sealing does NOT imply composefs-native: branch 1 of the probe
		# deliberately keeps sealed images that ship a bootupd payload on the
		# ostree path, so `BACKEND=ostree SEALED=1` is a real combination and
		# it still needs ext4. Keying the filesystem off the backend would get
		# exactly those images wrong.
		#
		# scripts/build-qcow2.sh:126-129 has always done this for the Gate's
		# disk image. This recipe hardcoded "xfs" regardless, so the ISO
		# install path and the qcow2 install path disagreed about the same
		# image — the ISO path being the one a user actually takes.
		if grep -q '^SEALED=1$' <<<"$_probe"; then
			root_filesystem="ext4"
		fi
		echo "==> install target: filesystem=${root_filesystem}" \
			"bootloader=${bootloader} composefs=${composefs_backend}"
	else
		echo "ERROR: could not probe ${_probe_ref} for its bootc backend" >&2
		return 3
	fi

	# Does this guest have podman at all? Not a rhetorical question: guppy's
	# base (Containerfile.gentoo) emerges app-containers/skopeo — which is what
	# bootc's containers-image-proxy actually shells out to — and never emerges
	# app-containers/podman or app-misc/jq. So on guppy every `sudo podman ...`
	# below answers
	#
	#   sudo: podman: command not found
	#
	# That is not a broken image; bootc reads containers-storage through skopeo
	# and installs fine. But it silently defeated the store probe further down,
	# which had only podman- and jq-shaped questions to ask. Ask once, here, so
	# the dump names the situation instead of printing it a dozen times and
	# leaving the reader to infer it from a missing "Found" line.
	local guest_has_podman=0
	if "${ssh_cmd[@]}" "command -v podman >/dev/null 2>&1" 2>/dev/null; then
		guest_has_podman=1
	else
		echo "==> guest ships no podman (skopeo-only base) — skipping podman store queries;" \
			"the offline store index is read host-side below"
	fi

	# ── Offline store diagnostics (debug: remove once stable) ─────────
	echo "==> Offline store diagnostics:"
	echo "--- store service status ---"
	"${ssh_cmd[@]}" "systemctl status tunaos-offline-store.service 2>&1 || true" || true
	echo "--- store.squashfs.img exists? ---"
	"${ssh_cmd[@]}" "ls -la /run/initramfs/live/LiveOS/store.squashfs.img 2>&1 || echo '(not found)'" || true
	echo "--- manual mount attempt (fallback) ---"
	"${ssh_cmd[@]}" "sudo mkdir -p /var/lib/superiso-store && sudo mount -o ro,nodev /run/initramfs/live/LiveOS/store.squashfs.img /var/lib/superiso-store 2>&1 || echo '(mount failed)'" || true
	echo "--- mount table (superiso) ---"
	"${ssh_cmd[@]}" "findmnt /var/lib/superiso-store 2>&1 || echo '(not mounted)'" || true
	# Force podman to re-read storage backends after the offline store is
	# mounted. Without this, podman may still use stale in-memory state
	# from before the mount, causing image exists / pull to miss the
	# additional store entirely (observed on Gentoo-based variants where
	# the offline-store.service sometimes races with podman's init).
	if [[ "$guest_has_podman" -eq 1 ]]; then
		"${ssh_cmd[@]}" "sudo podman system renumber 2>&1 || true" || true
	fi
	echo "--- primary storage.conf ---"
	"${ssh_cmd[@]}" "cat /etc/containers/storage.conf 2>&1 || echo '(not found)'" || true
	echo "--- offline store layout ---"
	"${ssh_cmd[@]}" "sudo ls -la /var/lib/superiso-store/ 2>&1 || true" || true
	"${ssh_cmd[@]}" "sudo ls -la /var/lib/superiso-store/overlay-images/ 2>&1 || echo '(no overlay-images)'" || true
	"${ssh_cmd[@]}" "sudo cat /var/lib/superiso-store/storage.lock 2>&1 || echo '(no storage.lock)'" || true
	if [[ "$guest_has_podman" -eq 1 ]]; then
		echo "--- effective storage driver ---"
		"${ssh_cmd[@]}" "sudo podman info 2>&1 | grep -i graphdriver || echo 'podman info failed'" || true
		echo "--- podman images (all) ---"
		"${ssh_cmd[@]}" "sudo podman images 2>&1 || echo '(empty or error)'" || true
	fi

	# skipjack fails here in a way the dump above cannot explain: the store is
	# mounted, storage.conf lists it in additionalimagestores, overlay-images/
	# holds an image directory and images.json — and `podman images` is still
	# empty. Structurally identical to a passing cell, so comparing the two
	# dumps does not converge.
	#
	# These two do. podman logs at debug level *why* it drops an additional
	# image store (driver mismatch, unreadable lock, version skew); images.json
	# is ~1 KB and states the names actually recorded, which distinguishes
	# "store ignored" from "image recorded under a name we never probe".
	if [[ "$guest_has_podman" -eq 1 ]]; then
		echo "--- why podman does or does not see the additional store ---"
		"${ssh_cmd[@]}" "sudo podman --log-level=debug images 2>&1 \
			| grep -iE 'additional|superiso|store|driver' | head -40 \
			|| echo '(no matching debug lines)'" || true
	fi

	# Read the store's index ONCE, and keep it: this is both the diagnostic dump
	# and the input to the probe below, so what the log shows is exactly what
	# the decision was made from.
	local img_json="/var/lib/superiso-store/overlay-images/images.json"
	local store_images_json=""
	store_images_json="$("${ssh_cmd[@]}" "sudo cat ${img_json} 2>/dev/null" 2>/dev/null || true)"
	echo "--- names recorded in the offline store ---"
	printf '%s\n' "${store_images_json:-(unreadable)}"

	# Probe the guest's containers-storage for a locally-available image.
	# Try podman image exists first (primary store), then fall back to
	# inspecting the offline store's images.json directly.  podman image
	# exists sometimes misses images in additional stores when the overlay
	# driver / fuse-overlayfs configuration inside the VM differs from the
	# host that packed the store (observed on Gentoo-based variants).
	local found_local=0 found_ref=""
	for candidate_ref in "$prod_ref" "$local_ref"; do
		echo "==> Probing for ${candidate_ref}..."
		if [[ "$guest_has_podman" -eq 1 ]] &&
			"${ssh_cmd[@]}" "sudo podman image exists '${candidate_ref}'" 2>/dev/null; then
			found_local=1
			found_ref="$candidate_ref"
			break
		fi
		# Fallback: the offline store's own index, parsed on the HOST.
		#
		# This used to run `sudo jq` in the guest, which asks the guest for a jq
		# it may not have. guppy has neither jq nor podman (see the
		# skopeo-only note above), so on that variant BOTH probes were
		# unrunnable — each exiting 127 — and a store that records
		# `ghcr.io/tuna-os/guppy:gnome` verbatim read as "image absent". The
		# cell then spent four minutes on the SSH transfer the block below
		# documents as impossible and died on `scp: write remote ...: Failure`,
		# ~2.5 hours into the job. guppy:gnome, LUKS run 31134373523.
		#
		# The guest only has to supply `cat`, which the dump above proves it
		# can; jq runs where jq is a declared dependency.
		if store_records_image "$store_images_json" "$candidate_ref"; then
			echo "==> Found ${candidate_ref} in offline store images.json (podman query missed it)"
			# This used to deliberately NOT set found_local, on the theory that
			# podman/bootc could not resolve the image from the additional
			# store anyway, so it was better to "fall through to the network
			# pull". Two things were wrong with that. The else branch has not
			# been a network pull for some time — it is an SSH copy of a
			# multi-GB tar. And that copy cannot succeed: it lands in
			# /home/liveuser, which is the live overlay's upperdir, which is a
			# tmpfs (`tbox-overlay ... size=8388608k`) on a 4096M guest with no
			# swap. Pushing a ~4.9G image into ~2.9G of real memory OOMs the
			# guest every time. Measured, not inferred — see #941.
			#
			# So preferring the store is strictly better even when podman's
			# query missed: if bootc cannot read it either we get a fast, clear
			# failure, instead of a guaranteed dead guest ~2.5 minutes in.
			found_local=1
			found_ref="$candidate_ref"
			break
		fi
	done

	if [[ "$found_local" -eq 1 ]]; then
		if [[ "$composefs_backend" == "false" && "$found_ref" == "$prod_ref" ]]; then
			echo "==> Found canonical offline image ${found_ref} — using Fisherman bootcDirect (no OCI copy)"
			# Leave image empty. Fisherman then calls bootc directly and derives
			# --source-imgref containers-storage:<targetImgref>, reading the
			# embedded store without exporting/reimporting the full image.
			recipe_image=""
		else
			echo "==> Found local image ${found_ref} in offline store — using containers-storage transport"
			recipe_image="containers-storage:${found_ref}"
		fi
	else
		# LAST RESORT, AND IT USUALLY FAILS. Read this before relying on it.
		#
		# The comment here used to claim SSH port-forwarding is "a TCP tunnel,
		# immune to SLIRP NAT PMTU issues". Both halves are wrong. Port 2222 is
		# a QEMU `hostfwd` on `-netdev user`, so it traverses SLIRP like
		# everything else — and SLIRP is not what breaks this anyway.
		#
		# What breaks it is the destination. The tar lands in /home/liveuser,
		# i.e. the live overlay's upperdir, which is a tmpfs:
		#
		#   tbox-overlay /run/tbox-overlay tmpfs rw,size=8388608k
		#   LiveOS_rootfs / overlay ... upperdir=/run/tbox-overlay/upper
		#
		# df reports 8.0G free on / because that is the tmpfs's ADVERTISED
		# size. The guest has 3903M of RAM and no swap. Copying a ~4.9G image
		# into ~2.9G of usable memory invokes the OOM killer, every time,
		# regardless of transport or MTU:
		#
		#   rtkit-daemon invoked oom-killer: ... global_oom
		#   Out of memory: Killed process 1622 (niri)
		#
		# Reproduced on hosted CI (2m34s, 2m35s) and on bare metal with no
		# SLIRP pathology and a far faster link (2m54s) — the timing tracks
		# bytes written, not network conditions. See #941.
		#
		# The fix is to use the already-mounted scratch disk for the fallback,
		# not to increase timeouts or retry a write into the RAM-backed overlay.
		echo "==> No local image in offline store — transferring from host via SSH"
		local host_img="localhost/${VARIANT:-}:${FLAVOR:-}"
		local host_tar="/tmp/luks-image-${VARIANT:-}-${FLAVOR:-}.tar"
		local guest_tar_dir="/var/lib/containers/tunaos-e2e-transfer"
		local guest_tar="${guest_tar_dir}/${host_tar##*/}"
		if podman image exists "$host_img" 2>/dev/null; then
			echo "==> Saving $host_img on host..."
			podman save "$host_img" -o "$host_tar"

			# The scratch disk is mounted at /var/lib/containers above. Give the
			# live user a temporary directory there so scp writes to disk rather
			# than the RAM-backed GUEST_HOME overlay tmpfs. The previous destination
			# caused multi-GB images to exhaust guest memory (#882).
			"${ssh_cmd[@]}" "sudo install -d -o liveuser -g liveuser ${guest_tar_dir}" || {
				echo "ERROR: scratch-disk transfer directory could not be prepared" >&2
				rm -f "$host_tar" || true
				return 3
			}

			# Bounded, like the fisherman call below. This is a multi-GB copy
			# over a QEMU SLIRP hostfwd, so it is legitimately slow — but the
			# failure mode it had was not slowness, it was silence: no output
			# between the line above and the runner being killed hours later.
			# The workflow's --timeout does not cover this; that is a PER-PHASE
			# timeout (see the usage text above) consulted only by the
			# readiness wait and the installed-boot wait.
			e2e_phase "Transferring image to guest (this may take a few minutes)..."
			if ! timeout 1800 "${scp_cmd[@]}" "$host_tar" \
				"${GUEST_SCP_DEST}:${guest_tar}"; then
				echo "ERROR: image transfer to guest timed out or failed" >&2
				rm -f "$host_tar" || true
				return 3
			fi
			echo "==> Loading image into guest podman..."
			if timeout 1800 "${ssh_cmd[@]}" "sudo podman load -i ${guest_tar} 2>&1" 2>&1 | tee -a "${SERIAL_LOG}"; then
				echo "==> Image loaded, using local containers-storage ref"
				recipe_image="containers-storage:${host_img}"
			else
				echo "ERROR: podman load failed on guest"
				return 3
			fi
			"${ssh_cmd[@]}" "sudo rm -f ${guest_tar}" || true
			rm -f "$host_tar" || true
		else
			echo "ERROR: host image $host_img not found — was ISO build successful?"
			return 3
		fi
	fi

	# tpm2-luks-passphrase with a KNOWN test passphrase: the first-boot
	# enrollment (fisherman first-boot oneshot) means the first installed
	# boot still needs a key at the prompt; a known passphrase lets the E2E
	# inject it deterministically, after which TPM auto-unlock takes over.
	# An account on the installed system, which fisherman creates through
	# `useradd` (its internal/post/user.go). Two things depend on it, and
	# neither was possible while the recipe created no user at all:
	#
	#   * the greeter has somebody to offer, so the login phase can actually
	#     log in — the "greeter-drew-but-no-session hole" the installed-desktop
	#     screenshot comment names;
	#   * sshd on the installed system has an account to accept, which is how
	#     the `pgrep -x <compositor>` discriminator the live path already uses
	#     becomes available to the installed path too.
	#
	# groups: [] deliberately. `useradd --groups wheel` fails outright where
	# that group does not exist (the apt bases call it sudo), and this account
	# needs no privileges — it needs to exist and to log in.
	#
	# OFF by default, and gated on the phase that needs it, because it changes
	# the install shape for every cell that runs this script. fisherman's own
	# internal/post/user.go carries the warning: on a SEALED image `chroot
	# <sysroot> useradd` exits 127 because /usr is mounted read-only, so user
	# creation is a per-backend question and marlin is exactly the composefs
	# class that comment is about. Turn it on deliberately
	# (TUNAOS_E2E_SESSION_LOGIN=1) and read the answer on its own, rather than
	# tangled with the install verdict.
	local user_json=""
	set +x 2>/dev/null || true
	if [[ "${TUNAOS_E2E_SESSION_LOGIN:-0}" -eq 1 ]]; then
		user_json="  \"user\": {
    \"username\": \"${E2E_INSTALL_USER}\",
    \"fullname\": \"TunaOS End To End\",
    \"password\": \"${E2E_INSTALL_PASSWORD}\",
    \"groups\": []
  },"
	fi
	local encryption_json='{"type": "none"}'
	local E2E_LUKS_PASS="tunaos-e2e-luks"
	[[ "$LUKS" -eq 1 && "$PLAIN" -ne 1 ]] && encryption_json="{\"type\": \"tpm2-luks-passphrase\", \"passphrase\": \"${E2E_LUKS_PASS}\"}"

	# (The FISHERMAN_OVERRIDE install used to be here. It now runs before the
	# presence check near the top of this function — see the comment there.
	# Doing it at this point meant an image that shipped no fisherman never
	# reached it, which is exactly the case the override is for.)

	local RECIPE_LOCAL="${OUTPUT_DIR}/e2e-recipe.json"
	if [[ "${TUNAOS_E2E_VISUAL_JOURNEY:-0}" -eq 1 || "${TUNAOS_E2E_QUALIFY_ENCRYPTED:-0}" -eq 1 ]]; then
		# The recipe contains both test secrets. Keep it out of all uploaded
		# artifacts, and remove it on every exit path through the owned trap.
		VISUAL_SECRET_RECIPE="$(mktemp "${TMPDIR:-/tmp}/tunaos-visual-recipe.XXXXXX")"
		RECIPE_LOCAL="$VISUAL_SECRET_RECIPE"
	fi
	cat >"$RECIPE_LOCAL" <<EOF
{
  "disk": "/dev/vda",
  "filesystem": "${root_filesystem}",
  "image": "${recipe_image}",
  "targetImgref": "${target_imgref}",
  "composeFsBackend": ${composefs_backend},
  "bootloader": "${bootloader}",
  "hostname": "tunaos-e2e",
  "encryption": ${encryption_json},
${user_json}
  "flatpaks": []
}
EOF
	echo "==> Uploading fisherman recipe..."
	"${scp_cmd[@]}" "$RECIPE_LOCAL" "${GUEST_SCP_DEST}:${GUEST_HOME}/e2e-recipe.json"

	# ── Swap on, before anything allocates ───────────────────────────────
	# See SWAP_DISK: podman's copy of the exported OCI layout into the
	# install-time scratch store allocates on the order of the image size,
	# and a live guest has no swap at all, so the OOM killer takes podman
	# and fisherman reports the install as `signal: killed`. Give the kernel
	# somewhere to page those cold buffers before fisherman starts.
	#
	# Best-effort by design: a guest without the disk (an older ISO booted by
	# hand, a future topology change) should still install, just with the old
	# no-swap headroom. Never write this into the guest's fstab: the disk is
	# attached to the install boot only.
	echo "==> Enabling guest swap on ${SWAP_DISK_BYID}..."
	"${ssh_cmd[@]}" "sudo sh -c 'test -b ${SWAP_DISK_BYID} && mkswap -L tunaos-e2e-swap ${SWAP_DISK_BYID} >/dev/null && swapon ${SWAP_DISK_BYID}' && free -m" ||
		echo "WARN: guest swap not enabled (continuing without it)"

	start_guest_heartbeat

	# fisherman treats /etc/bootc-installer/live-iso-mode as "this media embeds
	# its install source" and then REQUIRES /etc/bootc-installer/media-input.json
	# (the receipt tacklebox's offline-media path writes), failing with
	# `local_source_unavailable` before touching the disk. customize-live.sh
	# writes the marker on every live ISO, but the dev ISO built through the
	# container-store payload path carries no receipt. This recipe names its
	# image explicitly and the offline store is discovered separately, so with
	# no receipt on the guest drop the marker for this run only.
	echo "==> Checking live-iso-mode marker has its media-input.json receipt..."
	"${ssh_cmd[@]}" "if sudo test -e /etc/bootc-installer/live-iso-mode && ! sudo test -s /etc/bootc-installer/media-input.json; then echo 'live-iso-mode set without media-input.json: removing the marker for this E2E install'; sudo rm -f /etc/bootc-installer/live-iso-mode; fi" ||
		echo "WARN: could not check the live-iso-mode marker (continuing)"

	e2e_phase "Running fisherman ${GUEST_HOME}/e2e-recipe.json..."
	# Bound with `timeout` as a safety net; the image is already local at
	# this point so this should only cover the actual install steps, not a
	# network pull.
	#
	# 1800s was too tight for the largest images. bonito:kde is 9.1 GB in 64
	# layers, and `bootc install to-filesystem` writing that into an encrypted
	# xfs volume inside a nested QEMU guest ran for 25 minutes and was still
	# going when the timer fired — no stall, just a big image on slow virtual
	# storage. Raised, and overridable for a cell that legitimately needs more.
	# Record WHICH fisherman is about to run. Each desktop ships its own
	# org.tunaos.Installer* flatpak, each bundling its own fisherman build,
	# and the pins move independently — so "the installer" is not one thing
	# across flavours. MEASURED: a marlin:cosmic install died at step 9/10 on
	# `writing hostname: finding deployment dir`, fixed in fisherman 36902966
	# months earlier; the cosmic/niri/xfce flatpaks bundled 35c8f6f1
	# (2026-07-31) while kde bundled 027fa25c (2026-08-29). Establishing that
	# took mounting both ISOs and running `go version -m` on the binaries.
	# Go stamps the revision into the binary as plain text, so `grep -a` reads
	# it with no go toolchain and no `strings` in the guest. One line here
	# turns that archaeology into a grep of the evidence log.
	local fisherman_rev
	fisherman_rev="$("${ssh_cmd[@]}" "grep -aoE 'vcs\\.revision=[0-9a-f]{40}|vcs\\.time=[0-9TZ:-]{20}' /usr/local/bin/fisherman 2>/dev/null | sort -u | tr '\\n' ' '" 2>/dev/null || true)"
	echo "TUNAOS_LUKS_E2E_FISHERMAN ${fisherman_rev:-<unstamped or unreadable>}" | tee -a "${SERIAL_LOG}"

	local install_timeout="${TUNAOS_E2E_INSTALL_TIMEOUT:-3600}"
	timeout "$install_timeout" "${ssh_cmd[@]}" "sudo /usr/local/bin/fisherman ${GUEST_HOME}/e2e-recipe.json 2>&1" 2>&1 | tee -a "${SERIAL_LOG}" || {
		rc=$?
		if [[ $rc -eq 0 ]]; then
			true
		elif [[ $rc -eq 124 ]]; then
			# Do NOT name a cause here. This used to read "(likely a stalled
			# podman pull)", directly contradicting the comment above saying
			# the image is already local — and it sent the bonito:kde
			# investigation looking for a network problem that did not exist.
			# The install's own progress lines are the evidence; print the
			# last one instead of guessing.
			echo "ERROR: fisherman install timed out after ${install_timeout}s"
			echo "       last progress line from the guest:"
			grep -E '"type":"(step|substep)"' "${SERIAL_LOG}" | tail -1 |
				sed 's/^/         /' || echo "         (none recorded)"
			echo "       If that line shows work in flight, the image is too big for the"
			echo "       budget — raise TUNAOS_E2E_INSTALL_TIMEOUT. If it is unchanged from"
			echo "       minutes earlier, it is a genuine stall."
			return 3
		else
			echo "ERROR: fisherman install failed (exit $rc)"
			return 3
		fi
	}

	# Install is done; stop the heartbeat so it cannot bleed into the serial
	# log the passphrase gate greps. On the failure paths above we return
	# without this: the VM is torn down there anyway, and a heartbeat that
	# keeps printing right up to the shutdown is the evidence we came for.
	"${ssh_cmd[@]}" "sudo pkill -f tunaos-e2e-heartbeat" >/dev/null 2>&1 || true

	if [[ "$PLAIN" -eq 1 ]]; then
		# The plain leg must be genuinely unencrypted. A LUKS header here
		# would mean the recipe fell back to encryption, and the no-prompt
		# boot below would then prove the wrong thing. Require the probe to
		# return an explicit zero: an unreadable disk is not evidence of a
		# plain install.
		local plain_luks
		# grep -c prints 0 and exits 1 when nothing matches; keep that
		# output as the explicit zero instead of treating it as a failure.
		plain_luks="$("${ssh_cmd[@]}" "sudo lsblk -prno FSTYPE /dev/vda 2>/dev/null | grep -c crypto_LUKS" 2>/dev/null || true)"
		if [[ ! "$plain_luks" =~ ^[0-9]+$ ]]; then
			echo "ERROR: plain install could not be inspected for a crypto_LUKS partition" >&2
			record_qualification "TUNAOS_PLAIN_QUALIFY stage=install status=fail reason=encrypted-header-unverified"
			return 3
		fi
		if [[ "$plain_luks" -ne 0 ]]; then
			echo "ERROR: plain install unexpectedly contains a crypto_LUKS partition" >&2
			record_qualification "TUNAOS_PLAIN_QUALIFY stage=install status=fail reason=encrypted-header"
			return 3
		fi
		record_qualification "TUNAOS_PLAIN_QUALIFY stage=install encrypted_header=no"
	fi
	if [[ "$LUKS" -eq 1 ]]; then
		# Verify against the resulting disk state, not fisherman's log text —
		# robust to log-format changes and catches a silent fallback to an
		# unencrypted layout that would still boot and pass the checks below.
		# TAP-style check script (scripts/e2e-luks-checks.sh, using the
		# check()/print_summary() helpers in scripts/lib/e2e-assert.sh)
		# uploaded and run over SSH, pattern borrowed from frostyard/snosi's
		# tiered on-VM test scripts.
		local script_dir
		script_dir="$(dirname "${BASH_SOURCE[0]}")"
		"${scp_cmd[@]}" "${script_dir}/lib/e2e-assert.sh" "${GUEST_SCP_DEST}:${GUEST_HOME}/e2e-assert.sh"
		"${scp_cmd[@]}" "${script_dir}/e2e-luks-checks.sh" "${GUEST_SCP_DEST}:${GUEST_HOME}/e2e-luks-checks.sh"
		local luks_check_output
		luks_check_output=$("${ssh_cmd[@]}" "TEST_LIB_DIR=${GUEST_HOME} bash ${GUEST_HOME}/e2e-luks-checks.sh" 2>&1) || true
		echo "$luks_check_output" | tee -a "$LUKS_EVIDENCE_LOG"

		if echo "$luks_check_output" | grep -q "^ok - installed disk has a crypto_LUKS partition"; then
			record_luks_evidence "TUNAOS_LUKS_E2E_ENCRYPTED_DISK_CONFIRMED"
		else
			echo "ERROR: installed disk has no crypto_LUKS partition"
			return 3
		fi
		if echo "$luks_check_output" | grep -q "^ok - LUKS header has a systemd-tpm2 enrollment token"; then
			record_luks_evidence "TUNAOS_LUKS_E2E_TPM_ENROLLMENT_CONFIRMED"
		else
			# TPM2 auto-unlock is a POST-INSTALL step by design, not the
			# installer's job: systemd-cryptenroll seals to PCRs (7+14) that
			# only exist on the real installed+booted system, so install-time
			# enrollment seals against the wrong state (same model as
			# ublue-os-luks / Fedora Silverblue; bootc-dev/bootc#421). fisherman
			# produces a passphrase-encrypted disk (confirmed above); the owner
			# opts into TPM via `ujust enable-luks-tpm2`. Don't fail install
			# verification on the (correct) absence of an install-time token.
			echo "NOTE: no systemd-tpm2 token yet — TPM auto-unlock is post-install (ujust enable-luks-tpm2)."
		fi
	fi

	# The installed boot must be the one a user gets: `rhgb quiet` and no serial
	# console. The passphrase prompt is painted by Plymouth and observed on the
	# framebuffer, not forced onto serial with console=ttyS0/plymouth.enable=0
	# (tunaOS#4090). The E2E journal karg stays for diagnostics.
	append_installed_serial_kargs

	echo "==> fisherman install complete. Shutting down..."
	poweroff_and_wait_vm

	# The installed-boot gate must never match a marker emitted by the live
	# environment. Preserve the first boot as separate evidence and give QEMU a
	# fresh serial log for the disk boot.
	mv -f "$SERIAL_LOG" "$LIVE_SERIAL_LOG"
	: >"$SERIAL_LOG"

	# ── LUKS passphrase gate ─────────────────────────────────────────────
	# The gate is: the encrypted root unlocks with the install PASSPHRASE and
	# reaches userspace. That is fisherman's job and works on every variant.
	# TPM2 auto-unlock is a SEPARATE, post-install, per-variant test (it seals
	# to PCRs that only exist on the installed system — see docs/LUKS-TPM.md),
	# so it is NOT gated here (see TUNAOS_E2E_VERIFY_TPM_AUTOUNLOCK below for
	# the opt-in that does gate it). Boot with a serial socket and inject the
	# passphrase at the cryptsetup prompt; reaching login proves the unlock.
	if [[ "$PLAIN" -eq 1 && "${TUNAOS_E2E_QUALIFY_PLAIN:-0}" -eq 1 ]]; then
		# Plain acceptance path: no passphrase prompt on either boot, GUI
		# login, the same installed identity and a distinct boot id.
		run_qualified_plain_campaign
		return $?
	fi
	if [[ "$LUKS" -eq 1 && "${TUNAOS_E2E_QUALIFY_ENCRYPTED:-0}" -eq 1 ]]; then
		# Acceptance path: ISO detached, guest egress disabled, Plymouth kept,
		# the real passphrase prompt observed on screen, and a GUI login on
		# both cold and warm boots. No serial prompt/typing, no karg edits.
		run_qualified_luks_campaign
		return $?
	fi
	if [[ "$LUKS" -eq 1 ]]; then
		e2e_phase "LUKS passphrase gate: booting installed disk, injecting passphrase, expecting login..."
		local FB_SERIAL="${OUTPUT_DIR}/installed-serial.sock"
		rm -f "$FB_SERIAL"
		# A TPM IS needed on THIS boot (tunaOS#680): fisherman#48 stages a
		# ConditionFirstBoot oneshot that enrolls systemd-cryptenroll
		# --tpm2-device=auto against the REAL installed system's PCR 7 —
		# measured during exactly this boot, which is the whole point (the
		# old install-time enrollment sealed against the live ISO's PCR 7
		# instead, and never unsealed on the installed system — tunaOS#679/
		# #680). Without a TPM attached here, that oneshot has nothing to
		# enroll against and TUNAOS_E2E_VERIFY_TPM_AUTOUNLOCK's later boot
		# would only ever see the passphrase prompt.
		#
		# The install-phase swtpm has already exited — it dies when its own
		# QEMU (fisherman's install VM, just powered off above) disconnects
		# — so it must be restarted against the SAME state dir, exactly like
		# run_install_generic's TPM auto-unlock gate does.
		local tpid
		tpid=$(cat "$TPM_PIDFILE" 2>/dev/null || true)
		if [[ -z "$tpid" ]] || ! kill -0 "$tpid" 2>/dev/null; then
			echo "==> Restarting swtpm with preserved state for the first installed boot..."
			start_swtpm keep || return 77
		fi
		#
		# bootindex=0 on the disk (see also boot_installed) is what makes
		# "boot the thing we just installed" deterministic. Both boots share
		# one OVMF_VARS file, so the installed boot inherits the BootOrder
		# the live-ISO boot left behind, including OVMF's "EFI Internal
		# Shell" entry. An install that writes an EFI variable of its own
		# (bootupd/grub2 variants call efibootmgr, which prepends) lands
		# ahead of the shell and boots; an install that cannot (sailfin:
		# bootctl skips efivars inside the install container) is left with
		# only the auto-enumerated disk option, which BDS appends *after*
		# the shell, so the firmware drops to `Shell>` and the passphrase
		# prompt never appears (run 30732193680). bootindex publishes a
		# QEMU fw_cfg boot order that OVMF applies over the stale NVRAM,
		# putting this disk first and leaving the shell as the last resort.
		reset_qemu_sockets
		# The installed boot has had no port forward at all: nothing ever
		# needed to talk to it. The greeter-login phase does — it is the
		# `pgrep -u <user> -x <compositor>` check that separates a drawn
		# greeter from a running session — so give it one when that phase will
		# run, and not otherwise. The live VM is powered down by here, so
		# SSH_PORT is free; adding the forward unconditionally would only
		# create a way for QEMU to fail to start on a busy port.
		local INSTALLED_HOSTFWD=""
		[[ "${TUNAOS_E2E_SESSION_LOGIN:-0}" -eq 1 ]] &&
			INSTALLED_HOSTFWD=",hostfwd=tcp::${SSH_PORT}-:22"

		# shellcheck disable=SC2086  # TPM_ARGS is intentionally word-split (empty unless --luks)
		"$QEMU" -smbios type=1,product=tunaos-countme-disabled -name "tunaos-iso-e2e-installed" -machine "$QEMU_MACHINE" -cpu "$CPU_ARG" \
			"${E2E_CREDENTIAL_ARGS[@]}" \
			-accel "$ACCEL" -m "$MEMORY" -smp "$CPUS" \
			${TPM_ARGS} \
			-drive "if=pflash,format=raw,readonly=on,file=${UEFI_CODE}" \
			-drive "if=pflash,format=raw,file=${OVMF_VARS}" \
			-drive "if=none,id=disk,file=${INSTALL_DISK},format=qcow2" \
			-device virtio-blk-pci,drive=disk,bootindex=0 \
			-netdev "user,id=net0${INSTALLED_HOSTFWD}" -device virtio-net-pci,netdev=net0 \
			-monitor "unix:${MONITOR_SOCK},server,nowait" \
			-serial "unix:${FB_SERIAL},server,nowait" \
			"${QEMU_GPU_ARGS[@]}" -pidfile "$QEMU_PIDFILE" -daemonize || {
			# Without this the launch failure is a bare qemu message and a
			# `set -e` exit, which is how run 31140233496 reported a pidfile
			# collision as an unexplained "exit code 1" with no ERROR line to
			# search for. Name it, and name the usual reason.
			echo "ERROR: QEMU would not start for the LUKS passphrase gate (message above)" >&2
			echo "       A 'cannot lock pid file' there means the install VM outlived" >&2
			echo "       poweroff_and_wait_vm and still holds ${QEMU_PIDFILE}." >&2
			return 5
		}
		if [[ "${TUNAOS_E2E_VISUAL_JOURNEY:-0}" -eq 1 ]]; then
			# Freeze/stop the existing recorder and all owned capture children
			# BEFORE any unlock/authentication key. Only actual pre-secret boot
			# frames are sampled; observers are never resumed into secret entry.
			python3 "${SCRIPT_DIR}/install-checkpoints.py" "$OUTPUT_DIR" \
				--variant "$VARIANT" --flavor "$FLAVOR" --journey-stage boot || return 9
			: >"${OUTPUT_DIR}/.visual-secret-entry-active"
		fi
		# The install timelapse shares the QEMU monitor. Stop it before any
		# unlock key exists: its screendumps would otherwise photograph secret
		# entry, which the screen gate deliberately never does.
		if [[ -n "${TIMELAPSE_DIR:-}" ]]; then
			bash "${SCRIPT_DIR}/record-timelapse.sh" stop "$TIMELAPSE_DIR" || true
		fi
		# The installed boot keeps Plymouth and its normal console: the
		# cryptsetup prompt is on the framebuffer, not serial. Drive it with
		# screendump/VNC + OCR and HMP sendkey. The passphrase goes to the
		# helper on stdin (never argv), a wrong passphrase is typed first and
		# must be rejected, and no observer captures while a secret is typed
		# (tunaOS#4090). TUNAOS_LUKS_NO_POWEROFF=1 leaves the guest up for the
		# installed-desktop capture and greeter-login phase below.
		local unlock_rc=0
		rm -rf "${OUTPUT_DIR}/luks-cold-screen"
		TUNAOS_LUKS_NO_POWEROFF=1 \
			TUNAOS_LUKS_SCREEN_OUTPUT="${OUTPUT_DIR}/luks-cold-screen" \
			TUNAOS_LUKS_SCREEN_VNC="${OUTPUT_DIR}/vnc.sock" \
			TUNAOS_LUKS_SCREEN_WRONG_FIRST=1 \
			python3 "$(dirname "${BASH_SOURCE[0]}")/luks-first-boot.py" \
			"$FB_SERIAL" "$MONITOR_SOCK" --passphrase-stdin 900 300 \
			<<<"$E2E_LUKS_PASS" 2>&1 | tee "${OUTPUT_DIR}/installed-serial.log" || unlock_rc=$?
		if [[ "$unlock_rc" -ne 0 ]]; then
			echo "ERROR: encrypted disk did not unlock on screen / reach login"
			# No failure screenshot: the helper may have stopped mid-entry, and
			# the retained pre-entry frame in luks-cold-screen/ is the safe
			# diagnostic artifact.
			[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
			return 4
		fi
		if ! require_branded_screen_prompt "${OUTPUT_DIR}/installed-serial.log" cold; then
			[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
			return 4
		fi

		# This existing helper event is emitted only after sent/reached_login
		# checks, including its NO_POWEROFF early-return path. It is helper output,
		# not a synthetic marker injected into guest serial.
		if [[ "${TUNAOS_E2E_VISUAL_JOURNEY:-0}" -eq 1 ]]; then
			if ! grep -Fqx '>>> leaving the guest running for the caller'\''s session phase' \
				"${OUTPUT_DIR}/installed-serial.log"; then
				echo "ERROR: visual journey could not observe helper unlock success" >&2
				return 4
			fi
			# Keep the guard armed until logind proves the active graphical GDM
			# session; that adapter observation, not this message, permits capture.
			python3 "${SCRIPT_DIR}/install-checkpoints.py" "$OUTPUT_DIR" \
				--variant "$VARIANT" --flavor "$FLAVOR" --journey-stage pre-auth || return 9
		fi
		# ── Photograph the installed desktop, BEFORE killing the guest ────
		# The desktop contract's liveness test is `systemctl is-active
		# display-manager.service`, which for niri resolves to greetd — so it
		# passes whenever greetd is ACTIVE, whether or not the greeter ever
		# draws a pixel. That is instrumentation, not proof, and it is exactly
		# how run 29645108966 reported a green gate over a black console.
		# A framebuffer capture is the cheapest thing that can contradict it.
		#
		# Ordering matters three times: luks-first-boot.py only returns after
		# its 300s post-login drain, so by here the session has had time to
		# come up; the guest is still running because TUNAOS_LUKS_NO_POWEROFF=1
		# above deferred the powerdown; and the powerdown and kill below destroy
		# the only surface there is to capture.
		screenshot "installed-desktop" || true
		local _shot="absent"
		SCREENSHOT_STDDEV=""
		if screenshot_sane "installed-desktop"; then
			_shot="drawn"
		elif [[ -s "${OUTPUT_DIR}/installed-desktop.png" || -s "${OUTPUT_DIR}/installed-desktop.ppm" ]]; then
			# A capture exists but did not clear the floor. Only call that
			# "blank" if it was actually measured — without ImageMagick
			# screenshot_sane declines to judge, and recording that refusal as
			# a blank screen would invent a product failure out of a missing
			# host package.
			if [[ -n "$SCREENSHOT_STDDEV" ]]; then
				_shot="blank"
			else
				_shot="unmeasured"
			fi
		fi
		# ── Log in at the greeter, before the guest is killed ─────────────
		# Everything above proves the disk unlocked and something drew. This is
		# the step that separates a drawn greeter from a running session, and
		# it needs the live guest — one line down there is no surface and no
		# sshd left to ask. TUNAOS_E2E_SESSION_LOGIN=0 opts out.
		if [[ "${TUNAOS_E2E_SESSION_LOGIN:-0}" -eq 1 ]]; then
			local _sess_rc=0
			run_installed_session_login || _sess_rc=$?
			if [[ "$_sess_rc" -ne 0 ]]; then
				monitor_cmd "system_powerdown" || true
				sleep 8
				[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
				return "$_sess_rc"
			fi
		fi
		# The graceful powerdown luks-first-boot.py skipped on our behalf
		# (TUNAOS_LUKS_NO_POWEROFF=1), so swtpm state and LUKS metadata still
		# flush cleanly before the kill.
		monitor_cmd "system_powerdown" || true
		sleep 8
		[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
		record_luks_evidence "TUNAOS_LUKS_E2E_PASS encrypted=1 passphrase_unlock=1 installed_boot=1"

		# `drawn` means SOMETHING rendered — not that this desktop's session is
		# up. A greetd greeter that draws, or a text login prompt, clears the
		# same stddev floor. So this closes the black-console hole and leaves
		# the greeter-drew-but-no-session hole open; the installed system has
		# no SSH, so the `pgrep -x <compositor>` discriminator the live path
		# uses (installer-smoke.yml) is not available here. Score accordingly.
		record_luks_evidence \
			"TUNAOS_LUKS_E2E_INSTALLED_SCREENSHOT rendered=${_shot} stddev=${SCREENSHOT_STDDEV:-na} fatal=0"

		# ── Desktop contract on the INSTALLED system ──────────────────
		# Recorded as its own evidence line, NOT folded into the line above:
		# the workflow gate is `grep -qx 'TUNAOS_LUKS_E2E_PASS encrypted=1
		# passphrase_unlock=1 installed_boot=1'` -- exact-match and anchored,
		# so appending a field would turn every currently-green LUKS cell red
		# on a string mismatch, across every variant and several sessions'
		# work.
		#
		# FATAL as of this commit. The rule the earlier revision set for
		# itself was "get one named run first, then gate on it", because a
		# red result would otherwise be ambiguous between "the desktop does
		# not come up" and "the harvest is wrong". That run now exists twice,
		# on two different families and package managers:
		#
		#   gurnard:pantheon (31232163933)  desktop_contract=ok  apt/lightdm
		#   grouper:xfce     (31232166865)  desktop_contract=ok  apt/lightdm
		#
		# and the harvest was proven in the same arc by its failures: it
		# reported dm_inactive with the DM's own journal tail while lightdm
		# was genuinely crash-looping (#1073), and flipped to ok once the
		# missing X server was installed (#1086). It measures what it claims.
		local _dc="absent"
		if grep -q "LUKS_FIRST_BOOT_DESKTOP_CONTRACT=ok" "${OUTPUT_DIR}/installed-serial.log" 2>/dev/null; then
			_dc="ok"
		elif grep -q "LUKS_FIRST_BOOT_DESKTOP_CONTRACT=fail" "${OUTPUT_DIR}/installed-serial.log" 2>/dev/null; then
			_dc="fail"
		fi
		record_luks_evidence "TUNAOS_LUKS_E2E_DESKTOP_CONTRACT desktop_contract=${_dc} fatal=1"
		case "$_dc" in
		ok) echo "==> Desktop contract PASSED on the installed encrypted system" ;;
		fail)
			echo "WARNING: desktop contract FAILED on the installed system:" >&2
			grep -a "TUNAOS_DESKTOP_CONTRACT_FAIL" "${OUTPUT_DIR}/installed-serial.log" | tr -d '\r' >&2 || true
			;;
		*) echo "WARNING: no desktop contract marker on the installed system (DM likely never started)" >&2 ;;
		esac

		# ── Pixel gate: "DM active" must become "something actually drew" ──
		# All the evidence above this line already exists on every run — the
		# stddev-measured screenshot and the timelapse frames — but it was
		# recorded fatal=0 and gated nothing, which is how a black console
		# shipped under a green cell (run 29645108966). pixel_gate
		# (scripts/lib/pixel-gate.sh) turns the measurable cases into a
		# verdict and names the unmeasurable ones (virgl, no ImageMagick)
		# instead of silently passing them.
		#
		# Stop the timelapse NOW rather than leaving it to cleanup_vm's EXIT
		# trap: the gate needs frame-count.txt while the verdict is being
		# decided. stop is idempotent (the pidfile is consumed; a second
		# assemble recounts the same frames), so cleanup's later stop stays
		# harmless.
		local _frames="" _pixel_line="" _pixel_rc=0
		if [[ -n "${TIMELAPSE_DIR:-}" ]]; then
			bash "${SCRIPT_DIR}/record-timelapse.sh" stop "$TIMELAPSE_DIR" || true
			_frames="$(cat "${TIMELAPSE_DIR}/frame-count.txt" 2>/dev/null || true)"
		fi
		_pixel_line="$(pixel_gate "$_shot" "${SCREENSHOT_STDDEV:-}" "$_frames" "${QEMU_NEEDS_VNC_SURFACE:-0}" "$_dc")" || _pixel_rc=$?
		record_luks_evidence "$_pixel_line"
		if [[ "$_pixel_rc" -ne 0 ]]; then
			if [[ "${TUNAOS_PIXEL_GATE:-1}" == "1" ]]; then
				echo "ERROR: pixel gate FAILED — the encrypted install unlocked and reached" >&2
				echo "       login, but nothing provably rendered (${_pixel_line})." >&2
				echo "       The screenshot and timelapse artifacts are the evidence;" >&2
				echo "       TUNAOS_PIXEL_GATE=0 downgrades this to advisory." >&2
				return 6
			fi
			echo "::warning::pixel gate failed but TUNAOS_PIXEL_GATE=0 — advisory only (${_pixel_line})"
		fi

		# ── Desktop contract verdict ──────────────────────────────────
		# Checked HERE, after the pixel gate, for two reasons. Both evidence
		# lines land on every run regardless of outcome — returning earlier
		# would drop TUNAOS_LUKS_E2E_PIXEL_GATE from exactly the artifacts
		# someone debugging a contract failure needs. And this is the
		# placement that closes the hole the pixel gate cannot see: a greeter
		# that draws clears the stddev floor and passes the pixel gate, while
		# the in-guest contract still reports no session (the
		# greeter-drew-but-no-session case named in the screenshot comment
		# above). That case reaches this line with _pixel_rc=0.
		if [[ "$_dc" != "ok" ]]; then
			if [[ "${TUNAOS_DESKTOP_CONTRACT:-1}" == "1" ]]; then
				echo "ERROR: desktop contract FAILED on the installed system" >&2
				echo "       (desktop_contract=${_dc}) — the encrypted install booted, but the" >&2
				echo "       guest's own DM/session assertions did not pass. installed-serial.log" >&2
				echo "       carries the dm_diag detail; TUNAOS_DESKTOP_CONTRACT=0 downgrades" >&2
				echo "       this to advisory." >&2
				return 7
			fi
			echo "::warning::desktop contract ${_dc} but TUNAOS_DESKTOP_CONTRACT=0 — advisory only"
		fi

		echo "==> LUKS passphrase gate PASSED for ${VARIANT:-}:${FLAVOR:-}"

		# ── Opt-in: TPM2 auto-unlock verification (tunaOS#680) ──────────
		# The passphrase gate above proves fisherman's install-time
		# encryption works; it does NOT prove the first-boot enrollment
		# oneshot (fisherman#48) actually seals a working key, because it
		# never boots the disk a second time. luks-first-boot.py's own
		# docstring says as much: "The SECOND boot (driven by iso-e2e.sh)
		# then proves TPM auto-unlock: no passphrase prompt" — that second
		# boot did not exist until this block. docs/LUKS-TPM.md's variant
		# table has read "_pending E2E_" for TPM2 auto-unlock on every
		# variant because of exactly this gap.
		#
		# Opt-in (default off) rather than folded into the gate above: the
		# passphrase gate alone already runs on every {variant, flavor} cell
		# with build_image=true (luks-e2e.yml's monthly sweep), and a third
		# boot per cell is real added cost + a new failure mode across ~50
		# cells at once. docs/LUKS-TPM.md already describes this as "the
		# per-variant TPM-enrollment test", run separately — this flag is
		# that test, callable from the same harness instead of a
		# reimplementation. A maintainer can wire it into luks-e2e.yml (a
		# workflow_dispatch boolean, or its own scheduled job over a smaller
		# variant set) once satisfied with the added runtime.
		if [[ "${TUNAOS_E2E_VERIFY_TPM_AUTOUNLOCK:-0}" == "1" ]]; then
			e2e_phase "TPM auto-unlock verification: rebooting the installed disk with no passphrase..."
			local tpid2
			tpid2=$(cat "$TPM_PIDFILE" 2>/dev/null || true)
			if [[ -z "$tpid2" ]] || ! kill -0 "$tpid2" 2>/dev/null; then
				echo "==> Restarting swtpm with preserved state for the TPM auto-unlock boot..."
				start_swtpm keep || return 77
			fi
			# The installed boot has no serial getty: its runtime checks write
			# TUNAOS_DESKTOP_CONTRACT_* and identity/boot-id markers directly to
			# /dev/ttyS0. Observe-only screen mode reads the framebuffer too:
			# a passphrase prompt means the TPM did not unlock, while root on
			# serial first means it did (tunaOS#4090).
			local TPM_FB_SERIAL="${OUTPUT_DIR}/installed-tpm-autounlock-serial.sock"
			rm -f "$TPM_FB_SERIAL"
			reset_qemu_sockets
			# shellcheck disable=SC2086  # TPM_ARGS is intentionally word-split (empty unless --luks)
			"$QEMU" -smbios type=1,product=tunaos-countme-disabled -name "tunaos-iso-e2e-installed" -machine "$QEMU_MACHINE" -cpu "$CPU_ARG" \
				"${E2E_CREDENTIAL_ARGS[@]}" \
				-accel "$ACCEL" -m "$MEMORY" -smp "$CPUS" \
				${TPM_ARGS} \
				-drive "if=pflash,format=raw,readonly=on,file=${UEFI_CODE}" \
				-drive "if=pflash,format=raw,file=${OVMF_VARS}" \
				-drive "if=none,id=disk,file=${INSTALL_DISK},format=qcow2" \
				-device virtio-blk-pci,drive=disk,bootindex=0 \
				-netdev "user,id=net0" -device virtio-net-pci,netdev=net0 \
				-monitor "unix:${MONITOR_SOCK},server,nowait" \
				-serial "unix:${TPM_FB_SERIAL},server,nowait" \
				"${QEMU_GPU_ARGS[@]}" -pidfile "$QEMU_PIDFILE" -daemonize || {
				echo "ERROR: QEMU would not start for the TPM auto-unlock verification boot" >&2
				record_luks_evidence "TUNAOS_LUKS_E2E_TPM_AUTOUNLOCK_FAILED reason=qemu-launch"
				return 5
			}
			local tpm_rc=0
			rm -rf "${OUTPUT_DIR}/tpm-autounlock-observation"
			TUNAOS_LUKS_SCREEN_OUTPUT="${OUTPUT_DIR}/tpm-autounlock-observation" \
				TUNAOS_LUKS_SCREEN_VNC="${OUTPUT_DIR}/vnc.sock" \
				TUNAOS_LUKS_SCREEN_OBSERVE_ONLY=1 \
				python3 "$(dirname "${BASH_SOURCE[0]}")/luks-first-boot.py" \
				"$TPM_FB_SERIAL" "$MONITOR_SOCK" --passphrase-stdin "$TIMEOUT" 0 \
				<<<"$E2E_LUKS_PASS" >"${OUTPUT_DIR}/installed-tpm-autounlock-serial.log" 2>&1 || tpm_rc=$?
			screenshot "installed-tpm-autounlock" || true
			[[ -s "$QEMU_PIDFILE" ]] && kill "$(cat "$QEMU_PIDFILE")" 2>/dev/null || true
			: >"$SERIAL_LOG"
			if [[ "$tpm_rc" -eq 0 ]]; then
				echo "==> TPM auto-unlock verification PASSED — no passphrase prompt, root reached"
				record_luks_evidence "TUNAOS_LUKS_E2E_TPM_AUTOUNLOCK_CONFIRMED"
			else
				local reason="no-root"
				[[ "$tpm_rc" -eq 4 ]] && reason="passphrase-still-required"
				echo "ERROR: TPM auto-unlock verification FAILED (${reason}) — see installed-tpm-autounlock-serial.log" >&2
				record_luks_evidence "TUNAOS_LUKS_E2E_TPM_AUTOUNLOCK_FAILED reason=${reason}"
				return 8
			fi
		fi

		return 0
	fi

	e2e_phase "Booting installed system..."
	# Boot from the install disk (remove cdrom). bootindex=0 overrides the
	# BootOrder the live-ISO boot left in the shared OVMF_VARS; see the
	# LUKS passphrase gate above for why the shell wins without it.
	# shellcheck disable=SC2086  # TPM_ARGS is intentionally word-split (empty unless --luks)
	reset_qemu_sockets
	"$QEMU" \
		-smbios type=1,product=tunaos-countme-disabled \
		"${E2E_CREDENTIAL_ARGS[@]}" \
		-name "tunaos-iso-e2e-installed" \
		-machine "$QEMU_MACHINE" \
		-cpu "$CPU_ARG" \
		-accel "$ACCEL" \
		-m "$MEMORY" \
		-smp "$CPUS" \
		${TPM_ARGS} \
		-drive "if=pflash,format=raw,readonly=on,file=${UEFI_CODE}" \
		-drive "if=pflash,format=raw,file=${OVMF_VARS}" \
		-drive "if=none,id=disk,file=${INSTALL_DISK},format=qcow2" \
		-device virtio-blk-pci,drive=disk,bootindex=0 \
		-netdev "user,id=net0,hostfwd=tcp::${SSH_PORT}-:22" \
		-device virtio-net-pci,netdev=net0 \
		-monitor "unix:${MONITOR_SOCK},server,nowait" \
		"${E2E_SERIAL_ARGS[@]}" \
		"${QEMU_GPU_ARGS[@]}" \
		-pidfile "$QEMU_PIDFILE" \
		-daemonize

	# Every ISO matrix cell is a desktop image. A boot prompt or multi-user
	# target is insufficient evidence: require the image's display-manager and
	# desktop-session contract before declaring the installed system healthy.
	local require_desktop_contract=1
	echo "==> Waiting for installed system to boot (up to 5 min)..."
	for _ in $(seq 1 60); do
		local installed_ready=0
		if [[ "$require_desktop_contract" -eq 1 ]]; then
			grep -qE "TUNAOS_DESKTOP_CONTRACT_(OK|FAIL)" "${SERIAL_LOG}" 2>/dev/null && installed_ready=1
		else
			grep -q "Reached target.*Graphical\|Reached target.*Multi-User\|login:" "${SERIAL_LOG}" 2>/dev/null &&
				installed_ready=1
		fi
		if [[ "$installed_ready" -eq 1 ]]; then
			echo "==> Installed system booted successfully!"
			record_luks_evidence "TUNAOS_LUKS_E2E_PASS encrypted=1 tpm_unlock=1 installed_boot=1 desktop_contract=${require_desktop_contract}"
			harvest_install_checks || return 1
			screenshot "30-installed"
			# VLM verification of installed system
			if command -v python3 &>/dev/null; then
				VLM_SCRIPT="$(dirname "${BASH_SOURCE[0]}")/desktop-verify.py"
				if [[ -f "$VLM_SCRIPT" ]]; then
					PNG="${OUTPUT_DIR}/30-installed.png"
					[[ -f "${OUTPUT_DIR}/30-installed.ppm" ]] && convert "${OUTPUT_DIR}/30-installed.ppm" "$PNG" 2>/dev/null || true
					[[ -f "$PNG" ]] && python3 "$VLM_SCRIPT" "$PNG" --mode desktop || true
				fi
			fi
			return 0
		fi
		sleep 5
	done

	echo "ERROR: installed system did not boot within timeout"
	return 4
}

# Capture the evidence hidden behind systemd's terse console failure. Disk
# images normally expose only systemd-ssh-generator's vsock listener, so this
# depends on boot_disk_image passing the VSOCK_ARGS prepared above. Keep the
# command broad enough to diagnose the first failed service rather than baking
# the current dbus hypothesis into the gate, while giving crash-looping core
# services their status, journal, and coredump metadata (#2326).
collect_disk_boot_diagnostics() {
	local out="${OUTPUT_DIR}/boot-diagnostics.txt"
	# Installed images generally have no liveuser/TCP sshd. Try their native
	# systemd vsock listener first; retain TCP as a fallback for custom disks.
	if [[ ${#VSOCK_ARGS[@]} -gt 0 ]] && check_ssh_vsock; then
		:
	elif ! check_ssh; then
		echo "WARNING: guest SSH unavailable; could not collect boot diagnostics" | tee "$out" >&2
		return 0
	fi

	echo "==> Collecting failed-unit status, boot journal, and coredump metadata over ${SSH_TRANSPORT} SSH..."
	"${GUEST_SSH[@]}" 'if [ "$(id -u)" -eq 0 ]; then exec sh -s; else exec sudo -n sh -s; fi' <<-'DIAGEOF' >"$out" 2>&1 || true
		echo '=== failed units ==='
		systemctl --failed --no-pager --full || true
		echo '=== dbus-broker status ==='
		systemctl status dbus-broker.service dbus.socket --no-pager --full || true

		# display-manager.service is an ALIAS -- a symlink to lightdm/gdm/sddm/
		# greetd. `systemctl status` follows it, but `journalctl -u` matches on
		# the literal unit name a message was logged under, which is always the
		# concrete one. So the status block below showed lightdm exiting 1 five
		# times on flounder:xfce while the journal section that would have said
		# WHY came back with only the dbus.socket line (2026-09-11).
		# Resolve the alias and ask for both names.
		dm="$(systemctl show -P Id display-manager.service 2>/dev/null || true)"
		[ -n "$dm" ] || dm=display-manager.service
		echo "=== display manager status (${dm}) ==="
		systemctl status "$dm" --no-pager --full || true

		# Every failed unit, not a hardcoded list: the unit that matters is the
		# FIRST one to fail, and which one that is differs per variant. The
		# named units above stay because they are the usual suspects and are
		# worth having even when they did not fail.
		echo '=== journal for every failed unit (this boot) ==='
		failed="$(systemctl --failed --no-legend --plain --no-pager 2>/dev/null | awk '{print $1}')"
		for unit in $failed; do
			echo "--- ${unit} ---"
			journalctl -b --no-pager -o short-precise -u "$unit" | tail -n 60 || true
		done

		echo '=== dbus/display-manager journal (this boot) ==='
		journalctl -b --no-pager -o short-precise \
			-u dbus-broker.service -u dbus.socket \
			-u display-manager.service -u "$dm" || true

		# Everything at error level, as a backstop: a unit that never reached
		# "failed" (it restart-loops, or a dependency was cancelled first)
		# leaves nothing in the loop above but does leave this.
		echo '=== priority<=err, this boot ==='
		journalctl -b --no-pager -o short-precise -p err | tail -n 80 || true

		echo '=== recent coredumps ==='
		# Debian images ship no systemd-coredump, so this whole block used to
		# emit three `sh: coredumpctl: not found` lines into the evidence and
		# nothing else. Say which it is.
		if command -v coredumpctl >/dev/null 2>&1; then
			coredumpctl --no-pager --no-legend list 2>&1 | tail -n 30 || true
			for exe in dbus-broker dbus-broker-launch; do
				echo "=== coredump info: ${exe} ==="
				coredumpctl --no-pager info "$exe" 2>&1 | tail -n 160 || true
			done
		else
			echo '(coredumpctl not installed on this image; no coredump metadata)'
		fi
	DIAGEOF
	cat "$out" >&2
}

# Boot a disk image (qcow2/raw) directly — used by --disk mode to verify
# installed/converted images (e.g. the qcow2 produced from a GHCR image
# before its tags are promoted). Reuses the same firmware/accel plumbing.
boot_disk_image() {
	local fmt="qcow2"
	[[ "$ISO_PATH" == *.raw || "$ISO_PATH" == *.img ]] && fmt="raw"
	e2e_phase "Booting disk image: ${ISO_PATH} (${fmt})"
	echo "==> Accel: ${ACCEL}, CPU: ${CPU_ARG}, MEM: ${MEMORY}M, CPUS: ${CPUS}"

	reset_qemu_sockets
	"$QEMU" \
		-smbios type=1,product=tunaos-countme-disabled \
		"${E2E_CREDENTIAL_ARGS[@]}" \
		-name "tunaos-disk-e2e" \
		-machine "$QEMU_MACHINE" \
		-cpu "$CPU_ARG" \
		-accel "$ACCEL" \
		-m "$MEMORY" \
		-smp "$CPUS" \
		-drive "if=pflash,format=raw,readonly=on,file=${UEFI_CODE}" \
		-drive "if=pflash,format=raw,file=${OVMF_VARS}" \
		-drive "if=none,id=disk,file=${ISO_PATH},format=${fmt}" \
		-device virtio-blk-pci,drive=disk \
		-netdev "user,id=net0,hostfwd=tcp::${SSH_PORT}-:22" \
		-device virtio-net-pci,netdev=net0 \
		-monitor "unix:${MONITOR_SOCK},server,nowait" \
		"${VSOCK_ARGS[@]}" \
		"${E2E_SERIAL_ARGS[@]}" \
		"${QEMU_GPU_ARGS[@]}" \
		-pidfile "$QEMU_PIDFILE" \
		-daemonize

	for _ in $(seq 1 30); do
		if [[ -s "$QEMU_PIDFILE" ]] && kill -0 "$(cat "$QEMU_PIDFILE")" 2>/dev/null; then
			echo "==> QEMU pid=$(cat "$QEMU_PIDFILE")"
			return 0
		fi
		sleep 1
	done
	echo "ERROR: QEMU failed to daemonize" >&2
	return 1
}

# ── Main ────────────────────────────────────────────────────────────────────

case "$MODE" in
disk)
	boot_disk_image || exit 1
	# Which contract proves the boot. Base images reach multi-user, not
	# graphical, so their marker is TUNAOS_BASE_CONTRACT_* (see --contract).
	DISK_CONTRACT="${DISK_CONTRACT:-desktop}"
	case "$DISK_CONTRACT" in
	desktop) CONTRACT_PREFIX="TUNAOS_DESKTOP_CONTRACT" ;;
	base) CONTRACT_PREFIX="TUNAOS_BASE_CONTRACT" ;;
	*)
		echo "ERROR: --contract must be 'desktop' or 'base', got '${DISK_CONTRACT}'" >&2
		exit 1
		;;
	esac
	e2e_phase "Waiting up to ${TIMEOUT}s for the ${DISK_CONTRACT} contract marker..."
	deadline=$(($(date +%s) + TIMEOUT))
	rc=2
	while (($(date +%s) < deadline)); do
		# QEMU exiting early means the image didn't boot at all.
		if [[ -f "$QEMU_PIDFILE" ]] && ! kill -0 "$(cat "$QEMU_PIDFILE")" 2>/dev/null; then
			echo "ERROR: VM exited during boot" >&2
			exit 1
		fi
		if grep -qE "${CONTRACT_PREFIX}_(OK|FAIL)" "$SERIAL_LOG" 2>/dev/null; then
			if grep -q "${CONTRACT_PREFIX}_OK" "$SERIAL_LOG" 2>/dev/null; then
				echo "==> ${DISK_CONTRACT} contract passed (serial)"
				rc=0
				if [[ "$DISK_CONTRACT" == desktop ]] &&
					base_contract_failed_on_serial "$SERIAL_LOG" "${BASE_CONTRACT_GRACE:-120}"; then
					echo "ERROR: the desktop contract passed, but the base contract FAILED on the same boot." >&2
					echo "       A desktop with no system bus is not a working desktop (tunaOS#2664)." >&2
					rc=1
				fi
				harvest_install_checks || rc=1
			else
				echo "ERROR: ${DISK_CONTRACT} contract FAILED:" >&2
				grep "${CONTRACT_PREFIX}_FAIL" "$SERIAL_LOG" | tr -d '\r' >&2
				rc=1
			fi
			break
		fi
		# An initramfs/emergency-shell signature is already a definitive boot
		# failure. No contract unit can run from there, so waiting out the full
		# marker deadline only hides the useful failure behind a 15-minute
		# timeout. This caught albacore:gnome-nvidia-hwe's /sysroot mount
		# failure in run 34095284957 roughly ten seconds into the guest boot.
		if boot_failed_on_serial; then
			echo "ERROR: ${DISK_CONTRACT} contract cannot run after the guest entered an emergency shell" >&2
			rc=1
			break
		fi
		sleep "${DISK_POLL_INTERVAL:-1}"
	done
	if [[ "$rc" -eq 2 ]]; then
		# The serial console reports only "See systemctl status". Preserve the
		# status and journal it points at while the failed guest is still alive.
		collect_disk_boot_diagnostics
	fi
	# Let the display manager finish drawing before capturing evidence.
	# Poll for paint instead of a fixed 30s sleep: under plain virtio-vga the
	# guest renders via llvmpipe and first paint can lag the contract marker
	# by minutes on a 2-4 vCPU runner (tunaOS#581). The verdict above already
	# came from the serial marker, so this is evidence work — a slow or absent
	# paint extends the run, it cannot fail it.
	wait_for_paint "10-ready" || true
	if [[ "$rc" -eq 2 ]]; then
		echo "ERROR: ${DISK_CONTRACT} contract marker was not emitted" >&2
		# Answer WHY in the job log itself, not only in an artifact a human
		# must download: every base Gate on 2026-08-18's nightlies timed out
		# with a painted VGA screen and this branch as the only in-log
		# evidence (sailfin run 32091072257, bonito-rawhide 32090947417).
		# An EMPTY serial log means the console karg routing is broken (the
		# markers went to the screen the Gate photographs); a serial log
		# with kernel printk but no marker means the contract unit itself
		# never ran or never reached the console. The tail makes the two
		# distinguishable at a glance.
		if [[ -s "$SERIAL_LOG" ]]; then
			echo "==> serial log captured $(wc -c <"$SERIAL_LOG") bytes; last 120 lines:" >&2
			tail -n 120 "$SERIAL_LOG" | sed 's/^/serial| /' >&2
		else
			echo "==> serial log is EMPTY — nothing reached ${SERIAL_LOG}: the guest's console= routing never targeted the serial port the Gate captures" >&2
		fi
	fi
	exit "$rc"
	;;
ready)
	boot_live_iso || exit 1
	sleep 5
	screenshot "00-boot"
	# NB: `&& rc=0 ||` keeps set -e from killing the script when the marker
	# never arrives — everything below (the 10-ready screenshot and the
	# screenshot-sanity fallback) MUST still run on that path; it's the
	# whole recovery story for serial-less kernels. A bare call here
	# historically aborted the script at exit 2 with only 00-boot captured.
	wait_for_ready && rc=0 || rc=$?
	# Poll for paint so the evidence screenshot — and the screenshot-sanity
	# fallback below, which re-measures the same file — sees the desktop
	# rather than a still-llvmpipe black frame (tunaOS#581). Bounded by
	# TBOX_E2E_PAINT_TIMEOUT; the serial marker, not pixels, stays the gate.
	wait_for_paint "10-ready" || true
	# Serial marker missing is expected when the guest kernel has no serial
	# console support; fall back to verifying the framebuffer actually
	# rendered a screen. Hard failures (blank/absent screenshot) stay fatal
	# so this exit code can gate publishing.
	if [[ "$rc" -ne 0 ]] && ! boot_failed_on_serial && screenshot_sane "10-ready"; then
		echo "::warning::readiness marker not seen on serial console; screenshot sanity check passed — treating as ready"
		rc=0
	fi
	# VLM vision verification (non-blocking)
	if command -v python3 &>/dev/null; then
		VLM_SCRIPT="$(dirname "${BASH_SOURCE[0]}")/desktop-verify.py"
		if [[ -f "$VLM_SCRIPT" ]]; then
			PNG="${OUTPUT_DIR}/10-ready.png"
			[[ -f "${OUTPUT_DIR}/10-ready.ppm" ]] && convert "${OUTPUT_DIR}/10-ready.ppm" "$PNG" 2>/dev/null || true
			[[ -f "$PNG" ]] && python3 "$VLM_SCRIPT" "$PNG" --mode desktop || true
		fi
	fi
	screenshot_compare "10-ready" || true
	if [[ "$rc" -eq 0 ]]; then
		run_checkpoint_asserts || rc=$?
	else
		run_checkpoint_asserts || true
	fi
	exit "$rc"
	;;
published)
	# ── Published/production media: no sshd, so drive the GUI ───────────────
	#
	# Everything else in this script reaches into the guest over SSH, which
	# production ISOs deliberately do not offer (40-services.sh disables sshd
	# unless ENABLE_SSHD=1). The practical consequence is that the LUKS gate,
	# the smoke checks and the installer GUI checks have only ever run against
	# DEV ISOs -- never against the artifact a user downloads. A published ISO
	# could regress in any of the ways this session fixed and no gate here
	# would notice.
	#
	# So: boot it, prove the live session actually painted, assert the
	# screen contract, then drive the installer with hardware key events
	# through the QEMU monitor. installer-walkthrough.py already does the
	# driving compositor-agnostically (sendkey + screendump + OCR); it simply
	# was never wired into this script.
	#
	# Readiness is judged by PIXELS, not the serial marker: production media
	# need not ship tunaos-live-ready.service, and waiting 900s for a marker
	# that is not coming is how this looked like a hang the first time.
	boot_live_iso || exit 1
	sleep 5
	screenshot "00-boot"
	rc=0
	if ! wait_for_paint "10-ready"; then
		echo "ERROR: live session never painted — nothing to drive" >&2
		screenshot_compare "10-ready" || true
		exit 2
	fi
	# "Painted" is not "booted". wait_for_paint only asks whether the frame is
	# non-blank, and a GRUB menu satisfies that easily — MEASURED on the
	# published gurnard-pantheon ISO, where 10-ready OCR'd to
	#
	#   gurnard-pantheon (live)
	#   Reboot Into Firmware Interface
	#   Boot in 1s.
	#
	# so the walkthrough then drove sendkey into a machine that was still
	# booting and reported a blank, unchanging screen. That is a false failure
	# manufactured by this gate, which is worse than no gate.
	#
	# So: keep re-capturing until the frame stops looking like a bootloader.
	# Bounded, and non-fatal on timeout — a slow boot should still be driven
	# and judged by the walkthrough, not abandoned here.
	boot_menu_re='Boot in|Reboot Into Firmware|GNU GRUB|Press .* to edit'
	settle_deadline=$((SECONDS + ${TUNAOS_PUBLISHED_BOOT_SETTLE:-240}))
	while ((SECONDS < settle_deadline)); do
		frame_txt=""
		if command -v tesseract &>/dev/null && command -v magick &>/dev/null; then
			ocr_tmp="${OUTPUT_DIR}/.pubocr.png"
			magick "${OUTPUT_DIR}/10-ready.ppm" -colorspace Gray "$ocr_tmp" 2>/dev/null &&
				frame_txt="$(tesseract "$ocr_tmp" stdout --psm 6 2>/dev/null || true)"
			rm -f "$ocr_tmp"
		fi
		# Two ways to be "not the bootloader", and only one of them means the
		# session arrived. A BLANK frame also has no bootloader text, so the
		# first version of this broke out of the loop the moment the screen
		# went black between GRUB and the compositor — turning "still booting"
		# into "ready" and handing the walkthrough a black screen. Require the
		# frame to be non-blank AS WELL as free of bootloader text.
		frame_sd="$(magick "${OUTPUT_DIR}/10-ready.ppm" -colorspace Gray \
			-format "%[fx:standard_deviation]" info: 2>/dev/null || echo 0)"
		if awk -v v="$frame_sd" 'BEGIN{exit !(v > 0.02)}' 2>/dev/null &&
			! grep -qiE "$boot_menu_re" <<<"$frame_txt"; then
			break
		fi
		echo "==> still on the bootloader; waiting for the session (${settle_deadline}s cap)"
		sleep 15
		wait_for_paint "10-ready" || true
	done
	echo "==> live session painted; asserting the screen contract"
	run_checkpoint_asserts || rc=$?

	# Drive the installer. Non-fatal by default because a published ISO whose
	# desktop is fine but whose installer regressed is a different verdict
	# from one that never booted, and both are worth reporting separately.
	walkthrough="${SCRIPT_DIR}/installer-walkthrough.py"
	if [[ -f "$walkthrough" ]] && command -v python3 &>/dev/null; then
		echo "==> Driving the installer through the QEMU monitor (no SSH)"
		wt_rc=0
		python3 "$walkthrough" "$MONITOR_SOCK" "${OUTPUT_DIR}/walkthrough" \
			"${TUNAOS_PUBLISHED_STEPS:-6}" "${FLAVOR:-de}" |
			tee -a "${SERIAL_LOG}" || wt_rc=$?
		if [[ "$wt_rc" -ne 0 ]]; then
			echo "::warning::installer walkthrough reported ${wt_rc} failure(s) for ${VARIANT:-?}:${FLAVOR:-?}"
			[[ "${TUNAOS_PUBLISHED_STRICT:-0}" -eq 1 ]] && rc="$wt_rc"
		fi
	else
		echo "::warning::installer-walkthrough.py or python3 unavailable — GUI drive skipped"
	fi
	exit "$rc"
	;;
ssh)
	boot_live_iso || exit 1
	wait_for_ready || exit $?
	# Give sshd a moment to come up after the readiness marker.
	for _ in $(seq 1 15); do
		check_ssh && break
		sleep 2
	done
	# `check_ssh` alone is a bare failing command under `set -e`: when SSH
	# never comes up the shell exits right here, before the 20-ssh screenshot
	# below — so the one run that most needs a picture of the screen is the
	# one that produces none. Measured on a local marlin:kde dev ISO whose
	# sshd reset every connection: exit 5, empty evidence directory, and the
	# live session's actual state unknowable. `|| rc=$?` keeps the verdict and
	# lets the evidence be collected.
	rc=0
	check_ssh || rc=$?
	if [[ "$rc" -eq 0 ]]; then
		echo "==> Running live-image smoke checks..."
		run_smoke_checks || rc=5
		echo "==> Running installer GUI checks..."
		run_installer_gui_checks || rc=5
	fi
	screenshot "20-ssh"
	if [[ "$rc" -eq 0 ]]; then
		run_checkpoint_asserts || rc=$?
	else
		run_checkpoint_asserts || true
	fi
	exit "$rc"
	;;
kickstart)
	boot_live_iso || exit 1
	wait_for_ready || exit $?
	# Poll for paint before photographing, the way `ready` mode does. Taking
	# the shot the instant the readiness marker lands catches the framebuffer
	# before the session has drawn anything: run 34062061739's marlin:kde
	# 10-ready.png is a 282-byte, two-colour 1280x800 PNG — while that run's
	# own timelapse shows the greeter drawing later. The screen-checkpoint
	# assertions read this frame, so an unpainted capture reports a blank
	# desktop that was never blank. Bounded and non-fatal: a slow paint
	# extends the run, it cannot fail it.
	wait_for_paint "10-ready" || true
	rc=0
	run_install || rc=$?
	# Assert the captured frames even when the install itself failed: on that
	# path the screens are frequently the only evidence of WHY, and a failing
	# install must not also lose its screen diagnosis. The checkpoint verdict
	# can only make a passing run fail, never rescue a failing one.
	if [[ "$rc" -eq 0 ]]; then
		run_checkpoint_asserts || rc=$?
	else
		run_checkpoint_asserts || true
	fi
	exit "$rc"
	;;
install)
	boot_live_iso || exit 1
	wait_for_ready || exit $?
	# Poll for paint before photographing, the way `ready` mode does. Taking
	# the shot the instant the readiness marker lands catches the framebuffer
	# before the session has drawn anything: run 34062061739's marlin:kde
	# 10-ready.png is a 282-byte, two-colour 1280x800 PNG — while that run's
	# own timelapse shows the greeter drawing later. The screen-checkpoint
	# assertions read this frame, so an unpainted capture reports a blank
	# desktop that was never blank. Bounded and non-fatal: a slow paint
	# extends the run, it cannot fail it.
	wait_for_paint "10-ready" || true
	rc=0
	run_install || rc=$?
	# Assert the captured frames even when the install itself failed: on that
	# path the screens are frequently the only evidence of WHY, and a failing
	# install must not also lose its screen diagnosis. The checkpoint verdict
	# can only make a passing run fail, never rescue a failing one.
	if [[ "$rc" -eq 0 ]]; then
		run_checkpoint_asserts || rc=$?
	else
		run_checkpoint_asserts || true
	fi
	exit "$rc"
	;;
app-launch)
	boot_live_iso || exit 1
	wait_for_ready || exit $?
	screenshot "10-ready"
	# Wait for SSH
	for _ in $(seq 1 15); do
		check_ssh && break
		sleep 2
	done
	check_ssh || exit $?

	# Per-DE app matrix (clone of openQA's apps_startstop tests, needle-free:
	# VLM screenshot verification instead of pixel templates). APP_CMD may be
	# a single desktop id, a comma-separated list, or "auto" to pick the
	# matrix for this image's DE (first component of FLAVOR, e.g.
	# gnome-nvidia-hwe -> gnome).
	APP="${APP_CMD:-nautilus}"
	if [[ "$APP" == "auto" ]]; then
		flavor_de="${FLAVOR:-}"
		case "${flavor_de%%-*}" in
		gnome) APP="org.gnome.Nautilus,org.gnome.TextEditor" ;;
		kde) APP="org.kde.dolphin,org.kde.konsole" ;;
		cosmic) APP="com.system76.CosmicFiles,com.system76.CosmicTerm" ;;
		xfce) APP="thunar,xfce4-terminal" ;;
		*)
			echo "==> No app matrix for FLAVOR=${FLAVOR:-unset}; capturing session only"
			APP=""
			;;
		esac
	fi

	# gtk-launch needs the live session's bus/compositor; a bare SSH login
	# has neither, which is why single-app mode historically "may have
	# failed". liveuser is auto-logged-in, so its session bus is at the
	# canonical /run/user/<uid>/bus path.
	# shellcheck disable=SC2016  # $(id -u) must expand on the guest, not here
	SSH_APP_ENV='DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus WAYLAND_DISPLAY=wayland-0 DISPLAY=:0'
	app_failures=0
	app_idx=0
	VLM_SCRIPT="$(dirname "${BASH_SOURCE[0]}")/desktop-verify.py"
	IFS=',' read -ra APP_LIST <<<"$APP"
	for app in "${APP_LIST[@]}"; do
		[[ -n "$app" ]] || continue
		app_idx=$((app_idx + 1))
		label="20-app-$(printf '%02d' "$app_idx")-${app##*.}"
		echo "==> Launching app via SSH: $app"
		"${GUEST_SSH[@]}" \
			"env $SSH_APP_ENV gtk-launch $app 2>&1" || echo "  (app launch may have failed)"
		sleep 8
		screenshot "$label"
		# VLM verification per app (aggregate failures; absence of the VLM
		# path keeps this mode green, matching previous behavior).
		if command -v python3 &>/dev/null && [[ -f "$VLM_SCRIPT" ]]; then
			PNG="${OUTPUT_DIR}/${label}.png"
			[[ -f "${OUTPUT_DIR}/${label}.ppm" ]] && convert "${OUTPUT_DIR}/${label}.ppm" "$PNG" 2>/dev/null || true
			if [[ -f "$PNG" ]]; then
				if ! python3 "$VLM_SCRIPT" "$PNG" --mode desktop; then
					echo "::warning::VLM verification failed for ${app}"
					app_failures=$((app_failures + 1))
				fi
			fi
		fi
		# Best-effort stop (openQA closes each app before the next): match the
		# desktop id's last segment, lowercased, against the process table.
		app_proc="${app##*.}"
		"${GUEST_SSH[@]}" \
			"pkill -f '${app_proc,,}' 2>/dev/null" || true
		sleep 2
	done
	[[ "$app_idx" -eq 0 ]] && screenshot "20-app"
	echo "==> app matrix complete: ${app_idx} app(s), ${app_failures} VLM failure(s)"
	exit "$app_failures"
	;;
*)
	echo "Unknown mode: $MODE" >&2
	exit 1
	;;
esac
