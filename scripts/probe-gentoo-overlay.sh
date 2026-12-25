#!/usr/bin/env bash
# Can Portage resolve and build the Pantheon ebuilds in gentoo-overlay/ (#5436)?
# It builds no image and publishes nothing.
#
# Usage: probe-gentoo-overlay.sh {list|run|probe|report}
#
#   list    Print the selected atoms. Refuse a name that the overlay lacks.
#   run     Inside the Gentoo stage3: configure Portage, then `probe`.
#   probe   Phase A (resolve) and phase B (build). Records results only.
#   report  Print the table and the failure logs. This gives the verdict: it
#           exits 1 unless every package resolved and built.
#
# Environment:
#   PROBE_PACKAGES       category/name list; empty selects every ebuild except
#                        gnome-initial-setup, which guppy:gnome already builds
#   PROBE_OUT            results and logs (default /out)
#   PROBE_LIMIT_SECONDS  stop the emerges this long after the start
#   PROBE_VDB, PROBE_LOGDIR  Portage's package database and build logs
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OVERLAY="${REPO}/gentoo-overlay"
OUT="${PROBE_OUT:-/out}"
LIMIT="${PROBE_LIMIT_SECONDS:-18000}"
VDB="${PROBE_VDB:-/var/db/pkg}"
LOGDIR="${PROBE_LOGDIR:-/var/log/portage-probe}"
DEFAULT_EXCLUDE="gnome-extra/gnome-initial-setup"

# Keywords and USE flags that the Pantheon ebuilds need from ::gentoo packages.
# The `emerge` section of the pantheon profile will need the same list.
# Measured 2026-12-23 with `emerge --pretend` on the pinned stage3: without any
# one of the USE lines the set does not resolve, and no ::gentoo package needs
# a ~amd64 keyword.
PANTHEON_GENTOO_KEYWORDS=()
PANTHEON_GENTOO_USE=(
	# greeter: Vala bindings; without non-root the greeter runs as root
	# (docs/PANTHEON-BASES.md)
	"x11-misc/lightdm non-root vala"
	# settings-daemon: app-misc/geoclue:2.0[vala]
	"app-misc/geoclue vala"
	# settings-daemon: sys-apps/fwupd[introspection]
	"sys-apps/fwupd introspection"
	# fwupd[introspection] needs it
	"dev-libs/libxmlb introspection"
	# files: net-libs/libcloudproviders[vala]
	"net-libs/libcloudproviders vala"
	# gala: app-i18n/ibus[vala]
	"app-i18n/ibus vala"
	# datetime indicator: libecal, libedataserver and libical-glib bindings
	"gnome-extra/evolution-data-server vala"
	"dev-libs/libical vala"
	# network indicator: libnm and libnma bindings
	"net-misc/networkmanager vala"
	"net-libs/libnma vala"
	# quick settings and session indicator: sys-apps/accountsservice[vala]
	"sys-apps/accountsservice vala"
)

die() {
	echo "ERROR: $*" >&2
	exit 2
}

# One `=category/name-version::tunaos` atom per selected ebuild.
list_atoms() {
	local ebuild category name selected=() wanted found
	local -A known=()
	for ebuild in "${OVERLAY}"/*/*/*.ebuild; do
		name="$(basename "$(dirname "$ebuild")")"
		category="$(basename "$(dirname "$(dirname "$ebuild")")")"
		known["${category}/${name}"]+="=${category}/$(basename "$ebuild" .ebuild)::tunaos"$'\n'
	done
	# read, not word splitting: a glob in the input must stay text.
	IFS=$' \t\n' read -r -d '' -a selected < <(printf '%s\0' "${PROBE_PACKAGES:-}")
	if ((${#selected[@]} == 0)); then
		for found in "${!known[@]}"; do
			[[ "$found" == "$DEFAULT_EXCLUDE" ]] || selected+=("$found")
		done
	fi
	for wanted in "${selected[@]}"; do
		[[ -n "${known[$wanted]:-}" ]] || die "not a package in gentoo-overlay/: ${wanted@Q}"
	done
	for wanted in "${selected[@]}"; do printf '%s' "${known[$wanted]}"; done | sort -u
}

load_atoms() {
	local text
	text="$(list_atoms)" || exit 2
	mapfile -t ATOMS <<<"$text"
}

cpv_of() {
	local cpv="${1#=}"
	printf '%s\n' "${cpv%%::*}"
}

# File name for a package: no slash, and no colon (upload-artifact refuses it).
slug_of() {
	cpv_of "$1" | tr '/:' '__'
}

# Seconds left for emerge. SECONDS starts at 0 with this script.
limited() {
	local left=$((LIMIT - SECONDS))
	((left > 0)) || return 124
	timeout --kill-after=120 "$left" "$@"
}

# The Portage setup of Containerfile.gentoo, as far as it changes what resolves.
# tests/test_guppy_pantheon_overlay_probe_workflow.py compares the two files.
setup_portage() {
	local nproc profile
	nproc="$(nproc)"
	local common="--jobs=${nproc} --load-average=${nproc} --getbinpkg"

	limited emerge --sync --quiet
	profile="$(eselect profile list | awk '/desktop.*systemd/ && !/32/ && !seen++ {print $2}')"
	[[ -n "$profile" ]] || die "no desktop systemd profile"
	eselect profile set "$profile"

	{
		echo 'FEATURES="-ipc-sandbox -network-sandbox -pid-sandbox getbinpkg"'
		echo 'ACCEPT_LICENSE="*"'
		echo 'USE="dracut nftables systemd X wayland dbus gtk gnome qt6 plasma opengl harfbuzz alsa pulseaudio x264 x265 aac mp3 opus vpx libaom encode ffmpeg gstreamer"'
		echo "MAKEOPTS=\"-j${nproc}\""
		echo "EMERGE_DEFAULT_OPTS=\"${common} --binpkg-respect-use=n\""
		echo "PORTAGE_LOGDIR=\"${LOGDIR}\""
	} >>/etc/portage/make.conf
	mkdir -p /etc/portage/{binrepos.conf,repos.conf,package.use,package.mask,package.accept_keywords}
	cat >/etc/portage/binrepos.conf/gentoobinhost.conf <<-'EOF'
		[gentoobinhost]
		priority = 9999
		sync-uri = https://distfiles.gentoo.org/releases/amd64/binpackages/23.0/x86-64/
	EOF
	getuto

	# Base stage pins.
	cat >/etc/portage/package.use/tunaos-base <<-'EOF'
		sys-apps/systemd boot
		media-video/pipewire extra -ffmpeg
		gui-libs/wlroots x11-backend
		app-accessibility/brltty python
		media-libs/gst-plugins-bad -vulkan
		sys-libs/minizip-ng compat
		gui-libs/gtk -vulkan
		*/* -abi_x86_32
	EOF
	# The stage3 is an OpenRC one. As in the base stage, this moves it to
	# systemd before a desktop package is resolved.
	limited emerge --verbose --deep --newuse @world

	# Desktop stage pins, after @world as in the Containerfile.
	cat >/etc/portage/package.use/tunaos-desktops <<-'EOF'
		kde-plasma/kwin lock
		kde-plasma/kwin-x11 lock
		net-libs/ngtcp2 gnutls
		sys-libs/zlib minizip
		gnome-base/gnome-control-center networkmanager
		gnome-base/gnome-shell networkmanager
		dev-libs/libdbusmenu gtk3
		net-misc/freerdp server
	EOF
	echo "sys-auth/elogind" >/etc/portage/package.mask/tunaos-systemd
	echo "EMERGE_DEFAULT_OPTS=\"${common} --binpkg-respect-use=y\"" >>/etc/portage/make.conf

	rm -rf /var/db/repos/tunaos
	cp -a "$OVERLAY" /var/db/repos/tunaos
	printf '[tunaos]\nlocation = /var/db/repos/tunaos\nauto-sync = no\n' \
		>/etc/portage/repos.conf/tunaos.conf

	printf '%s\n' "${PANTHEON_GENTOO_USE[@]}" >/etc/portage/package.use/tunaos-pantheon
	{
		echo '*/*::tunaos ~amd64'
		((${#PANTHEON_GENTOO_KEYWORDS[@]} == 0)) ||
			printf '%s ~amd64\n' "${PANTHEON_GENTOO_KEYWORDS[@]}"
	} >/etc/portage/package.accept_keywords/tunaos-pantheon
}

# resolve LOG ATOM... — autounmask reports the keyword and USE changes that
# Portage wants and exits 1; it writes nothing.
resolve() {
	local log="$1" rc=0
	shift
	limited emerge --pretend --verbose --autounmask=y --autounmask-keep-keywords=n \
		--autounmask-write=n --autounmask-continue=n "$@" >"$log" 2>&1 || rc=$?
	case "$rc" in
	0) echo pass ;;
	124 | 137) echo "not run" ;;
	*) echo fail ;;
	esac
}

# build ATOM... — dependencies may come from the binhost, overlay packages not.
build() {
	local rc=0
	echo "==> emerge $*"
	limited emerge --verbose --oneshot --keep-going --autounmask=n \
		--usepkg-exclude "$OVERLAY_NAMES" "$@" 2>&1 | tee -a "${OUT}/build.log" || rc=$?
	echo "==> emerge exited ${rc}"
	((rc == 0)) || BUILD_EXIT="$rc"
}

build_state() {
	local cpv="$1" repository="${VDB}/$1/repository"
	# First: a package whose postinst failed is in the database too. The sed
	# pipe has no `grep -q`: an early exit there would fail it under pipefail.
	if grep -rqsF "ERROR: ${cpv}::tunaos failed" "$LOGDIR" ||
		sed -n '/failed to build, install/,$p' "${OUT}/build.log" | grep -F "(${cpv}:" >/dev/null; then
		echo failed
	elif [[ -f "$repository" && "$(<"$repository")" == tunaos ]]; then
		echo built
	else
		echo "not run"
	fi
}

probe() {
	local atom state log cpv resolved=()
	mkdir -p "${OUT}"/{resolve,build,logs}
	: >"${OUT}/build.log"

	echo "==> Phase A: resolve"
	for atom in "${ATOMS[@]}"; do
		state="$(resolve "${OUT}/logs/resolve-$(slug_of "$atom").log" "$atom")"
		echo "$state" >"${OUT}/resolve/$(slug_of "$atom")"
		echo "${state}: ${atom}"
		[[ "$state" != pass ]] || resolved+=("$atom")
	done
	state="$(resolve "${OUT}/logs/resolve-whole-set.log" "${ATOMS[@]}")"
	echo "$state" >"${OUT}/resolve/whole-set"
	echo "${state}: whole set"

	echo "==> Phase B: build"
	BUILD_EXIT=0
	OVERLAY_NAMES="$(cd "$OVERLAY" && printf '%s\n' */*/*.ebuild | cut -d/ -f1,2 | sort -u | tr '\n' ' ')"
	if ((${#resolved[@]} == 0)); then
		BUILD_EXIT="not run"
	elif [[ "$state" == pass ]] ||
		[[ "$(resolve "${OUT}/logs/resolve-resolved-set.log" "${resolved[@]}")" == pass ]]; then
		build "${resolved[@]}"
	else
		# One transaction is impossible, so measure each package on its own.
		for atom in "${resolved[@]}"; do
			[[ "$(build_state "$(cpv_of "$atom")")" != "not run" ]] || build "$atom"
		done
	fi
	for atom in "${ATOMS[@]}"; do
		cpv="$(cpv_of "$atom")"
		build_state "$cpv" >"${OUT}/build/$(slug_of "$atom")"
	done
	echo "$BUILD_EXIT" >"${OUT}/build/whole-set"

	# Keep the logs of the overlay packages and of every failed dependency.
	[[ -d "$LOGDIR" ]] || return 0
	find "$LOGDIR" -type f -name '*.log' -print0 | while IFS= read -r -d '' log; do
		if grep -qE 'Repository: +tunaos|ERROR: .* failed' "$log"; then
			state="$(basename "$log")"
			install -m 0644 "$log" "${OUT}/logs/build-${state//:/_}"
		fi
	done
}

result() {
	if [[ -s "$1" ]]; then cat "$1"; else echo "not run"; fi
}

# The leading bar keeps the runner from reading a log line as a command.
show_tail() {
	printf '\n==> %s\n' "$1"
	tail -n 60 "$1" | sed 's/^/| /'
}

report() {
	local atom slug resolved built bad=0 log table
	table="| Package | Resolve | Build |"$'\n'"| :--- | :--- | :--- |"$'\n'
	for atom in "${ATOMS[@]}"; do
		slug="$(slug_of "$atom")"
		resolved="$(result "${OUT}/resolve/${slug}")"
		built="$(result "${OUT}/build/${slug}")"
		[[ "$resolved" == pass && "$built" == built ]] || bad=$((bad + 1))
		table+="| \`$(cpv_of "$atom")\` | ${resolved} | ${built} |"$'\n'
	done
	resolved="$(result "${OUT}/resolve/whole-set")"
	built="$(result "${OUT}/build/whole-set")"
	case "$built" in
	"not run") ;;
	*) built="exit ${built}" ;;
	esac
	table+="| \`whole set\` | ${resolved} | ${built} |"$'\n'
	[[ "$resolved" == pass && "$built" == "exit 0" ]] || bad=$((bad + 1))

	for atom in "${ATOMS[@]}"; do
		slug="$(slug_of "$atom")"
		log="${OUT}/logs/resolve-${slug}.log"
		[[ "$(result "${OUT}/resolve/${slug}")" == pass || ! -f "$log" ]] || show_tail "$log"
	done
	log="${OUT}/logs/resolve-whole-set.log"
	[[ "$resolved" == pass || ! -f "$log" ]] || show_tail "$log"
	for log in "${OUT}"/logs/build-*.log; do
		if [[ -f "$log" ]] && grep -qE 'ERROR: .* failed' "$log"; then show_tail "$log"; fi
	done

	printf '\n%s\n' "$table"
	[[ -z "${GITHUB_STEP_SUMMARY:-}" ]] || printf '%s\n' "$table" >>"$GITHUB_STEP_SUMMARY"
	echo "${bad} of $((${#ATOMS[@]} + 1)) rows did not pass."
	((bad == 0))
}

case "${1:-}" in
list) list_atoms ;;
run)
	load_atoms
	mkdir -p "$OUT"
	setup_portage
	probe
	;;
probe)
	load_atoms
	probe
	;;
report)
	load_atoms
	report
	;;
*) die "usage: $0 {list|run|probe|report}" ;;
esac
