#!/bin/bash
# ci.sh STAGE — the stages of .github/workflows/build-snapper.yml.
# Snapper: the Ubuntu Core Desktop snaps as a bootc composefs image
# (epic #5317; spike #5315, PR #5336). Runs on a hosted runner as a
# user with sudo. docs/UBUNTU-CORE-DESKTOP.md has the design.
#
#   fetch    download the snaps (desktop-26-latest assets + pc-kernel)
#   snaps    pack this desktop's in-house session snaps (snapper/snaps/)
#   build    VARIANT=gate|release: patch base + gadget with upstream build.sh,
#            unpack base and kernel, seed snapd classic-style, podman build,
#            bootc lint. gate adds the autologin test account and the serial
#            report; release has neither and is the image that is published.
#   install_disk  bootc install to-disk --composefs-backend of the gate image
#   boot     the boot gate: QEMU + OVMF, fails unless the session starts
#   firstboot  VARIANT=release: install to its own disk, drive the first-boot
#            wizard with the keys of firstboot-steps.txt, log in, and check the
#            account on the disk; screenshots go to evidence/firstboot/
#   lifecycle  on the gate disk: bootc switch to a next image from a local
#            registry, reboot, check; bootc rollback, reboot, check
#   live     on the gate disk: boot with tunaos.live (the installer medium's
#            live boot), check the RAM overlay, the live account and its
#            session; boot without it, check nothing persisted
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/.." && pwd)"
W="${WORK:-${ROOT}/work}"
EV="${EVIDENCE:-${ROOT}/evidence}"
mkdir -p "$W" "$EV"
DESKTOP="${DESKTOP:-gnome}"
VARIANT="${VARIANT:-gate}"
BOOT_MINUTES="${BOOT_MINUTES:-30}"
host_arch() {
	case "$(uname -m)" in
	x86_64) echo amd64 ;;
	aarch64) echo arm64 ;;
	*)
		echo "snapper/ci.sh: unsupported host architecture $(uname -m)" >&2
		exit 1
		;;
	esac
}
ARCH="${ARCH:-$(host_arch)}"
case "$ARCH" in
amd64)
	LD_SO=/lib64/ld-linux-x86-64.so.2
	CONSOLE=ttyS0,115200
	;;
arm64)
	LD_SO=/lib/ld-linux-aarch64.so.1
	CONSOLE=ttyAMA0,115200
	;;
*)
	echo "ARCH must be amd64 or arm64 (got ${ARCH})" >&2
	exit 1
	;;
esac
case "$VARIANT" in
gate) IMAGE="localhost/snapper:${DESKTOP}-gate" ;;
release) IMAGE="localhost/snapper:${DESKTOP}" ;;
*)
	echo "VARIANT must be gate or release" >&2
	exit 1
	;;
esac
B="$W/ucd-build-${VARIANT}" # upstream build.sh output for this variant
BOOTC_VERSION="$(sed -n 's/^  bootc: "\(.*\)"$/\1/p' "${ROOT}/image-versions.yaml")"

# The snapper record of [[sibling_images]] in tunaos.toml: its desktops
# (lowercased) are the tags this script builds, its image names the product
# and branding.base describes it. build-snapper.yml takes its matrix from the
# same record.
sibling() { python3 -I "${ROOT}/scripts/sibling-flavors.py" --root "$ROOT" --id snapper "$@"; }
DESKTOPS="$(sibling)"
if ! python3 -I -c 'import json, sys; sys.exit(sys.argv[1] not in json.loads(sys.argv[2]))' "$DESKTOP" "$DESKTOPS"; then
	echo "DESKTOP=${DESKTOP} is not a desktop of the snapper record in tunaos.toml: ${DESKTOPS}" >&2
	exit 1
fi
PRODUCT="$(sibling --field image)"
PRODUCT="${PRODUCT##*/}"
PRODUCT="${PRODUCT^}"
PRODUCT_BASE="$(sibling --field branding.base)"

log() { printf '\n==> %s\n' "$*"; }

UCD="${UCD_DIR:-${ROOT}/ucd}" # canonical/ubuntu-core-desktop checkout (workflow)

# The snap inputs and build.sh arguments of each desktop, as in
# .github/workflows/ubuntu-core-desktop-image.yml (upstream build-image.yaml
# and build-image-kde.yaml).
#   LOCAL_SNAPS      in-house session snaps: snapper/snaps/<name>, built by
#                    the `snaps` stage and seeded as local snaps
#   SESSION          "<snap command> <session type>" for the base's
#                    core-desktop-session-wrapper.sh; empty keeps the
#                    session that upstream build.sh wires
#   SESSION_PROCESS  the process of the logged-in user that proves the
#                    session started (the boot and live gates)
#   PICTURE_CHECKS   what the picture of the boot gate must show
#                    (snapper/session_gate.py); empty only reports it
#   VIRGL            1: the boot gate gives the guest a virgl GPU
#   UPSTREAM_SNAPS   upstream session snaps built from their own recipe at a
#                    pinned commit (snapper/snaps/<name>/upstream.env)
#                    instead of downloaded
gnome_specs() {
	UPSTREAM_SNAPS=(ubuntu-desktop-session)
	SPECS=(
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
	local model="ci/ubuntu-core-desktop-26-amd64-dangerous.model"
	[ "$ARCH" = arm64 ] && model="ci/ubuntu-core-desktop-26-arm64-amd64-dangerous.model"
	ARGS=(--desktop gnome --arch "$ARCH" --model-account-key ci/account-key.assert
		--base-snap snaps/core26-desktop-variant.snap --gadget-snap snaps/pc-desktop.snap
		--snapd-snap snaps/snapd.snap
		--snap snaps/accountsservice.snap --snap snaps/provd.snap --snap snaps/fprintd.snap
		--snap snaps/bolt.snap --snap snaps/geoclue.snap --snap snaps/ubuntu-desktop-a11y.snap
		--snap snaps/ubuntu-desktop-session.snap --snap snaps/gnome-desktop-runtime.snap
		--snap snaps/pipewire.snap --snap snaps/ubuntu-desktop-init.snap
		--model "$model")
}

desktop_specs() {
	LOCAL_SNAPS=()
	UPSTREAM_SNAPS=()
	SESSION=""
	APT_DESKTOP=""
	PICTURE_CHECKS=()
	VIRGL=0
	case "$DESKTOP" in
	gnome)
		gnome_specs
		SESSION_PROCESS=gnome-shell
		;;
	# In-house sessions: the GNOME snap set gives GDM, the greeter and the first-boot
	# wizard; the session is an in-house snap (snapper/snaps/<name>).
	xfce)
		gnome_specs
		LOCAL_SNAPS=(xfce-desktop-session)
		SESSION="xfce-desktop-session XFCE"
		SESSION_PROCESS=xfce4-panel
		PICTURE_CHECKS=(wallpaper panel)
		;;
	cosmic)
		gnome_specs
		LOCAL_SNAPS=(cosmic-desktop-session)
		SESSION="cosmic-desktop-session COSMIC"
		SESSION_PROCESS=cosmic-panel
		PICTURE_CHECKS=(wallpaper panel)
		;;
	niri)
		gnome_specs
		LOCAL_SNAPS=(niri-desktop-session)
		SESSION="niri-desktop-session niri"
		# The compositor itself. niri skips software EGL renderers, so with a
		# plain virtio-vga it runs with no output and starts no bar (run
		# 48401106450: "failed to initialize renderer ... software EGL
		# renderers are skipped"). The boot gate gives it a virgl GPU (VIRGL);
		# the lifecycle and live tests check the process only. `[^-]` keeps
		# out the parent's command line, "dbus-run-session ... -- niri --session".
		SESSION_PROCESS='[^-] niri --session'
		PICTURE_CHECKS=(wallpaper panel)
		VIRGL=1
		;;
	tuna)
		gnome_specs
		LOCAL_SNAPS=(tuna-desktop-session)
		SESSION="tuna-desktop-session Tuna:GNOME"
		SESSION_PROCESS=tuna-shell-gtk
		;;
	# Pantheon has no apt record of its own in the config; its packages are
	# in the factory index that the tuna desktop's record names.
	pantheon)
		gnome_specs
		LOCAL_SNAPS=(pantheon-desktop-session)
		SESSION="pantheon-desktop-session Pantheon"
		SESSION_PROCESS=io.elementary.wingpanel
		APT_DESKTOP=tuna
		PICTURE_CHECKS=(wallpaper panel)
		;;
	kde)
		if [ "$ARCH" = arm64 ]; then
			echo "snapper/ci.sh: DESKTOP=kde is amd64-only (upstream kf6-core26 and plasma-core-desktop have no arm64 builds)" >&2
			exit 1
		fi
		SPECS=(
			canonical/pc-amd64-gadget-desktop:pc-desktop.snap
			canonical/ubuntu-core-desktop-snapd:snapd.snap
			chris-bainbridge/ubuntu-desktop-provision:ubuntu-desktop-init.snap
			chris-bainbridge/kf6-core26:kf6-core26.snap
			chris-bainbridge/plasma-core-desktop:plasma-core-desktop.snap
			chris-bainbridge/plasma-desktop-session:plasma-desktop-session.snap
		)
		UPSTREAM_SNAPS=(plasma-desktop-session)
		ARGS=(--desktop kde --model-account-key ci/account-key.assert
			--base-snap snaps/core26-desktop-variant.snap --gadget-snap snaps/pc-desktop.snap
			--snapd-snap snaps/snapd.snap
			--snap snaps/plasma-core-desktop.snap --snap snaps/kf6-core26.snap
			--snap snaps/ubuntu-desktop-init.snap
			--kde-session-snap snaps/plasma-desktop-session.snap
			--kde-plasma-snap snaps/plasma-core-desktop.snap
			--model ci/ubuntu-core-desktop-kde-26-amd64-dangerous.model)
		SESSION_PROCESS=plasmashell
		;;
	*)
		echo "snapper/ci.sh desktop_specs has no snap inputs for DESKTOP=${DESKTOP}" >&2
		exit 1
		;;
	esac
}

fetch() {
	desktop_specs
	mkdir -p "$UCD/snaps"
	cd "$UCD/snaps"
	local base_asset="core26-desktop.snap"
	[ "$ARCH" = arm64 ] && base_asset="core26-desktop-arm64.snap"
	gh release download desktop-26-latest -R canonical/core-base-desktop \
		-p "$base_asset" -O core26-desktop-variant.snap --clobber
	local spec asset
	for spec in "${SPECS[@]}"; do
		# A snap that the `snaps` stage built from its recipe is not
		# downloaded.
		if [ -f "$LOCAL/${spec#*:}" ]; then
			cp "$LOCAL/${spec#*:}" "${spec#*:}"
			echo "in-house build used: ${spec#*:}" | tee -a "$EV/facts.txt"
			continue
		fi
		asset="${spec#*:}"
		[ "$ARCH" = arm64 ] && asset="${asset%.snap}-arm64.snap"
		gh release download desktop-26-latest -R "${spec%%:*}" -p "$asset" -O "${spec#*:}" --clobber
	done
	# The kernel the model names (pc-kernel 26/stable), from the store.
	local ch
	for ch in 26/stable 26/candidate 26/beta 26/edge; do
		if UBUNTU_STORE_ARCH="$ARCH" snap download pc-kernel --channel="$ch" --basename=pc-kernel --target-directory=.; then
			echo "pc-kernel channel: $ch ($ARCH)" | tee -a "$EV/facts.txt"
			break
		fi
	done
	[ -f pc-kernel.snap ]
	for s in *.snap; do
		printf '%s %s %s\n' "$s" "$(unsquashfs -cat "$s" meta/snap.yaml 2>/dev/null | sed -n 's/^version: //p' | head -1)" "$(sha256sum "$s" | cut -c1-16)"
	done | tee -a "$EV/facts.txt"
}

# The in-house session snaps of this desktop (LOCAL_SNAPS), packed from
# snapper/snaps/<name> with snapcraft on the runner itself: the hosted
# runner is Ubuntu 26.04, the release of the core26 base, so
# --destructive-mode needs no LXD or Multipass. Each snap is seeded as a
# local snap; none goes to the Snap Store.
LOCAL="$W/local-snaps"

# The project's package host is gone; its files are in public GHCR artifacts
# that scripts/ghcr-repo-shim.py serves over HTTP, as for the image builds
# (build_scripts/lib/tunaos-repo.sh). snapcraft runs on this host, not in a
# build container, so the mapped URLs name the loopback address. The shim
# stops by itself after this script ends (--users-dir).
package_shim() {
	# shellcheck source=build_scripts/lib/tunaos-repo.sh
	. "$ROOT/build_scripts/lib/tunaos-repo.sh"
	local health="http://127.0.0.1:${TUNAOS_REPO_BUILD_PORT}/healthz" users="$W/package-shim.users"
	# Both are read by tunaos_repo_url.
	TUNAOS_REPO_SHIM_PRESENT=1
	TUNAOS_REPO_BUILD_URL="http://127.0.0.1:${TUNAOS_REPO_BUILD_PORT}/"
	export TUNAOS_REPO_SHIM_PRESENT TUNAOS_REPO_BUILD_URL
	curl -fsS --max-time 2 "$health" >/dev/null 2>&1 && return 0
	mkdir -p "$users"
	: >"$users/$$"
	python3 -I "$ROOT/scripts/ghcr-repo-shim.py" --port "$TUNAOS_REPO_BUILD_PORT" \
		--users-dir "$users" >"$EV/package-shim.log" 2>&1 &
	for _ in $(seq 1 20); do
		curl -fsS --max-time 2 "$health" >/dev/null 2>&1 && return 0
		sleep 0.5
	done
	cat "$EV/package-shim.log" >&2
	echo "::error::the GHCR package shim did not start" >&2
	exit 1
}

# A recipe that stages the project's own packages names their apt repository
# as @PROJECT_APT_URI@ and @PROJECT_APT_KEY_ID@. Both come from the config:
# the `ubuntu` repository of [desktops.<APT_DESKTOP>.packages.apt] and the key
# at its keyring_url, which goes to snap/keys/ as snapcraft wants it. Both
# URLs are mapped to the package shim.
project_apt_repo() {
	local d="$1" uri keyring fpr
	grep -q '@PROJECT_APT_URI@' "$d/snapcraft.yaml" || return 0
	mapfile -t repo < <(
		python3 -I - "$ROOT" "${APT_DESKTOP:-$DESKTOP}" <<'PY'
import importlib.util, sys
from pathlib import Path
root, desktop = Path(sys.argv[1]), sys.argv[2]
spec = importlib.util.spec_from_file_location("c", root / "scripts/lib/tunaos_config.py")
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)
repos = c.load(root / "tunaos.toml")["desktops"][desktop]["packages"]["apt"]["repos"]
r = next(r for r in repos if r.get("condition") == "ubuntu")
print(r["uri"].rstrip("/"))
print(r["keyring_url"])
PY
	)
	package_shim
	uri="$(tunaos_repo_url "${repo[0]}")"
	keyring="$(tunaos_repo_url "${repo[1]}")"
	curl -fsSL "$keyring" -o "$W/project-apt.key"
	fpr="$(gpg --show-keys --with-colons "$W/project-apt.key" | awk -F: '/^fpr:/{print $10; exit}')"
	[[ "$fpr" =~ ^[0-9A-F]{40}$ ]] || {
		echo "::error::no key fingerprint in $keyring" >&2
		exit 1
	}
	mkdir -p "$d/keys"
	gpg --enarmor <"$W/project-apt.key" | sed -e 's/ARMORED FILE/PUBLIC KEY BLOCK/' -e '/^Comment:/d' >"$d/keys/${fpr: -8}.asc"
	sed -i -e "s|@PROJECT_APT_URI@|${uri}|" -e "s|@PROJECT_APT_KEY_ID@|${fpr}|" "$d/snapcraft.yaml"
	echo "project apt repository: $uri key $fpr" | tee -a "$EV/facts.txt"
}

# An upstream session snap (UPSTREAM_SNAPS), built from its own recipe at a
# pinned commit (snapper/snaps/<name>/upstream.env), the way its upstream CI
# builds it: snapcraft from the edge channel, in LXD. The result replaces
# the release asset of the same name that `fetch` would download.
lxd_ready=""
lxd_setup() {
	[ -n "$lxd_ready" ] && return 0
	# As upstream (snapcore/action-build): LXD with bridge networking, and
	# the runner user in the lxd group (a fresh `sudo -u` picks it up).
	sudo groupadd --force --system lxd
	sudo usermod --append --groups lxd "$USER"
	snap list lxd >/dev/null 2>&1 || sudo snap install lxd
	sudo lxd waitready
	sudo lxd init --auto
	sudo iptables -P FORWARD ACCEPT
	lxd_ready=1
}

# snapcraft prints only "failed to run apt update"; apt's own lines are in
# its log file under the user's home, which the runner discards. Keep the
# log as evidence and print its end in the job log.
snapcraft_log_tail() {
	local log
	# shellcheck disable=SC2012 # snapcraft's own timestamped names
	log=$(ls -t "$HOME"/.local/state/snapcraft/log/*.log 2>/dev/null | head -1) || true
	[ -n "$log" ] || return 0
	cp "$log" "$EV/snapcraft-$1-try$2-full.log" || true
	echo "::group::snapcraft log, last 80 lines ($1 try $2)"
	tail -n 80 "$log" || true
	echo "::endgroup::"
}

# The recipe's release asset, for a gate that cannot build the recipe: KDE
# neon's archive answered 502 for days (issue #6466). Only the gate job sets
# UPSTREAM_FALLBACK; a published image is always built from the recipe. The
# asset must match the pinned digest. Reads build_upstream's locals.
fallback_snap() {
	local got
	curl -fsSL --retry 3 "$FALLBACK_URL" -o "$W/fallback-${ASSET}"
	got=$(sha256sum "$W/fallback-${ASSET}" | cut -d' ' -f1)
	if [ "$got" != "$FALLBACK_SHA256" ]; then
		echo "::error::upstream snap $1: fallback ${FALLBACK_URL} has sha256 ${got}, not the pinned ${FALLBACK_SHA256}" >&2
		exit 1
	fi
	mv "$W/fallback-${ASSET}" "$LOCAL/${ASSET}"
	echo "::warning::upstream snap $1 did not build; this gate uses its release asset" >&2
	echo "FALLBACK release asset ${ASSET} sha256 ${got} (not built from the recipe)" | tee -a "$EV/facts.txt"
}

build_upstream() {
	local name="$1" src="$W/upstream-$1" REPO COMMIT ASSET BUILD OUTPUT FALLBACK_URL="" FALLBACK_SHA256=""
	# shellcheck source=/dev/null
	. "$HERE/snaps/${name}/upstream.env"
	log "upstream snap ${name}: ${REPO} at ${COMMIT}"
	lxd_setup
	sudo snap refresh snapcraft --channel=edge 2>/dev/null || sudo snap install snapcraft --classic --channel=edge
	sudo rm -rf "$src"
	git init -q "$src"
	git -C "$src" fetch -q --depth 1 "$REPO" "$COMMIT"
	git -C "$src" checkout -q FETCH_HEAD
	# Neon's CDN in place of its origin server, which timed out in all three
	# tries (run 51915668646). Same repository: identical InRelease bytes.
	[ ! -f "$src/snap/snapcraft.yaml" ] ||
		sed -i 's|//origin\.archive\.neon\.kde\.org/|//archive.neon.kde.org/|g' "$src/snap/snapcraft.yaml"
	# Three tries: a recipe's apt source can time out for a while (run
	# 51872247692: "failed to run apt update"; origin.archive.neon.kde.org).
	local try ok=""
	for try in 1 2 3; do
		if (cd "$src" && sudo -u "$USER" sh -c "$BUILD") 2>&1 | tee -a "$EV/snapcraft-${name}.log"; then
			ok=1
			break
		fi
		echo "upstream snap ${name}: try ${try} failed" | tee -a "$EV/facts.txt"
		snapcraft_log_tail "${name}" "${try}"
		sleep 60
	done
	if [ -z "$ok" ]; then
		if [ "${UPSTREAM_FALLBACK:-}" = 1 ] && [ -n "$FALLBACK_URL" ]; then
			fallback_snap "${name}"
			return 0
		fi
		echo "::error::upstream snap ${name} failed to build" >&2
		exit 1
	fi
	cp "$src/${OUTPUT}" "$LOCAL/${ASSET}"
	printf 'in-house %s %s %s (%s@%s)\n' "${ASSET}" \
		"$(unsquashfs -cat "$LOCAL/${ASSET}" meta/snap.yaml | sed -n 's/^version: //p' | head -1)" \
		"$(sha256sum "$LOCAL/${ASSET}" | cut -c1-16)" "${REPO}" "${COMMIT}" | tee -a "$EV/facts.txt"
}

snaps() {
	desktop_specs
	mkdir -p "$LOCAL"
	local name src
	# --destructive-mode packs for the release of the host. There is no LXD
	# path: a build instance cannot reach the loopback package shim.
	if [ ${#LOCAL_SNAPS[@]} -gt 0 ] &&
		! grep -q '^VERSION_ID="26\.04"$' "${OS_RELEASE:-/etc/os-release}"; then
		echo "snapper/ci.sh: packing ${LOCAL_SNAPS[*]} needs an Ubuntu 26.04 host" >&2
		exit 1
	fi
	# The recipes of snapper/snaps/ first, with snapcraft from the stable
	# channel; the upstream recipes after, with the edge channel they use.
	if [ ${#LOCAL_SNAPS[@]} -gt 0 ]; then
		command -v snapcraft >/dev/null || sudo snap install snapcraft --classic
		snapcraft --version | tee -a "$EV/facts.txt"
	fi
	for name in "${LOCAL_SNAPS[@]}"; do
		log "snapcraft pack ${name}"
		# A copy, so the parts/stage/prime trees stay out of the checkout.
		src="$W/snapcraft-${name}"
		sudo rm -rf "$src"
		cp -a "$HERE/snaps/${name}" "$src"
		if [ "$ARCH" = arm64 ]; then
			# Ubuntu serves arm64 packages from ports.ubuntu.com, not archive.ubuntu.com.
			sed -i 's|http://archive\.ubuntu\.com/ubuntu|http://ports.ubuntu.com/ubuntu-ports|g' "$src/snap/snapcraft.yaml"
		fi
		project_apt_repo "$src/snap"
		# Three tries: an archive mirror can list a package version whose
		# file it does not serve yet (run 48300773009: libheif1
		# 1.21.2-3ubuntu0.8 "404 Not Found" while fetching stage-packages).
		local try ok=""
		for try in 1 2 3; do
			if (cd "$src" && sudo snapcraft pack --destructive-mode --verbosity=brief --output "${name}.snap") 2>&1 |
				tee -a "$EV/snapcraft-${name}.log"; then
				ok=1
				break
			fi
			echo "snapcraft pack ${name}: try ${try} failed" | tee -a "$EV/facts.txt"
			sleep 60
		done
		if [ -z "$ok" ]; then
			# The full snapcraft log, for the evidence artifact.
			# shellcheck disable=SC2024 # the log stays owned by the runner user
			sudo sh -c 'cat /root/.local/state/snapcraft/log/*.log' >"$EV/snapcraft-${name}-full.log" 2>&1 || true
			echo "::error::snapcraft pack ${name} failed" >&2
			exit 1
		fi
		# snapcraft writes only inside the project tree (run 48214811312:
		# "Cannot create packages outside of the project tree").
		sudo mv "$src/${name}.snap" "$LOCAL/${name}.snap"
		sudo chown "$(id -u):$(id -g)" "$LOCAL/${name}.snap"
		printf 'in-house %s %s %s\n' "${name}.snap" \
			"$(unsquashfs -cat "$LOCAL/${name}.snap" meta/snap.yaml | sed -n 's/^version: //p' | head -1)" \
			"$(sha256sum "$LOCAL/${name}.snap" | cut -c1-16)" | tee -a "$EV/facts.txt"
		unsquashfs -cat "$LOCAL/${name}.snap" meta/snap.yaml >"$EV/snap-${name}.yaml"
		log "libraries of ${name}"
		# As root: snapcraft ran as root, and some files have no read mode for others.
		sudo python3 -I "$HERE/snap_libs.py" "$src/prime"
	done
	for name in "${UPSTREAM_SNAPS[@]}"; do
		build_upstream "$name"
	done
}

# Upstream build.sh patches the base (session wrapper, GDM/SDDM glue, the
# gate account with autologin) and the gadget (connections), then runs
# ubuntu-image. A shim stands in for ubuntu-image: Snapper needs the two
# patched snaps, not a Core disk.
patch_snaps() {
	desktop_specs
	cd "$UCD"
	mkdir -p "$W/shim"
	printf '#!/bin/sh\necho "ubuntu-image shim: $*" >&2\nexit 0\n' >"$W/shim/ubuntu-image"
	chmod +x "$W/shim/ubuntu-image"
	# The published image carries no account: first boot runs the upstream
	# setup wizard. Only the gate image gets `gate` with autologin.
	local account=()
	if [ "$VARIANT" = gate ]; then
		ssh-keygen -q -t ed25519 -N '' -f "$W/gate_key" <<<y >/dev/null 2>&1 || true
		account=(--user gate --password gate --autologin --ssh-authorized-keys "$W/gate_key.pub")
	fi
	PATH="$W/shim:$PATH" ./build.sh "${ARGS[@]}" "${account[@]}" \
		--build-dir "$B" 2>&1 | tee "$EV/upstream-build-${VARIANT}.log"
	ls -la "$B"
	[ -f "$B/custom-core.snap" ] && [ -f "$B/gadget.snap" ]
}

# The Core Desktop snapd fork offers the session interfaces' system slots
# only on Core. snapper/snapd/0001-classic-session-slots.patch offers them on
# classic too (run 46956505249 without it, 46966325294 with it); the patch
# header names the upstream draft. 0002-network-manager-snap-on-classic.patch
# lets the confined session talk to the network-manager snap.
SNAPD_FORK=canonical/ubuntu-core-desktop-snapd
SNAPD_FORK_SHA=f28d67970c715f6ff63223011304ceb3d3dc0340 # snapd snap 2.76.3+gf28d679

build_snapd() {
	[ -x "$W/snapd-classic" ] && return 0
	local src="$W/snapd-src"
	rm -rf "$src"
	git init -q "$src"
	git -C "$src" fetch -q --depth 1 "https://github.com/${SNAPD_FORK}.git" "$SNAPD_FORK_SHA"
	git -C "$src" checkout -q FETCH_HEAD
	git -C "$src" apply --verbose "$HERE"/snapd/*.patch
	(cd "$src" && go version && go build -o "$W/snapd-classic" ./cmd/snapd) 2>&1 | tail -20
	ls -la "$W/snapd-classic"
}

# Classic layout of the snapd snap's binaries and units, as the snapd deb
# installs them. The base carries no snapd of its own.
snapd_overlay() {
	local o="$1" s="$W/snapd-snap" u
	sudo rm -rf "$s"
	sudo unsquashfs -q -d "$s" "$UCD/snaps/snapd.snap"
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
	# The snapd snap's binaries ask for the loader at
	# /snap/snapd/current/usr/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2, which
	# exists only once snapd has mounted its own snap (run 46904372294:
	# "snapd.service: Failed to execute /usr/lib/snapd/snapd: No such file or
	# directory"). Point the classic copies at the base's loader; after
	# seeding, snapd re-executes from /snap/snapd/current as usual.
	local f interp
	while IFS= read -r f; do
		interp="$(patchelf --print-interpreter "$f" 2>/dev/null || true)"
		case "$interp" in
		/snap/snapd/current/*)
			sudo patchelf --set-interpreter "$LD_SO" "$f"
			echo "interp: $f" >>"$EV/facts.txt"
			;;
		esac
	done < <(sudo find "$o/usr/lib/snapd" "$o/usr/bin/snap" -type f -perm -u+x)
	# The daemon: the fork with classic slots (build_snapd). It must not
	# re-execute into the snapd snap's unpatched copy.
	build_snapd
	sudo install -m 0755 "$W/snapd-classic" "$o/usr/lib/snapd/snapd"
	sudo mkdir -p "$o/etc/systemd/system/snapd.service.d"
	printf '[Service]\nEnvironment=SNAP_REEXEC=0\n' | sudo tee "$o/etc/systemd/system/snapd.service.d/50-snapper-no-reexec.conf" >/dev/null
	local d
	for d in usr/share/dbus-1 usr/share/polkit-1 usr/lib/environment.d usr/lib/systemd/user usr/lib/systemd/system-generators usr/lib/systemd/user-generators usr/share/applications; do
		if [ -d "$s/$d" ]; then
			sudo mkdir -p "$o/$d"
			sudo cp -a "$s/$d/." "$o/$d/"
		fi
	done
	sudo find "$o/usr/lib/systemd/system" "$o/etc/systemd/system" | tee -a "$EV/facts.txt"
}

# gadget.yaml `connections:` of the patched gadget, as `snap connect`
# arguments. "system:slot" becomes ":slot".
gadget_connections() {
	unsquashfs -cat "$B/gadget.snap" meta/gadget.yaml >"$W/gadget.yaml"
	# Core resolves plugs given by snap id through the store; the local
	# snaps here have no id, so the ids are mapped to names from the models
	# (run 46947978560: ubuntu-desktop-session's systemd-user-control was
	# never connected, so "Failed to start unit gnome-session@ubuntu.target:
	# ... An AppArmor policy prevents this sender").
	python3 -I - "$W/gadget.yaml" "$UCD"/ci/*.model <<'PY'
import re, sys, yaml
g = yaml.safe_load(open(sys.argv[1])) or {}
ids = {}
for m in sys.argv[2:]:
    head = open(m).read().split("\n\n", 1)[0]
    for sid, name in re.findall(r"id: (\S+)\n\s+name: (\S+)", head):
        ids[sid] = name
def fix(x):
    if x.startswith("system:"):
        return ":" + x.split(":", 1)[1]
    snap, _, rest = x.partition(":")
    return f"{ids.get(snap, snap)}:{rest}" if rest else ids.get(snap, snap)
for c in g.get("connections") or []:
    print(fix(c["plug"]), fix(c.get("slot", "")).strip())
PY
}

# Some release assets are byte-identical to store revisions, so
# prepare-image attaches the store's snap-declaration, and that declaration
# allows their polkit/dbus plugs and slots only on the upstream brand's model
# (run 46928918989: 'Mount snap "accountsservice" (1): installation not
# allowed by "polkit" plug rule of interface "polkit"'; run 46921277769:
# '"ubuntu-desktop-a11y": installation denied by "dbus-a11y" slot rule').
# The Core image installs them under that model; a generic-classic seed
# cannot. A repack makes them local, unasserted snaps, which get the
# minimal --dangerous check instead. snapd itself is left alone.
unasserted() {
	local f="$1" d out
	case "$(basename "$f")" in snapd.snap)
		echo "$f"
		return
		;;
	esac
	out="$W/unasserted/$(basename "$f")"
	if [ ! -f "$out" ] || [ "$f" -nt "$out" ]; then
		d="$W/unasserted/root-$(basename "$f" .snap)"
		sudo mkdir -p "$W/unasserted"
		sudo rm -rf "$d"
		sudo unsquashfs -q -d "$d" "$f" >&2
		echo "snapper: local, unasserted rebuild for a generic-classic seed" | sudo tee "$d/meta/snapper-unasserted" >/dev/null
		brand_snap "$(basename "$f" .snap)" "$d"
		sudo mksquashfs "$d" "$out" -noappend -comp xz -no-progress -quiet >&2
		sudo rm -rf "$d"
	fi
	echo "$out"
}

# The branding of the session comes from tunaos.toml through
# snapper/branding.py ([project], [defaults.branding], the snapper sibling's
# branding row and the assets those locate). snap-files.tsv says which
# generated file goes where in which snap; the GNOME runtime's schemas are
# then recompiled with the generated override.
BRAND="$W/branding"
brand_generate() {
	[ -f "$BRAND/snap-files.tsv" ] && return 0
	python3 -I "$HERE/branding.py" --root "$ROOT" --out "$BRAND"
	# For the sessions that cannot draw the SVG (the rows in branding.py).
	[ ! -f "$BRAND/logo.svg" ] || rsvg-convert --height 128 --output "$BRAND/logo.png" "$BRAND/logo.svg"
}

brand_snap() {
	local name="$1" d="$2" snap dest src touched=0
	brand_generate
	if [ "$name" = cosmic-desktop-session ]; then
		# Per-output background entries shipped by cosmic-bg beat "all".
		sudo rm -f "$d"/usr/share/cosmic/com.system76.CosmicBackground*/v1/output.*
	fi
	while IFS=$'\t' read -r snap dest src; do
		[ "$snap" = "$name" ] || continue
		sudo mkdir -p "$(dirname "$d/$dest")"
		sudo install -m 0644 "$BRAND/$src" "$d/$dest"
		touched=1
	done <"$BRAND/snap-files.tsv"
	if [ "$touched" = 1 ] && [ -d "$d/usr/share/glib-2.0/schemas" ]; then
		# Not --strict: the distribution's own overrides may name a schema that
		# a session snap does not carry. A complaint about ours is an error.
		local said
		said="$(sudo glib-compile-schemas "$d/usr/share/glib-2.0/schemas" 2>&1)" || {
			echo "::error::glib-compile-schemas failed in ${name}: ${said}" >&2
			exit 1
		}
		if grep -q 'branding\.gschema\.override' <<<"$said"; then
			echo "::error::the branding override does not fit the schemas of ${name}: ${said}" >&2
			exit 1
		fi
	fi
	[ "$touched" = 0 ] || echo "branded $name" | tee -a "$EV/facts.txt" >&2
}

seed_overlay() {
	local o="$W/seed"
	sudo rm -rf "$o"
	mkdir -p "$o"
	desktop_specs
	snapd_overlay "$o"
	sudo mkdir -p "$o/usr/share/snapper"
	brand_generate
	sudo install -m 0644 "$BRAND/os-release.env" "$BRAND/kdeglobals" "$o/usr/share/snapper/"
	local logo_stem logo_src logo_ext
	logo_stem="$(sed -n 's/^LOGO="\([^"]*\)"$/\1/p' "$BRAND/os-release.env" | head -1)"
	for logo_src in "$BRAND"/logo.*; do
		[ -f "$logo_src" ] || continue
		logo_ext="${logo_src##*.}"
		if [ -n "$logo_stem" ]; then
			sudo install -D -m 0644 "$logo_src" "$o/usr/share/pixmaps/${logo_stem}.${logo_ext}"
			sudo install -D -m 0644 "$logo_src" "$o/usr/share/icons/hicolor/scalable/apps/${logo_stem}.${logo_ext}"
		fi
		break
	done
	gadget_connections | sudo tee "$o/usr/share/snapper/connections.txt" >/dev/null
	# The in-house session snaps' plugs that snapd does not auto-connect
	# (issue #5608): a strict session without its seat never starts.
	# LOCAL_SNAPS holds this desktop's only, so no other desktop's lines
	# land in its connections list.
	local snap_name plug_name
	for snap_name in "${LOCAL_SNAPS[@]}"; do
		for plug_name in login-session-control hardware-observe; do
			echo "${snap_name}:${plug_name} :${plug_name}" | sudo tee -a "$o/usr/share/snapper/connections.txt" >/dev/null
		done
		# Strictly confined sessions read /run/systemd/sessions/* via libseat
		# (sd_session_is_active); login-session-control covers D-Bus only (#5608).
		if [ "$snap_name" = "xfce-desktop-session" ]; then
			echo "${snap_name}:login-session-observe :login-session-observe" | sudo tee -a "$o/usr/share/snapper/connections.txt" >/dev/null
		fi
		# What the devmode gate recorded for Xfce (run 52779447825, #5608).
		if [ "$snap_name" = "xfce-desktop-session" ]; then
			for plug_name in mount-observe shutdown; do
				echo "${snap_name}:${plug_name} :${plug_name}" | sudo tee -a "$o/usr/share/snapper/connections.txt" >/dev/null
			done
			echo "${snap_name}:accountsservice accountsservice:accountsservice" | sudo tee -a "$o/usr/share/snapper/connections.txt" >/dev/null
		fi
	done
	echo "connections: $(wc -l <"$o/usr/share/snapper/connections.txt")" | tee -a "$EV/facts.txt"
	sudo cp "$o/usr/share/snapper/connections.txt" "$EV/connections.txt"
	# The gadget's `defaults: system:` (experimental.user-daemons and
	# friends). Core applies them while seeding; without them classic seeding
	# stops (run 46913043234: 'cannot seed: feature flag validation failed for
	# snap "provd": experimental feature disabled').
	python3 -I - "$W/gadget.yaml" <<'PY' | sudo tee "$o/usr/share/snapper/system-defaults.txt"
import sys, yaml
g = yaml.safe_load(open(sys.argv[1])) or {}
def flat(prefix, v):
    if isinstance(v, dict):
        for k, x in v.items():
            yield from flat(f"{prefix}.{k}" if prefix else k, x)
    else:
        yield prefix, v
for k, v in flat("", (g.get("defaults") or {}).get("system") or {}):
    print(f"{k}={str(v).lower() if isinstance(v, bool) else v}")
PY
	# Every snap build.sh would seed, but the gadget; the base is the
	# patched one (session snaps with base core26-desktop run on it).
	local snaps=(--snap "$B/custom-core.snap") i=0 seen=" "
	while [ $i -lt ${#ARGS[@]} ]; do
		case "${ARGS[$i]}" in
		--snapd-snap | --snap | --kde-session-snap | --kde-plasma-snap)
			local f="$UCD/${ARGS[$((i + 1))]}"
			case "$seen" in *" $f "*) ;; *)
				snaps+=(--snap "$(unasserted "$f")")
				seen="$seen$f "
				;;
			esac
			;;
		esac
		i=$((i + 1))
	done
	# The in-house snaps (`snaps` stage): local, branded through unasserted().
	local name
	for name in "${LOCAL_SNAPS[@]}"; do
		[ -f "$LOCAL/${name}.snap" ] || {
			echo "::error::in-house snap ${name} is not built (run: snapper/ci.sh snaps)" >&2
			exit 1
		}
		snaps+=(--snap "$(unasserted "$LOCAL/${name}.snap")")
	done
	# NetworkManager, as in the upstream models: the first-boot wizard and
	# every session's network menu talk to it, and the base names it as the
	# netplan renderer (#6008). From the store, with its
	# assertions: its snap-declaration connects its own plugs and asks for no
	# brand, and it gets updates.
	snaps+=(--snap network-manager=26/stable)
	# The session the base's wrapper starts, and the process the gates wait
	# for (snapper/bootcify.sh and snapper-report read these).
	printf '%s\n' "$SESSION_PROCESS" | sudo tee "$o/usr/share/snapper/session-process" >/dev/null
	if [ -n "$SESSION" ]; then
		printf '%s\n' "$SESSION" | sudo tee "$o/usr/share/snapper/session" >/dev/null
	fi
	snap known --remote model series=16 brand-id=generic model=generic-classic >"$W/generic-classic.model"
	# prepare-image wants local snaps' prerequisites named: retry, adding
	# each missing base or content provider from the store
	# (run 46893869921: 'cannot use snap "fprintd": base "core26" is missing').
	local missing
	for _ in $(seq 1 25); do
		sudo rm -rf "$W/seedroot"
		# shellcheck disable=SC2024 # the log stays owned by the runner user
		if sudo snap prepare-image --classic --arch "$ARCH" "${snaps[@]}" "$W/generic-classic.model" "$W/seedroot" >"$W/pi.log" 2>&1; then
			cat "$W/pi.log" >>"$EV/prepare-image.log"
			break
		fi
		cat "$W/pi.log" | tee -a "$EV/prepare-image.log"
		missing="$(sed -n -E 's/.*(base|default provider) "([^"]+)".*/\2/p' "$W/pi.log" | head -1)"
		if [ -z "$missing" ]; then
			echo "prepare-image failed; nothing to add" >&2
			exit 1
		fi
		echo "adding store snap $missing"
		snaps+=(--snap "$missing")
	done
	[ -d "$W/seedroot/var/lib/snapd/seed" ]
	sudo mkdir -p "$o/var/lib/snapd"
	sudo cp -a "$W/seedroot/var/lib/snapd/seed" "$o/var/lib/snapd/"
	sudo cat "$o/var/lib/snapd/seed/seed.yaml" | tee -a "$EV/facts.txt"
}

# useradd in a throwaway container of the finished image, as the live setup and
# the first-boot wizard (--extrausers) run it. A base change broke it, and
# only the live boot, an hour into the job, showed that (#6008).
#
# On a booted system /etc and /var are two mounts; in a container they are
# one, and a rename from one to the other then works (run 51116713942: this
# check passed and the live boot failed). The tmpfs, which podman fills with
# the content of the image, puts that border back; the first test makes sure
# that it is there.
check_useradd() {
	log "useradd works in the finished image"
	sudo podman run --rm --network none --tmpfs /var/lib/extrausers:rw,mode=0755 "$IMAGE" /bin/sh -euxc '
		test "$(stat -c %m /etc)" != "$(stat -Lc %m /etc/subuid)"
		useradd --create-home --home-dir /var/home/probe-live --user-group --groups sudo probe-live
		useradd --extrausers --create-home --home-dir /var/home/probe-wizard probe-wizard
		usermod --home /home/probe-live probe-live
		for f in /etc/subuid /etc/subgid; do
			grep "^probe-live:" "$f"
			grep "^probe-wizard:" "$f"
			test "$(stat -Lc "%a %u:%g" "$f")" = "644 0:0"
			test -L "$f"
		done
		userdel probe-live
		! grep "^probe-live:" /etc/subuid /etc/subgid' 2>&1 | tee "$EV/useradd-${VARIANT}.log" || {
		echo "::error::useradd does not work in the finished image" >&2
		exit 1
	}
}

build() {
	log "patch the base and gadget with upstream build.sh ($DESKTOP)"
	patch_snaps

	log "unpack the patched core26-desktop base"
	sudo rm -rf "$W/rootfs" "$W/kernel"
	sudo unsquashfs -q -d "$W/rootfs" "$B/custom-core.snap"
	sudo du -sh "$W/rootfs" | tee -a "$EV/facts.txt"
	sudo cat "$W/rootfs/usr/lib/os-release" | tee -a "$EV/facts.txt"
	sudo ls -la "$W/rootfs" | tee -a "$EV/facts.txt"
	sudo tar -C "$W/rootfs" --numeric-owner --xattrs -cf - . | sudo podman import - localhost/snapper-base:build
	sudo rm -rf "$W/rootfs"

	log "unpack the kernel snap"
	sudo unsquashfs -q -d "$W/kernel" "$UCD/snaps/pc-kernel.snap"
	sudo ls -la "$W/kernel" | tee -a "$EV/facts.txt"

	log "seed overlay (classic, generic-classic model)"
	seed_overlay

	log "podman build $IMAGE (bootc $BOOTC_VERSION)"
	cd "$ROOT"
	sudo podman build --target tools -t localhost/snapper-tools:build \
		--build-arg BOOTC_VERSION="$BOOTC_VERSION" \
		--build-arg TARGETARCH="$ARCH" \
		--build-context kernel="$W/kernel" --build-context seed="$W/seed" \
		-f snapper/Containerfile . 2>&1 | tee "$EV/build-tools.log"
	local labels=(--label containers.bootc=1)
	if [ -n "${GITHUB_REPOSITORY:-}" ]; then
		labels+=(--label "org.opencontainers.image.source=${GITHUB_SERVER_URL:-https://github.com}/${GITHUB_REPOSITORY}"
			--label "org.opencontainers.image.revision=${GITHUB_SHA:-unknown}")
	fi
	labels+=(--label "org.opencontainers.image.title=${PRODUCT} (${DESKTOP})"
		--label "org.opencontainers.image.description=${PRODUCT_BASE} as a bootc composefs image")
	# fishermand of the medium: the pin of [installer_medium] in the config.
	local fisherman
	mapfile -t fisherman < <(
		python3 -I - "$ROOT" <<'PY'
import importlib.util, sys
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("c", root / "scripts/lib/tunaos_config.py")
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)
policy = c.load(root / "tunaos.toml")["installer_medium"]
print(policy["fisherman_repo"])
print(policy["fisherman_ref"])
PY
	)
	sudo podman build --target snapper -t "$IMAGE" "${labels[@]}" \
		--build-arg FISHERMAN_REPO="${fisherman[0]}" --build-arg FISHERMAN_REF="${fisherman[1]}" \
		--build-arg BOOTC_VERSION="$BOOTC_VERSION" \
		--build-arg TARGETARCH="$ARCH" \
		--build-arg DESKTOP="$DESKTOP" --build-arg VARIANT="$VARIANT" \
		--build-context kernel="$W/kernel" --build-context seed="$W/seed" \
		-f snapper/Containerfile . 2>&1 | tee "$EV/build-snapper-${VARIANT}.log"
	sudo rm -rf "$W/kernel"
	sudo podman images | tee -a "$EV/facts.txt"

	check_useradd

	log "bootc container lint"
	sudo podman run --rm "$IMAGE" bootc container lint 2>&1 | tee "$EV/lint-${VARIANT}.log" ||
		echo "::warning::bootc container lint reported findings (see lint.log)"
}

install_disk() {
	log "bootc install to-disk --composefs-backend (from the tools image, --source-imgref)"
	local disk="${DISK:-$W/disk.raw}"
	rm -f "$disk"
	truncate -s 30G "$disk"
	sudo podman run --rm --privileged --pid=host --security-opt label=disable \
		-v /dev:/dev -v /var/lib/containers:/var/lib/containers -v /var/tmp:/var/tmp \
		-v "$W:/data" -e RUST_LOG=info \
		localhost/snapper-tools:build \
		bootc install to-disk \
		--source-imgref "containers-storage:$IMAGE" \
		--target-imgref "$IMAGE" \
		--composefs-backend --filesystem ext4 --bootloader systemd --generic-image \
		--karg console=tty0 --karg "console=${CONSOLE}" \
		--via-loopback "/data/$(basename "$disk")" 2>&1 | tee -a "$EV/install.log"
	sudo sfdisk -l "$disk" | tee -a "$EV/install.log"
	# ESP listing for the record.
	local loop
	loop="$(sudo losetup --find --show --partscan "$disk")"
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

# No denials: the issue (#5608) switches a session snap to strict only when its
# gate passes with none. snapper-report prints the DENIED lines of the session
# snap's profiles in "--- apparmor session denials", a devmode snap runs in
# complain mode and logs ALLOWED, so only a strict one can fail here. A report
# without the section is a failure too, not a pass.
session_denials_gate() {
	# boot() runs in its own process (build-snapper.yml), so set LOCAL_SNAPS here.
	desktop_specs
	[ ${#LOCAL_SNAPS[@]} -gt 0 ] || return 0
	local denials=0
	"$HERE/check-session-denials" "$EV/last-report.txt" "${LOCAL_SNAPS[0]}" \
		"$EV/session-denials.txt" || denials=$?
	case "$denials" in
	0) echo "session denials: none" | tee -a "$EV/facts.txt" ;;
	2)
		echo "::error::boot gate: AppArmor denied the ${DESKTOP} session snap ($(wc -l <"$EV/session-denials.txt") lines, see session-denials.txt)" >&2
		cut -c1-300 "$EV/session-denials.txt" >&2
		exit 1
		;;
	*)
		echo "::error::boot gate: cannot read the 'apparmor session denials' section of the last report" >&2
		exit 1
		;;
	esac
}

# PipeWire and WirePlumber of the gate user (#6044). snapper-report prints
# "SNAPPER-PIPEWIRE gate pipewire=<state> wireplumber=<state>". Like the
# session denials gate above, it fails: a service that is not active, and a
# report without the line, both stop the boot gate with ::error::. A desktop
# that seeds no pipewire.snap (kde) has no PipeWire service to check.
pipewire_gate() {
	local line spec
	desktop_specs
	for spec in "${SPECS[@]}"; do
		[ "${spec##*:}" = pipewire.snap ] && break
		spec=""
	done
	if [ -z "$spec" ]; then
		echo "pipewire: not seeded on ${DESKTOP}, not checked" | tee -a "$EV/facts.txt"
		return 0
	fi
	line="$(grep -a '^SNAPPER-PIPEWIRE ' "$EV/last-report.txt" 2>/dev/null | tail -1)" || true
	if [ -z "$line" ]; then
		echo "::error::boot gate: the last report has no PipeWire state (#6044)" >&2
		exit 1
	elif [ "$line" = "SNAPPER-PIPEWIRE gate pipewire=active wireplumber=active" ]; then
		echo "pipewire: active, wireplumber: active" | tee -a "$EV/facts.txt"
	else
		echo "pipewire: ${line#SNAPPER-PIPEWIRE }" >>"$EV/facts.txt"
		echo "::error::boot gate: PipeWire is not running in the ${DESKTOP} session (${line#SNAPPER-PIPEWIRE }, #6044)" >&2
		exit 1
	fi
}

# What strict confinement would block in the devmode session (#5608): the
# "apparmor session allowed" section of the last report, filtered again for the
# same reason as in check-session-denials. Evidence only: it never fails the gate.
session_allowed_save() {
	desktop_specs
	[ ${#LOCAL_SNAPS[@]} -gt 0 ] || return 0
	[ -s "$EV/last-report.txt" ] || return 0
	local section
	section="$(awk '/^--- apparmor session allowed/{f=1;found=1;next} /^--- /{f=0} f{print} END{exit !found}' "$EV/last-report.txt")" || {
		echo "::warning::no 'apparmor session allowed' section in the last report: no session-allowed.txt" >&2
		return 0
	}
	printf '%s\n' "$section" |
		"$HERE/rootfs/usr/libexec/snapper-session-denials" "${LOCAL_SNAPS[0]}" allowed >"$EV/session-allowed.txt" ||
		echo "::warning::cannot save session-allowed.txt" >&2
}

# Sets `accel`, `fw`, QEMU_CMD and QEMU_ARGS for this ARCH. The UEFI variables
# are kept if $W/vars.fd exists: remove it first for a boot with fresh ones.
qemu_setup() {
	accel=(-accel tcg -cpu max)
	[ -w /dev/kvm ] && accel=(-enable-kvm -cpu host)
	fw=()
	if [ "$ARCH" = arm64 ]; then
		QEMU_CMD="qemu-system-aarch64"
		if [ -f /usr/share/AAVMF/AAVMF_CODE.fd ]; then
			[ -f "$W/vars.fd" ] || cp /usr/share/AAVMF/AAVMF_VARS.fd "$W/vars.fd"
			fw=(-drive "if=pflash,format=raw,readonly=on,file=/usr/share/AAVMF/AAVMF_CODE.fd"
				-drive "if=pflash,format=raw,file=$W/vars.fd")
		elif [ -f /usr/share/qemu-efi-aarch64/QEMU_EFI.fd ]; then
			fw=(-bios /usr/share/qemu-efi-aarch64/QEMU_EFI.fd)
		else
			echo "::error::no AAVMF/QEMU_EFI firmware found for arm64" >&2
			exit 1
		fi
		# `virt` has no keyboard of its own (q35 has PS/2), and firstboot types
		# into the guest.
		QEMU_ARGS=("${accel[@]}" -m 6144 -smp 4 -machine virt "${fw[@]}" -device virtio-gpu-pci
			-device qemu-xhci -device usb-kbd)
	else
		QEMU_CMD="qemu-system-x86_64"
		if [ -f /usr/share/OVMF/OVMF_CODE_4M.fd ]; then
			[ -f "$W/vars.fd" ] || cp /usr/share/OVMF/OVMF_VARS_4M.fd "$W/vars.fd"
			fw=(-drive "if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd"
				-drive "if=pflash,format=raw,file=$W/vars.fd")
		else
			fw=(-bios /usr/share/ovmf/OVMF.fd)
		fi
		QEMU_ARGS=("${accel[@]}" -m 6144 -smp 4 -machine q35 "${fw[@]}" -device virtio-vga)
	fi
}

# The picture of the gate session, session.png. A virgl guest draws on the
# host's GL surface, which a QEMU screendump cannot read, so grim in the
# session snap takes it there.
session_picture() {
	if [ "$VIRGL" != 1 ]; then
		shot session
		return
	fi
	local socket
	# The link of snapper-link-wayland; else the socket itself.
	# shellcheck disable=SC2016 # the guest expands these
	socket="$(sshg 'for s in /run/user/$(id -u)/wayland-0 /run/user/$(id -u)/snap.*/wayland-*; do [ -S "$s" ] && echo "$s" && break; done' || true)"
	echo "session socket: ${socket:-none}" | tee -a "$EV/facts.txt"
	sshg "WAYLAND_DISPLAY='$socket' snap run --shell ${SESSION%% *} -c 'grim -'" >"$EV/session.png" ||
		echo "::warning::grim took no picture of the ${DESKTOP} session" >&2
}

# What is on the screen (#5652): the wallpaper of the config and the panel.
picture_gate() {
	local wallpapers=("$BRAND"/wallpaper.*) rc=0
	if [ ! -s "$EV/session.png" ]; then
		echo "::error::boot gate: no picture of the ${DESKTOP} session" >&2
		exit 1
	fi
	python3 -I "$HERE/session_gate.py" "$EV/session.png" "${wallpapers[0]}" "${PICTURE_CHECKS[@]}" >"$EV/picture.txt" 2>&1 || rc=$?
	cat "$EV/picture.txt"
	if [ "$rc" != 0 ]; then
		echo "::error::boot gate: the ${DESKTOP} session runs, but its picture does not show the desktop (${PICTURE_CHECKS[*]}; see picture.txt)" >&2
		exit 1
	fi
}

boot() {
	desktop_specs
	brand_generate
	log "boot under QEMU ($ARCH) for up to ${BOOT_MINUTES} min"
	rm -f "$W/vars.fd" "$W/qmp.sock" "$EV/serial.log" "$EV/session.png"
	qemu_setup
	local display=(-display none) xvfb=""
	if [ "$VIRGL" = 1 ]; then
		# virgl on the host's llvmpipe, on a virtual X screen: the runner has no
		# render node, which `-display egl-headless` needs. The guest still sees
		# a GPU and not a software renderer.
		QEMU_ARGS=("${QEMU_ARGS[@]/#virtio-vga/virtio-vga-gl}")
		QEMU_ARGS=("${QEMU_ARGS[@]/#virtio-gpu-pci/virtio-gpu-gl-pci}")
		display=(-vga none -display "gtk,gl=on")
		Xvfb :97 -screen 0 1280x800x24 >"$EV/xvfb.log" 2>&1 &
		xvfb=$!
		export DISPLAY=:97 LIBGL_ALWAYS_SOFTWARE=1 GDK_BACKEND=x11
		sleep 2
	fi
	"$QEMU_CMD" "${QEMU_ARGS[@]}" "${display[@]}" \
		-drive "file=$W/disk.raw,if=virtio,format=raw,cache=unsafe" \
		-qmp "unix:$W/qmp.sock,server=on,wait=off" \
		-netdev user,id=net0,hostfwd=tcp:127.0.0.1:2222-:22 -device virtio-net-pci,netdev=net0 \
		-serial "file:$EV/serial.log" &
	local qemu=$! i up=0
	# shellcheck disable=SC2064 # the process ids of now
	trap "kill $qemu $xvfb 2>/dev/null || true" EXIT
	for i in $(seq 1 $((BOOT_MINUTES * 2))); do
		sleep 30
		kill -0 "$qemu" 2>/dev/null || {
			echo "qemu exited"
			break
		}
		[ $((i % 2)) -eq 0 ] && shot "t$(printf '%02d' $((i / 2)))min"
		if [ "$up" = 0 ] && grep -a -q "SNAPPER-SESSION-UP" "$EV/serial.log" 2>/dev/null; then
			echo "session up at +$((i * 30))s"
			up=$i
		fi
		# Two more minutes for the shell to paint and another report.
		if [ "$up" != 0 ] && [ $((i - up)) -ge 4 ]; then
			session_picture
			break
		fi
		if grep -a -q -E 'Kernel panic|You are in emergency mode|Entering emergency mode' "$EV/serial.log" 2>/dev/null; then
			echo "emergency/panic seen"
			sleep 20
			shot emergency
			break
		fi
	done
	shot final
	kill "$qemu" 2>/dev/null || true
	wait "$qemu" 2>/dev/null || true
	[ -z "$xvfb" ] || kill "$xvfb" 2>/dev/null || true
	trap - EXIT
	log "serial: boot milestones"
	grep -a -E 'Linux version|bootc-root-setup|FAILED|DEPEND|emergency|SNAPPER-SESSION-UP|SNAPPER-REPORT-BEGIN' "$EV/serial.log" | cut -c1-240 | head -80 || true
	log "serial: last report"
	awk '/SNAPPER-REPORT-BEGIN/{buf=""} {buf=buf $0 "\n"} /SNAPPER-REPORT-END/{last=buf} END{printf "%s", last}' "$EV/serial.log" | tee "$EV/last-report.txt"
	session_allowed_save || echo "::warning::cannot save session-allowed.txt" >&2
	# The gate: the session process of the gate user (SESSION_PROCESS of
	# the desktop), reported by snapper-report on the serial console.
	if ! grep -a -q SNAPPER-SESSION-UP "$EV/serial.log"; then
		echo "::error::boot gate: the ${DESKTOP} session did not start in ${BOOT_MINUTES} min" >&2
		exit 1
	fi
	session_denials_gate
	pipewire_gate
	picture_gate
	echo "boot gate passed: ${DESKTOP} session up"
}

# ── firstboot: the release image, as a user gets it (#6008) ─────────────────
# Sends keys to the guest, one QMP send-key each (see firstboot-steps.txt).
sendkeys() {
	python3 -I - "$W/qmp.sock" "$@" <<'PY'
import json, socket, sys, time
s = socket.socket(socket.AF_UNIX); s.settimeout(30); s.connect(sys.argv[1])
f = s.makefile("rw"); json.loads(f.readline())
def cmd(name, **args):
    f.write(json.dumps({"execute": name, "arguments": args}) + "\n"); f.flush()
    while True:
        r = json.loads(f.readline())
        if "error" in r:
            sys.exit(str(r))
        if "return" in r:
            return
def press(*keys):
    cmd("send-key", keys=[{"type": "qcode", "data": k} for k in keys])
    time.sleep(0.2)
cmd("qmp_capabilities")
for token in sys.argv[2:]:
    if token.startswith("wait:"):
        time.sleep(int(token[5:]))
    elif token.startswith("text:"):
        for c in token[5:]:
            press({"-": "minus", " ": "spc"}.get(c, c))
    else:
        press(*token.split("+"))
PY
}

# Guest facts, without a change to the image: systemd takes the probe and its
# unit from SMBIOS credentials, and the probe writes to the serial console.
probe_credentials() {
	local probe unit dropin pair
	# shellcheck disable=SC2016 # the guest expands these
	probe='{
	echo "SNAPPER-FIRSTBOOT uptime=$(cut -d. -f1 /proc/uptime) dm=$(systemctl is-active display-manager.service)"
	# The wizard binary by its exact name: snapd has many processes that
	# name the ubuntu-desktop-init snap while it seeds.
	pgrep -x ubuntu_init >/dev/null && echo SNAPPER-WIZARD
	ps -eo user:20,args | grep "[g]nome-shell" | cut -c1-160 | sed "s/^/SNAPPER-PS /"
	loginctl list-sessions --no-legend | sed "s/^/SNAPPER-SESSION /"
	snap run network-manager.nmcli -t -f DEVICE,TYPE,STATE device 2>&1 | head -5
	echo SNAPPER-FIRSTBOOT-END
} >/dev/ttyS0'
	# One sample a process: serial-getty hangs up ttyS0 when it starts, and a
	# descriptor kept open across that hangup writes nothing more.
	unit='[Unit]
StartLimitIntervalSec=0
[Service]
ImportCredential=snapper.probe
ExecStart=/bin/sh %d/snapper.probe
Restart=always
RestartSec=20'
	dropin='[Unit]
Wants=snapper-probe.service'
	# The serial console of this architecture (ttyS0 or ttyAMA0).
	local tty="${CONSOLE:-ttyS0}"
	probe="${probe//ttyS0/${tty%%,*}}"
	smbios=()
	for pair in "snapper.probe=$probe" "systemd.extra-unit.snapper-probe.service=$unit" \
		"systemd.unit-dropin.multi-user.target=$dropin"; do
		smbios+=(-smbios "type=11,value=io.systemd.credential.binary:${pair%%=*}=$(printf '%s\n' "${pair#*=}" | base64 -w0)")
	done
}

# A numbered screenshot, with the time since power-on in the name and the log.
frame() {
	n=$((n + 1))
	local name
	name="$(printf '%03d-%04ds-%s' "$n" $((SECONDS - t0)) "$1")"
	echo "$name" | tee -a "$EV/frames.log"
	shot "$name"
}

# Is the account in the extrausers passwd file of the powered-off disk?
# 0 yes, 1 no, 2 the disk could not be read.
disk_has_account() {
	local loop part mnt="$W/firstboot-mnt" found=1 mounted=0 failed=0
	loop="$(sudo losetup --find --show --partscan "$DISK")" || return 2
	sudo udevadm settle || true
	mkdir -p "$mnt"
	for part in "${loop}"p*; do
		[ "$(sudo blkid -o value -s TYPE "$part" 2>/dev/null)" = ext4 ] || continue
		sudo mount -o ro "$part" "$mnt" || {
			failed=1
			continue
		}
		mounted=1
		if sudo find "$mnt" -path '*/lib/extrausers/passwd' -exec grep -H "^$1:" {} + |
			tee -a "$EV/account.txt" | grep -q .; then
			found=0
		fi
		sudo umount "$mnt"
	done
	sudo losetup -d "$loop"
	if [ "$found" != 0 ] && { [ "$mounted" = 0 ] || [ "$failed" = 1 ]; }; then
		return 2
	fi
	return "$found"
}

firstboot() {
	[ "$VARIANT" = release ] || {
		echo "firstboot checks the release image: set VARIANT=release" >&2
		exit 1
	}
	# The key list is for the GNOME wizard only.
	if [ "$DESKTOP" != gnome ]; then
		echo "firstboot: no key list for DESKTOP=${DESKTOP}, skipped"
		return 0
	fi
	EV="$EV/firstboot"
	DISK="$W/disk-firstboot.raw"
	mkdir -p "$EV"
	install_disk
	log "firstboot: boot the release image"
	local accel fw QEMU_CMD QEMU_ARGS smbios qemu n=0 t0=$SECONDS label keys seen=0 clean=0 found=0
	rm -f "$W/vars.fd" "$W/qmp.sock" "$EV/serial.log" "$EV/account.txt" "$EV/frames.log"
	qemu_setup
	probe_credentials
	"$QEMU_CMD" "${QEMU_ARGS[@]}" "${smbios[@]}" \
		-drive "file=$DISK,if=virtio,format=raw,cache=unsafe" \
		-display none \
		-qmp "unix:$W/qmp.sock,server=on,wait=off" \
		-netdev user,id=net0 -device virtio-net-pci,netdev=net0 \
		-serial "file:$EV/serial.log" &
	qemu=$!
	trap 'kill '"$qemu"' 2>/dev/null || true' EXIT
	# Wait for the wizard. The keys are sent even if the probe never sees it,
	# so the pictures show what was there instead.
	while [ $((SECONDS - t0)) -lt $((BOOT_MINUTES * 60)) ]; do
		sleep 20
		kill -0 "$qemu" 2>/dev/null || {
			echo "::error::firstboot: QEMU stopped during the boot" >&2
			exit 1
		}
		frame boot
		if grep -a -q '^SNAPPER-WIZARD' "$EV/serial.log"; then
			seen=1
			echo "wizard process seen at +$((SECONDS - t0))s" | tee -a "$EV/frames.log"
			break
		fi
	done
	# Time for the first page to paint.
	sleep 40
	while read -r label keys; do
		case "$label" in '' | '#'*) continue ;; esac
		# The wizard logs the new account in itself: type at a login screen
		# only when it did not.
		if [ "$label" = login ] && grep -a -q -E '^SNAPPER-SESSION .* snaptest ' "$EV/serial.log"; then
			echo "snaptest session already open, login keys not sent" | tee -a "$EV/frames.log"
			continue
		fi
		frame "${label}-before"
		# shellcheck disable=SC2086 # one word per key
		sendkeys $keys
		sleep 20
		frame "${label}-after"
	done <"$HERE/firstboot-steps.txt"
	frame desktop
	sendkeys meta_l+s || true # GNOME quick settings: the network menu
	sleep 5
	frame top-bar
	# The last report has the sessions and the NetworkManager devices.
	awk '/SNAPPER-FIRSTBOOT /{buf=""} {buf=buf $0 "\n"} /SNAPPER-FIRSTBOOT-END/{last=buf} END{printf "%s", last}' \
		"$EV/serial.log" | tee "$EV/last-report.txt"
	python3 -I -c 'import socket, sys; s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); f = s.makefile("rw"); f.readline()
for c in ("qmp_capabilities", "system_powerdown"): f.write("{\"execute\": \"%s\"}\n" % c); f.flush(); f.readline()' "$W/qmp.sock" || true
	# GNOME counts down 60 s before it powers off with a user logged in.
	for _ in $(seq 1 60); do
		kill -0 "$qemu" 2>/dev/null || {
			clean=1
			break
		}
		sleep 2
	done
	kill "$qemu" 2>/dev/null || true
	wait "$qemu" 2>/dev/null || true
	trap - EXIT
	disk_has_account snaptest || found=$?
	if [ "$found" = 2 ]; then
		echo "::error::firstboot: cannot read the test disk, so the account is unknown" >&2
		exit 1
	elif [ "$found" != 0 ]; then
		[ "$seen" = 1 ] || echo "::warning::firstboot: the probe never reported the wizard process" >&2
		[ "$clean" = 1 ] || echo "::warning::firstboot: the guest did not power off, the disk may miss its last writes" >&2
		echo "::error::firstboot: no snaptest account on the disk (see the pictures in evidence/firstboot)" >&2
		exit 1
	fi
	echo "firstboot: the account is on the disk; check the pictures for the login and the network menu"
}

# ── lifecycle: bootc switch (N -> N+1) and rollback on the installed disk ────
REGISTRY_PORT=5000
# registry:2, pinned by digest (read 2026-12-02), from mirror.gcr.io: the
# Docker Hub anonymous pull limit stopped run 47003347168 ("toomanyrequests").
REGISTRY_IMAGE="mirror.gcr.io/library/registry:2@sha256:a3d8aaa63ed8681a604f1dea0aa03f100d5895b6a58ace528858a7b332415373"

sshg() {
	ssh -p 2222 -i "$W/gate_key" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
		-o ConnectTimeout=5 -o BatchMode=yes -o LogLevel=ERROR gate@127.0.0.1 "$@"
}

vm_start() {
	local tag="$1"
	rm -f "$W/qmp.sock"
	qemu_setup
	# -no-reboot: a guest reboot ends QEMU, so vm_reboot can wait for it and
	# boot the disk again (run 47015560730 waited for 60 minutes without it).
	"$QEMU_CMD" "${QEMU_ARGS[@]}" -no-reboot \
		-drive "file=${DISK:-$W/disk.raw},if=virtio,format=raw,cache=unsafe" \
		-display none \
		-qmp "unix:$W/qmp.sock,server=on,wait=off" \
		-netdev user,id=net0,hostfwd=tcp:127.0.0.1:2222-:22 -device virtio-net-pci,netdev=net0 \
		-serial "file:$EV/serial-${tag}.log" &
	VM=$!
	local i
	for i in $(seq 1 60); do
		if sshg true 2>/dev/null; then
			echo "ssh up after $((i * 10))s ($tag)"
			return 0
		fi
		kill -0 "$VM" 2>/dev/null || break
		sleep 10
	done
	echo "::error::lifecycle: no SSH on the VM ($tag)" >&2
	tail -40 "$EV/serial-${tag}.log" >&2 || true
	return 1
}

vm_reboot() {
	sshg 'sudo systemctl reboot' || true
	local i
	for i in $(seq 1 90); do
		kill -0 "$VM" 2>/dev/null || break
		sleep 2
	done
	kill "$VM" 2>/dev/null || true
	wait "$VM" 2>/dev/null || true
}

vm_stop() {
	sshg 'sudo systemctl poweroff' 2>/dev/null || true
	local i
	for i in $(seq 1 30); do
		kill -0 "$VM" 2>/dev/null || return 0
		sleep 2
	done
	kill "$VM" 2>/dev/null || true
	wait "$VM" 2>/dev/null || true
}

expect_generation() {
	local want="$1" got
	got="$(sshg 'cat /usr/share/snapper/generation' 2>/dev/null || echo unreadable)"
	sshg 'sudo bootc status 2>&1 | head -40' | tee -a "$EV/lifecycle.log" || true
	echo "generation: want=$want got=$got" | tee -a "$EV/lifecycle.log"
	[ "$got" = "$want" ]
}

# Install one app from the store and open it in the session of the gate account
# (#6005). This is a gate for the app, not for the store: build-snapper.yml run
# 52037877528 showed the app open for 45 seconds on gnome, kde, xfce, cosmic,
# niri and pantheon. An app that was installed and did not stay open stops the
# VM and fails the build. An install that fails after three tries (store outage,
# no network) or a result that never came back over SSH is a warning: the
# store is not ours, and no app ran, so nothing is known about the session.
#
# The app starts after the session has made its socket. On Tuna, run 52037877528
# (at 68 seconds) and run 52447906977 (after waiting 120 seconds) both found no
# socket because tuna-compositor exited on boot 2+ when $XDG_CACHE_HOME/tuna
# created on boot 1 under umask 0002 had group-write bits (fixed in
# tuna-desktop-session/scripts/run-session.sh). The wait stays so a slow session
# still settles and the log ("wayland-<n> after <t>s" or "no socket after 120s")
# distinguishes a dead app from a compositor that made no socket.
#
# It records what a dead app needs for a diagnosis: the sockets in the runtime
# directory and in those of the snaps, the Wayland messages of the app, and
# the AppArmor and seccomp denials and all other messages about it in the
# journal. Run 51158370060 had only the first directory and AppArmor, and its
# log did not show why the app had no display.
STORE_APP=gnome-calculator
store_app_report() {
	log "lifecycle: open a store app ($STORE_APP)"
	sshg "rc=1
		for try in 1 2 3; do
			sudo timeout 600 snap install $STORE_APP >/tmp/store-install.out 2>&1; rc=\$?
			[ \$rc = 0 ] && break
			echo \"snap install attempt \$try failed with \$rc\"; sleep 15
		done
		tail -3 /tmp/store-install.out; echo store-install-exit=\$rc
		[ \$rc = 0 ] || exit 0
		snap connections $STORE_APP
		export XDG_RUNTIME_DIR=/run/user/\$(id -u)
		export DBUS_SESSION_BUS_ADDRESS=unix:path=\$XDG_RUNTIME_DIR/bus
		waited=0
		for i in \$(seq 1 60); do
			for s in \$XDG_RUNTIME_DIR/wayland-[0-9]; do [ -S \$s ] && export WAYLAND_DISPLAY=\${s##*/} && break; done
			[ -n \"\${WAYLAND_DISPLAY:-}\" ] && break
			sleep 2; waited=\$((waited + 2))
		done
		if [ -n \"\${WAYLAND_DISPLAY:-}\" ]; then echo \"--- sockets, \$WAYLAND_DISPLAY after \${waited}s\"; else echo \"--- sockets, no socket after \${waited}s\"; fi
		ls -la \$XDG_RUNTIME_DIR | grep -i wayland
		sudo find \$XDG_RUNTIME_DIR/snap.* -maxdepth 1 -type s -ls
		echo \"--- app, WAYLAND_DISPLAY=\${WAYLAND_DISPLAY:-unset}\"
		since=\$(date '+%F %T')
		WAYLAND_DEBUG=1 timeout 45 snap run $STORE_APP >/tmp/store-app.out 2>&1; echo store-app-exit=\$?
		echo '--- Wayland messages, first 40 and last 40'
		grep -E '^ *\[ *[0-9.]+\]' /tmp/store-app.out >/tmp/store-app.wayland
		head -40 /tmp/store-app.wayland; echo ...; tail -40 /tmp/store-app.wayland
		echo '--- other output'
		grep -vE '^ *\[ *[0-9.]+\]' /tmp/store-app.out | tail -40
		echo '--- AppArmor and seccomp denials'
		sudo journalctl --since \"\$since\" -o cat --no-pager | grep -E 'DENIED|type=1326|SECCOMP' | grep -F snap.$STORE_APP | tail -40
		echo '--- snapd and session messages'
		sudo journalctl --since \"\$since\" -o short-monotonic --no-pager | grep -E 'snapd|$STORE_APP|snapper-link-wayland|[Ww]ayland' | grep -vE 'DENIED|type=1326|SECCOMP' | tail -40
		sudo journalctl -b -o short-monotonic --no-pager | grep -F snapper-link-wayland: | tail -5
		if [ -z \"\${WAYLAND_DISPLAY:-}\" ]; then
			echo '--- session journal (no socket)'
			sudo journalctl -b _UID=\$(id -u) -o short-monotonic --no-pager | grep -v -E 'apparmor=\"ALLOWED\"|SYSCALL|RTKit' | tail -25
		fi" \
		2>&1 | tee -a "$EV/lifecycle.log" "$EV/store-app.log" || true
	# timeout stops an app that is still open after 45 seconds with 124.
	if grep -q '^store-app-exit=124$' "$EV/store-app.log"; then
		echo "store app: $STORE_APP stayed open for 45 seconds" | tee -a "$EV/facts.txt"
	elif grep -q '^store-install-exit=0$' "$EV/store-app.log" && grep -q '^store-app-exit=' "$EV/store-app.log"; then
		echo "::error::lifecycle: the store app $STORE_APP did not stay open on $DESKTOP (#6005)"
		echo "store app: $STORE_APP did not stay open" >>"$EV/facts.txt"
		vm_stop
		exit 1
	else
		echo "::warning::lifecycle: the store app $STORE_APP did not run on $DESKTOP: no install, or no result over SSH (#6005)"
		echo "store app: $STORE_APP did not run" >>"$EV/facts.txt"
	fi
}

lifecycle() {
	log "lifecycle: next image with generation=next"
	printf 'FROM %s\nRUN echo next >/usr/share/snapper/generation\nLABEL containers.bootc=1\n' "$IMAGE" >"$W/Containerfile.next"
	sudo podman build -t "localhost/snapper:${DESKTOP}-next" -f "$W/Containerfile.next" "$W"
	sudo podman rm -f snapper-registry >/dev/null 2>&1 || true
	# Pulled with retries, from the mirror and then from Docker Hub: one pull
	# from mirror.gcr.io failed on main (run 47158474983).
	local src pulled=""
	for src in "$REGISTRY_IMAGE" "docker.io/library/${REGISTRY_IMAGE#mirror.gcr.io/library/}" "$REGISTRY_IMAGE"; do
		if sudo podman pull -q "$src"; then
			pulled="$src"
			break
		fi
		sleep 15
	done
	[ -n "$pulled" ] || {
		echo "::error::lifecycle: cannot pull the registry image" >&2
		exit 1
	}
	sudo podman run -d --name snapper-registry -p "0.0.0.0:${REGISTRY_PORT}:5000" "$pulled"
	sleep 3
	sudo podman push --tls-verify=false "localhost/snapper:${DESKTOP}-next" "localhost:${REGISTRY_PORT}/snapper:${DESKTOP}-next"
	local next="10.0.2.2:${REGISTRY_PORT}/snapper:${DESKTOP}-next"
	: >"$EV/lifecycle.log"
	trap 'kill "$VM" 2>/dev/null || true' EXIT

	log "lifecycle: boot N"
	vm_start n
	expect_generation base
	# SSH is up, so the VM has an address; NetworkManager must be what gave it.
	sshg 'sudo snap run network-manager.nmcli -t -f DEVICE,TYPE,STATE device; sudo journalctl -b -k -o cat --no-pager | grep DENIED | grep -i networkmanager | tail -5' 2>&1 | tee -a "$EV/lifecycle.log" || true
	if ! grep -q ':ethernet:connected$' "$EV/lifecycle.log"; then
		echo "::error::lifecycle: NetworkManager does not run the wired interface" >&2
		vm_stop
		exit 1
	fi
	log "lifecycle: bootc switch to $next"
	# In the background inside the VM, so the log shows how far a slow or
	# stuck pull got (run 46991836852: no output for 40 minutes).
	sshg "sudo systemd-run --unit=snapper-switch --collect -E RUST_LOG=info \
		-p StandardOutput=file:/var/tmp/snapper-switch.log -p StandardError=file:/var/tmp/snapper-switch.log \
		bootc switch --transport registry $next"
	local i state=""
	for i in $(seq 1 60); do
		sleep 20
		state="$(sshg 'systemctl show -p ActiveState --value snapper-switch 2>/dev/null; systemctl show -p Result --value snapper-switch 2>/dev/null' | tr '\n' ' ')"
		echo "+$((i * 20))s switch: $state | $(sshg 'tail -c 300 /var/tmp/snapper-switch.log 2>/dev/null | tr "\n\r" "  "' 2>/dev/null | tail -c 200)"
		case "$state" in active* | activating*) ;; *) break ;; esac
	done
	sshg 'cat /var/tmp/snapper-switch.log' 2>&1 | tee -a "$EV/lifecycle.log" | tail -40
	if [ "$i" = 60 ]; then
		sshg 'sudo journalctl -b --no-pager -n 80; ps -eo pid,etime,pcpu,args | grep -E "bootc|skopeo|podman" | grep -v grep; df -h /sysroot' 2>&1 | tee -a "$EV/lifecycle.log" | tail -60
		echo "::error::lifecycle: bootc switch did not finish in 20 minutes" >&2
		vm_stop
		exit 1
	fi
	vm_reboot

	log "lifecycle: boot N+1"
	vm_start n1
	if ! expect_generation next; then
		echo "::error::lifecycle: after bootc switch the system does not run the next image" >&2
		vm_stop
		exit 1
	fi
	log "lifecycle: bootc rollback"
	sshg 'sudo bootc rollback' 2>&1 | tee -a "$EV/lifecycle.log"
	vm_reboot

	log "lifecycle: boot after rollback"
	vm_start rollback
	if ! expect_generation base; then
		echo "::error::lifecycle: after bootc rollback the system does not run image N" >&2
		vm_stop
		exit 1
	fi
	store_app_report
	vm_stop
	trap - EXIT
	sudo podman rm -f snapper-registry >/dev/null 2>&1 || true
	echo "lifecycle passed: N -> switch -> N+1 -> rollback -> N" | tee -a "$EV/lifecycle.log"
}

# ── live: the installer medium's live boot of the installed disk ─────────────
# Adds or removes `tunaos.live` on every boot entry of the disk's ESP.
esp_kargs() {
	local mode="$1" loop part mnt="$W/esp"
	loop="$(sudo losetup --find --show --partscan "${DISK:-$W/disk.raw}")"
	sudo udevadm settle || true
	mkdir -p "$mnt"
	for part in "${loop}"p*; do
		[ "$(sudo blkid -o value -s TYPE "$part" 2>/dev/null)" = vfat ] || continue
		sudo mount "$part" "$mnt"
		local f
		for f in "$mnt"/loader/entries/*.conf; do
			sudo sed -i -e 's/ tunaos\.live//g' "$f"
			[ "$mode" = add ] && sudo sed -i -e '/^options /s/$/ tunaos.live/' "$f"
			grep '^options' "$f"
		done
		sudo umount "$mnt"
	done
	sudo losetup -d "$loop"
}

live() {
	: >"$EV/live.log"
	# A fresh disk whose first boot is the live one, as on a medium: snapd
	# seeds into the RAM overlay. Booting an already-seeded disk live makes
	# snapd regenerate every AppArmor profile for the overlay root, and GDM
	# gave up before that ended (run 47175911061: "Session never registered").
	export DISK="$W/disk-live.raw"
	install_disk
	trap 'kill "$VM" 2>/dev/null || true' EXIT
	log "live: boot with tunaos.live"
	esp_kargs add | tee -a "$EV/live.log"
	vm_start live
	sshg 'cat /proc/cmdline' | tee -a "$EV/live.log"
	local overlay setup
	overlay="$(sshg 'sudo journalctl -b -o cat --no-pager | grep -m1 "medium-live-root: upper"' 2>/dev/null || true)"
	setup="$(sshg 'systemctl is-active medium-live-setup.service; sudo journalctl -b -u medium-live-setup.service --no-pager -o cat | tail -30' 2>&1 || true)"
	printf 'overlay: %s\nsetup:\n%s\n' "$overlay" "$setup" | tee -a "$EV/live.log"
	case "$setup" in
	active*) ;;
	*)
		echo "::error::live boot: medium-live-setup did not succeed" >&2
		vm_stop
		exit 1
		;;
	esac
	local i session=""
	desktop_specs
	for i in $(seq 1 100); do
		session="$(sshg "ps -eo user:20,args | grep -E '^liveuser +.*${SESSION_PROCESS}' | grep -v grep | head -1" 2>/dev/null || true)"
		[ -n "$session" ] && break
		sleep 15
	done
	# The frontend: the launcher stamps $XDG_RUNTIME_DIR/tuna-installer-ready
	# once its window is up (installer-medium/frontends/medium-live-installer).
	local ready=""
	if [ -n "$session" ] && sshg 'test -f /usr/lib/systemd/user/snapper-live-installer.service' 2>/dev/null; then
		for i in $(seq 1 30); do
			ready="$(sshg 'sudo find /run/user -maxdepth 2 -name tuna-installer-ready 2>/dev/null' || true)"
			[ -n "$ready" ] && break
			sleep 10
		done
		sshg 'sudo -u liveuser XDG_RUNTIME_DIR=/run/user/$(id -u liveuser) systemctl --user status snapper-live-installer.service --no-pager -n 30' 2>&1 | tee -a "$EV/live.log" || true
		if [ -z "$ready" ]; then
			shot live-no-installer
			echo "::error::live boot: the installer frontend did not report ready" >&2
			vm_stop
			exit 1
		fi
		echo "installer ready: $ready" | tee -a "$EV/live.log"
		sleep 45
		shot live-installer
		sshg 'sudo journalctl -b _UID=$(id -u liveuser) --no-pager -o cat | grep -i -E "gnome-setup|gtk|gdk|wayland|setup" | tail -40; sudo ls -la /run/user/$(id -u liveuser)/' 2>&1 | tee -a "$EV/live.log" || true
	fi
	shot live-session
	sshg 'id liveuser; loginctl list-sessions --no-legend; sudo touch /var/tmp/snapper-live-marker' 2>&1 | tee -a "$EV/live.log"
	vm_stop
	if [ -z "$overlay" ] || [ -z "$session" ]; then
		echo "::error::live boot: overlay='${overlay:-none}' session='${session:-none}'" >&2
		exit 1
	fi
	echo "live session: $session" | tee -a "$EV/live.log"

	log "live: boot without tunaos.live; nothing of the live boot may persist"
	esp_kargs remove | tee -a "$EV/live.log"
	vm_start installed
	local left
	left="$(sshg 'ls /var/tmp/snapper-live-marker 2>/dev/null; id liveuser 2>/dev/null' || true)"
	vm_stop
	trap - EXIT
	if [ -n "$left" ]; then
		echo "::error::live boot wrote to the disk: $left" >&2
		exit 1
	fi
	echo "live passed: RAM overlay, live session, nothing persisted" | tee -a "$EV/live.log"
}

"$@"
