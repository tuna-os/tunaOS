#!/usr/bin/env bash
set -euo pipefail
set -E

desktop="${1:?usage: verify-desktop-experience.sh <gnome|kde|niri|cosmic|xfce|pantheon|tuna> [--runtime]}"
mode="${2:-build}"
if [[ "$mode" == --runtime ]]; then
	echo "tunaos desktop contract starting: desktop=${desktop}" | tee /dev/ttyS0 2>/dev/null || true
	# The serial gate only sees console output; mirror stderr there too so a
	# failing require_* names its missing path instead of dying silently.
	exec 2> >(tee /dev/ttyS0 >&2)
fi

# At runtime the E2E gate greps ttyS0 for a contract marker; a silent early
# exit (e.g. a require_* failing under set -e) would leave the gate waiting
# out its full timeout with no evidence. Guarantee a terminal FAIL marker on
# any premature death; the normal paths below disarm this trap.
marker_emitted=0
# BASH_LINENO/BASH_COMMAND inside an EXIT trap do not name the failed command,
# so record the real location when an unguarded command dies (errtrace).
err_line=""
err_command=""
emit_fail_on_early_exit() {
	local rc=$?
	if [[ "$mode" == --runtime && "$rc" -ne 0 && "$marker_emitted" -eq 0 ]]; then
		# The static assertions run before the runtime summary block below.  Keep
		# their failure actionable in a serial-only Gate: without this, the
		# harness only gets `early_exit rc=1` and cannot distinguish a missing
		# session, portal, keyring, or display-manager unit.
		local line="${err_line:-${BASH_LINENO[0]:-unknown}}"
		local command="${err_command:-${BASH_COMMAND:-unknown}}"
		local stack="" i
		for i in "${!BASH_LINENO[@]}"; do
			stack+=" ${BASH_SOURCE[$i]:-?}:${BASH_LINENO[$i]:-?}:${FUNCNAME[$((i + 1))]:-main}"
		done
		printf 'TUNAOS_DESKTOP_CONTRACT_FAIL desktop=%s reason=early_exit rc=%s line=%s command=%q stack=%s\n' \
			"${desktop}" "${rc}" "${line}" "${command}" "${stack:-none}" | tee /dev/ttyS0 2>/dev/null || true
	fi
}
trap 'err_line="${BASH_LINENO[0]:-unknown}"; err_command="${BASH_COMMAND:-unknown}"' ERR
trap emit_fail_on_early_exit EXIT

source /run/context/build_scripts/lib.sh 2>/dev/null || true
detected_os 2>/dev/null || true

# A desktop with no compiled locales shows an empty language page (tunaOS#4517).
# Build only: the script is not in the image. Hummingbird and Gentoo install no
# locale set. Bases whose locale count no build log has measured only warn.
if [[ "$mode" == build && -x /run/context/build_scripts/checks/verify-locales.sh ]]; then
	if [[ "${IS_HUMMINGBIRD:-false}" == true || "${IS_GENTOO:-false}" == true ]]; then
		echo "locales: not checked, this base installs no locale set"
	elif [[ "${IS_FEDORA:-false}" == true || "${IS_ELN:-false}" == true ||
		"${IS_RHEL:-false}" == true || "${IS_ALMALINUX:-false}" == true ||
		"${IS_ALMALINUXKITTEN:-false}" == true || "${IS_CENTOS:-false}" == true ||
		"${IS_WOLFI:-false}" == true ]]; then
		/run/context/build_scripts/checks/verify-locales.sh fail
	else
		/run/context/build_scripts/checks/verify-locales.sh warn
	fi
fi

# Tuna Desktop ships on Arch (pacman), the RPM bases, the apt bases, Gentoo
# (Portage) and Wolfi (apk). Query the native database for installed names and file owners,
# never virtual provides or a repository's availability (adapted from
# tunaOS#3194).
tuna_package_backend() {
	if command -v pacman >/dev/null 2>&1; then
		echo pacman
	# An rpm binary alone (installable on Debian) is not an RPM base.
	elif command -v rpm >/dev/null 2>&1 && rpm -q rpm >/dev/null 2>&1; then
		echo rpm
	elif command -v dpkg-query >/dev/null 2>&1; then
		echo dpkg
	# Wolfi keeps its installed database in /usr/lib/apk (/lib links there).
	elif command -v apk >/dev/null 2>&1 && [[ -f /usr/lib/apk/db/installed ]]; then
		echo apk
	elif [[ -d "${TUNAOS_PORTAGE_DB:-/var/db/pkg}" ]]; then
		local package_dir
		for package_dir in "${TUNAOS_PORTAGE_DB:-/var/db/pkg}"/*/*; do
			if [[ -d "$package_dir" && (-r "$package_dir/PF" || -r "$package_dir/CONTENTS") ]]; then
				echo portage
				return
			fi
		done
		echo "no supported Tuna package backend (pacman, rpm, dpkg, apk or portage) in this image" >&2
		return 1
	else
		echo "no supported Tuna package backend (pacman, rpm, dpkg, apk or portage) in this image" >&2
		return 1
	fi
}

tuna_installed_package_names() {
	case "$1" in
	pacman) pacman -Qq ;;
	rpm) rpm -qa --qf '%{NAME}\n' ;;
	# Installed only, read from the second (state) character: the first is the
	# selection, so a held install is `hi`, and removed-but-not-purged is `rc`.
	dpkg) dpkg-query -W -f '${db:Status-Abbrev} ${Package}\n' | awk 'substr($1, 2, 1) == "i" { print $2 }' ;;
	# Installed names only, one per line (measured on wolffish:tuna).
	apk) apk info -q ;;
	# Portage's installed package database is authoritative and part of Portage
	# itself; gentoolkit's qlist is not present in a minimal stage3 image.
	portage)
		local package_dir pf
		for package_dir in "${TUNAOS_PORTAGE_DB:-/var/db/pkg}"/*/*; do
			[[ -d "$package_dir" ]] || continue
			if [[ -r "$package_dir/PF" ]]; then
				IFS= read -r pf <"$package_dir/PF"
			else
				pf="${package_dir##*/}"
			fi
			if [[ "$pf" =~ ^(.+)-[0-9][0-9A-Za-z._-]*$ ]]; then
				printf '%s\n' "${BASH_REMATCH[1]}"
			fi
		done
		;;
	*) return 1 ;;
	esac
}

# tuna_greeter_contract BACKEND [ROOT]: GDM is the only login path of Tuna.
#
# Two programs had the name tuna-greeter. The greetd greeter left the package
# in 1.0.0-beta.2 release 2 (tuna-os/tunaos-packages#950) and must not return.
# Since beta.4 the name is GDM's own login screen (tuna-os/tuna-desktop#1164),
# which the package installs inactive (tuna-os/tunaos-packages#1187). Its user
# unit tells them apart. marlin (pacman, tunaOS#6176) and wolffish (apk,
# tunaOS#6260) start it through the tuna-greeter hook on GDM 49 or newer. On
# every other base, and on GDM 48 or older, an image that starts it is an error.
tuna_greeter_contract() {
	local backend="$1" root="${2:-}" binary active
	local unit="$root/usr/lib/systemd/user/tuna-greeter.service"
	local drop_in="gnome-session@gnome-login.target.d/gnome-login.session.conf"
	local override="" expected="$root/etc/systemd/user/$drop_in"
	if [[ "$backend" == pacman || "$backend" == apk ]] && grep -qsx 'Requires=org.gnome.Shell@gdm.service' "$root/usr/lib/systemd/user/$drop_in"; then
		override="$expected"
		cmp -s "$root/usr/share/tuna-desktop/greeter/gnome-login.session.conf" "$override" && [[ -e "$unit" ]] || {
			echo "GDM does not start the Tuna login screen: $override" >&2
			return 1
		}
	fi
	if [[ ! -e "$unit" ]]; then
		if [[ -e "$root/usr/bin/tuna-greeter" || -L "$root/usr/bin/tuna-greeter" ]]; then
			echo "/usr/bin/tuna-greeter is still installed" >&2
			return 1
		fi
		return 0
	fi
	grep -qx 'ExecStart=/usr/bin/tuna-compositor --greeter' "$unit" || {
		echo "tuna-greeter.service does not start the GDM login screen of tuna-compositor" >&2
		return 1
	}
	for binary in tuna-greeter tuna-x11-frames; do
		"$root/usr/bin/$binary" --version || {
			echo "/usr/bin/$binary is missing or does not run" >&2
			return 1
		}
		[[ "$(tuna_installed_file_owner "$backend" "/usr/bin/$binary")" == tuna-desktop ]] || {
			echo "/usr/bin/$binary is not owned by the installed tuna-desktop package" >&2
			return 1
		}
	done
	# Any other unit or drop-in that names it, and any enablement link.
	active="$(find "$root/etc/systemd/user" "$root/usr/lib/systemd/user" "$root/usr/local/lib/systemd/user" \
		! -path "$unit" ! -path "$override" \( -name tuna-greeter.service -o ! -type d -exec grep -q '^[^#;]*tuna-greeter\.service' {} \; \) \
		-print 2>/dev/null || true)"
	if [[ -n "$active" ]]; then
		echo "the tuna-greeter login screen is active, but GDM must use its own: ${active//$'\n'/ }" >&2
		return 1
	fi
}

# tuna_session_programs [ROOT]: the programs the installed release must have.
#
# v1.0.0-beta.5 dropped tuna-shell-host and made Runa the shell
# (packaging/arch/PKGBUILD at that tag). Its first tunaOS package has the GTK
# shell alone, which the compositor then starts (tuna-os/tunaos-packages#1703);
# Runa follows (#1699). One Runa program is enough to ask for both, so that a
# package which lost the other is an error.
tuna_session_programs() {
	local root="${1:-}" version
	echo tuna-compositor tuna-session tuna-shell-gtk tuna-ibus-bridge tuna-wallpaper-svg
	version="$("$root/usr/bin/tuna-compositor" --version)" || return 1
	if [[ -e "$root/usr/bin/runa-tuna" || -e "$root/usr/bin/tuna-settings" ]]; then
		echo runa-tuna tuna-settings
	elif [[ "$version" =~ 1\.0\.0-beta\.[1-4]$ ]]; then
		echo tuna-shell-host
	fi
}

tuna_installed_file_owner() {
	case "$1" in
	pacman) pacman -Qqo "$2" ;;
	rpm) rpm -qf --qf '%{NAME}\n' "$2" ;;
	# `dpkg -S` prints "<package>[:<arch>]: <path>".
	dpkg) dpkg -S "$2" | sed -n '1s/[:,].*//p' ;;
	# `apk info -q --who-owns` prints the bare package name.
	apk) apk info -q --who-owns "$2" ;;
	# Prefer Portage's indexed owner query. Minimal recovery/test environments
	# may lack portageq, so retain an exact VDB fallback there.
	portage)
		local owner contents package_dir pf _kind installed_path _rest
		if command -v portageq >/dev/null 2>&1; then
			while IFS= read -r owner; do
				owner="${owner##*/}"
				if [[ "$owner" =~ ^(.+)-[0-9][0-9A-Za-z._-]*$ ]]; then
					printf '%s\n' "${BASH_REMATCH[1]}"
					return 0
				fi
			done < <(portageq owners / "$2" 2>/dev/null || true)
			return 1
		fi
		for contents in "${TUNAOS_PORTAGE_DB:-/var/db/pkg}"/*/*/CONTENTS; do
			[[ -f "$contents" ]] || continue
			while read -r _kind installed_path _rest; do
				[[ "$installed_path" == "$2" ]] || continue
				package_dir="${contents%/CONTENTS}"
				if [[ -r "$package_dir/PF" ]]; then
					IFS= read -r pf <"$package_dir/PF"
				else
					pf="${package_dir##*/}"
				fi
				if [[ "$pf" =~ ^(.+)-[0-9][0-9A-Za-z._-]*$ ]]; then
					printf '%s\n' "${BASH_REMATCH[1]}"
					return 0
				fi
			done <"$contents"
		done
		return 1
		;;
	*) return 1 ;;
	esac
}

# How many requirements the hummingbird exemption let through.
#
# Every require_* below returns 0 instead of exiting when IS_HUMMINGBIRD is
# set, so hummingbird can bootstrap against incomplete repos. COSMIC is the
# exception: its boot Gate cannot currently prove that the session starts, so
# waiving this contract too would let an image with no session or greeter reach
# the published tag (tunaOS#2513). Other hummingbird desktops retain the
# bootstrap waiver and are stopped by their boot Gate when unusable.
#
# The waiver counter also prevents an exempt image from being reported as
# passed. The script once printed "desktop experience contract passed" after
# listing ten unmet requirements, which is how hummingbird:gnome shipped with
# no GNOME in it for weeks and no one noticed.
#
# Measured on tunaOS run 32813037866 (2026-08-25): the image carried 410
# packages -- gnome-backgrounds and gnome-user-docs, no gnome-shell, no gdm,
# no mutter, no gtk4 -- and this check called it passed. The boot gate then
# failed 15 minutes later on a marker that could never be emitted, because
# the packages were dropped upstream (tunaos-packages#519).
#
# Exit status is deliberately unchanged: turning the waiver into a hard
# failure would red-line every hummingbird build, which is a policy call for
# a human, not a side effect of a logging fix.
# contract-helpers: begin
# Everything between this marker and "contract-helpers: end" is function
# definitions plus the waiver counter, and nothing else. The regression test
# sources exactly that region, so keep it free of top-level commands. The
# script is installed into the image as a single file, which is why the
# helpers are delimited here rather than split into a sourced library.
TUNAOS_CONTRACT_WAIVED=0
waive() { TUNAOS_CONTRACT_WAIVED=$((TUNAOS_CONTRACT_WAIVED + 1)); }

# Non-FHS bases (NixOS, tunaOS#5242). A NixOS composefs image's /usr holds only
# what bootc needs; everything else is reached through the system profile
# (/run/current-system/sw), PATH and XDG_DATA_DIRS. Every FHS path the checks
# name is therefore also tried through those runtime roots, so a per-distro
# path table is not needed. The fallback is inert unless the profile exists, so
# FHS images are checked exactly as before. TUNAOS_NONFHS_SW overrides the
# profile root for the regression test.
tunaos_nonfhs_sw() {
	local sw="${TUNAOS_NONFHS_SW:-/run/current-system/sw}"
	[[ -d "$sw" ]] && printf '%s\n' "$sw"
}
# Print the non-FHS spellings of one FHS glob, one per line.
tunaos_alt_globs() {
	local g="$1" sw dir rest
	local -a dirs
	sw="$(tunaos_nonfhs_sw)" || return 0
	case "$g" in
	/usr/share/*)
		rest="${g#/usr/share/}"
		IFS=: read -r -a dirs <<<"${XDG_DATA_DIRS:-}"
		for dir in "${dirs[@]}" "$sw/share"; do
			[[ -n "$dir" ]] && printf '%s/%s\n' "${dir%/}" "$rest"
		done
		;;
	/usr/bin/* | /usr/sbin/*)
		rest="${g#/usr/*bin/}"
		IFS=: read -r -a dirs <<<"${PATH:-}"
		for dir in "${dirs[@]}" "$sw/bin" "$sw/sbin"; do
			[[ -n "$dir" ]] && printf '%s/%s\n' "${dir%/}" "$rest"
		done
		;;
	/usr/libexec/* | /usr/lib/* | /usr/lib\*/*)
		rest="${g#/usr/}"
		printf '%s/%s\n' "$sw" "$rest"
		;;
	esac
}
# compgen -G that also accepts the non-FHS spellings of the glob.
tunaos_glob_exists() {
	local g="$1" alt
	compgen -G "$g" >/dev/null && return 0
	while IFS= read -r alt; do
		compgen -G "$alt" >/dev/null && return 0
	done < <(tunaos_alt_globs "$g")
	return 1
}
# Expand a glob and its non-FHS spellings.
tunaos_glob_matches() {
	local g="$1" alt
	compgen -G "$g" || true
	while IFS= read -r alt; do
		compgen -G "$alt" || true
	done < <(tunaos_alt_globs "$g")
}

require_command() { command -v "$1" >/dev/null || {
	echo "missing required command: $1" >&2
	if [[ "${IS_HUMMINGBIRD:-false}" == "true" && "${desktop:-}" != cosmic ]]; then
		waive
		return 0
	fi
	exit 1
}; }
require_glob() { tunaos_glob_exists "$1" || {
	echo "missing required path: $1" >&2
	if [[ "${IS_HUMMINGBIRD:-false}" == "true" && "${desktop:-}" != cosmic ]]; then
		waive
		return 0
	fi
	exit 1
}; }
# The shell snippets are owed only by an image that carries rpak (tunaOS#4115).
# desktop-contract-sweep.yml, bootc-lifecycle.yml and `just` mount this script
# into images published before rpak, which have neither. Gentoo installs rpak
# after its in-build pass; the run on the finished image covers it.
# TUNAOS_RPAK_ROOT points the regression test at a fake image root.
require_rpak_integration() {
	local root="${TUNAOS_RPAK_ROOT:-}"
	[[ -e "$root/usr/bin/rpak" || -e "$root/usr/share/tunaos/experience-contracts/rpak" ]] || return 0
	require_glob "$root/etc/profile.d/tunaos-rpak.sh"
	require_glob "$root/usr/share/fish/vendor_conf.d/tunaos-rpak.fish"
}
# The --runtime half. Icefish (NixOS) runs this script too and does not
# package rpak, so it is reported as unsupported there instead of failed.
check_rpak_runtime() {
	local root="${TUNAOS_RPAK_ROOT:-}"
	if grep -qE '^ID="?nixos"?$' "$root/etc/os-release" 2>/dev/null; then
		echo "rpak unsupported on this base (NixOS): not checked"
		return 0
	fi
	if ! command -v rpak >/dev/null 2>&1; then
		report_fail rpak_not_found
	fi
	if ! compgen -G "$root/usr/share/tunaos/experience-contracts/rpak" >/dev/null 2>&1; then
		report_fail rpak_contract_missing
	fi
}
# Every desktop image ships a screen reader (tunaOS#5015). The desktop's own
# shortcut and the installer's first page turn on the at-spi status, and the
# session starts orca; with no orca that switch starts nothing. Gentoo's lists
# do not name orca (it needs brltty[python]); Hummingbird's repositories may
# not carry it (the dnf lists take it as optional): both are waived. Gentoo is
# found by its Portage database, as tuna_package_backend does: the contract
# step passes no Gentoo flag.
require_screen_reader() {
	command -v orca >/dev/null && return 0
	echo "missing required command: orca (the screen reader)" >&2
	if [[ -d "${TUNAOS_PORTAGE_DB:-/var/db/pkg}" || "${IS_HUMMINGBIRD:-false}" == "true" ]]; then
		waive
		return 0
	fi
	exit 1
}
# Tuna Desktop (formerly Roost) Screenshot consent in GNOME 51 needs GTK
# Access routing (Roost portal job 111453682195). Check the installed
# configuration, not only whether a configuration file was copied into the
# image.
require_portal_preference() {
	local config="$1" interface="$2" backend="$3"
	awk -v interface="$interface" -v backend="$backend" '
		/^[[:space:]]*\[/ { preferred = ($0 ~ /^[[:space:]]*\[preferred\][[:space:]]*$/); next }
		preferred {
			line = $0
			sub(/[[:space:]]*#.*$/, "", line)
			split(line, pair, "=")
			gsub(/^[[:space:]]+|[[:space:]]+$/, "", pair[1])
			gsub(/^[[:space:]]+|[[:space:]]+$/, "", pair[2])
			sub(/;$/, "", pair[2])
			if (pair[1] == interface) { found++; valid = (pair[2] == backend) }
		}
		END { exit !(found == 1 && valid) }
	' "$config" || {
		echo "missing or ambiguous portal preference: $interface=$backend in $config" >&2
		return 1
	}
}
require_unit() { systemctl list-unit-files "$1.service" --no-legend 2>/dev/null | grep -q "^$1.service" || {
	echo "missing unit: $1.service" >&2
	if [[ "${IS_HUMMINGBIRD:-false}" == "true" && "${desktop:-}" != cosmic ]]; then
		waive
		return 0
	fi
	exit 1
}; }
# Distro drift: the same DE ships different DM units per variant (gdm vs
# Debian's gdm3; xfce is lightdm on Fedora, greetd on EL10, lightdm/greetd on Ubuntu).
# Build-time: require at least one candidate unit to exist.
require_any_unit() {
	local u
	for u in "$@"; do
		if systemctl list-unit-files "$u.service" --no-legend 2>/dev/null | grep -q "^$u.service"; then
			return 0
		fi
	done
	echo "missing unit: none of [$*] exist" >&2
	if [[ "${IS_HUMMINGBIRD:-false}" == "true" && "${desktop:-}" != cosmic ]]; then
		waive
		return 0
	fi
	exit 1
}
# require_any_glob, require_any_file and require_any_executable differ only in
# what counts as a match; the expansion loop, the message shape, the
# hummingbird bootstrap waiver and the exit are identical. One copy of that
# shape is why require_any_executable regained the waiver it was first written
# without (tunaOS#3810) -- three copies drift.
# $1 names the failure, $2 completes the sentence, $3 is the predicate run
# against each expanded path, the rest are the globs to try.
require_any_matching() {
	local label="$1" sentence="$2" accepts="$3" g path
	local -a matches
	shift 3
	for g in "$@"; do
		mapfile -t matches < <(tunaos_glob_matches "$g")
		for path in "${matches[@]}"; do
			"$accepts" "$path" && return 0
		done
	done
	echo "$label: none of [$*] $sentence" >&2
	if [[ "${IS_HUMMINGBIRD:-false}" == "true" && "${desktop:-}" != cosmic ]]; then
		waive
		return 0
	fi
	exit 1
}
# Any filesystem entry the glob produced: a session .desktop file, a portal
# binary, a directory.
accepts_any_path() { :; }
# Shared libraries and PAM modules must be regular files, not merely matching
# directory entries.
accepts_regular_file() { [[ -f "$1" ]]; }
# A command named by a fixed filesystem location must be runnable; -x alone is
# also true of searchable directories.
accepts_executable_file() { [[ -f "$1" && -x "$1" ]]; }

# Session availability may be wayland or x11 depending on DE/distro.
require_any_glob() { require_any_matching 'missing required path' exist accepts_any_path "$@"; }
require_any_file() { require_any_matching 'missing required file' exist accepts_regular_file "$@"; }
# require_any_executable is separate from require_command so regression tests
# can inspect an alternate image root without changing the test process's PATH.
require_any_executable() { require_any_matching 'missing executable' 'exist and are executable' accepts_executable_file "$@"; }

# User systemd units (session services like pipewire, wireplumber, portals).
# Checked via systemctl --user list-unit-files or filesystem unit file globs.
require_user_unit() {
	local u="$1"
	if systemctl --user list-unit-files "$u.service" --no-legend 2>/dev/null | grep -q "^$u.service" ||
		tunaos_glob_exists "/usr/lib/systemd/user/${u}.service" ||
		compgen -G "/etc/systemd/user/${u}.service" >/dev/null ||
		compgen -G "/usr/lib/*/systemd/user/${u}.service" >/dev/null; then
		return 0
	fi
	echo "missing user unit: ${u}.service" >&2
	if [[ "${IS_HUMMINGBIRD:-false}" == "true" && "${desktop:-}" != cosmic ]]; then
		waive
		return 0
	fi
	exit 1
}

require_any_user_unit() {
	local u
	for u in "$@"; do
		if systemctl --user list-unit-files "$u.service" --no-legend 2>/dev/null | grep -q "^$u.service" ||
			tunaos_glob_exists "/usr/lib/systemd/user/${u}.service" ||
			compgen -G "/etc/systemd/user/${u}.service" >/dev/null ||
			compgen -G "/usr/lib/*/systemd/user/${u}.service" >/dev/null; then
			return 0
		fi
	done
	echo "missing user unit: none of [$*] exist" >&2
	if [[ "${IS_HUMMINGBIRD:-false}" == "true" && "${desktop:-}" != cosmic ]]; then
		waive
		return 0
	fi
	exit 1
}

# The Pantheon session user units Arch's packages install but do not enable
# (tunaOS#5650). Both are WantedBy=gnome-session-initialized.target; Arch's
# PKGBUILDs only run the upstream meson install, so on marlin:pantheon the published
# image reported `systemctl --global is-enabled` = disabled for
# io.elementary.desktop.agent-polkit.service and io.elementary.bluetooth.service
# (sha256:5f45098a3b8d6d2e455bd2d146ae77c5e76ed06c0c273410bac6eba55b5ecfa0).
# No polkit agent raises the authentication dialogs, and no bluetooth daemon
# serves the wingpanel indicator and Settings.
#
# elementary OS enables them (the polkit agent's deb postinst runs
# `deb-systemd-helper --user enable`; Ubuntu's bluetooth daemon starts from
# /etc/xdg/autostart). So a unit that is not installed here is not judged:
# gurnard has no io.elementary.bluetooth.service at all and starts the daemon
# through autostart. Only a shipped unit must be enabled for every user.
#
# $1 is a filesystem root for the regression test; empty in the image.
# PATH may point at a stub systemctl first (tests); systemd is not running
# in a build container, and `is-enabled` only reads the unit files.
require_pantheon_session_user_units() {
	local root="${1:-}" unit link missing=0
	for unit in io.elementary.desktop.agent-polkit.service io.elementary.bluetooth.service; do
		[[ -f "${root}/usr/lib/systemd/user/${unit}" ]] || continue
		if command -v systemctl >/dev/null 2>&1; then
			# `is-enabled` also reports a masked unit, whose .wants link stays.
			if [[ "$(systemctl ${root:+--root="$root"} --global is-enabled "$unit" 2>/dev/null)" == enabled ]]; then
				continue
			fi
		else
			# No systemctl on PATH: read the link `systemctl --global enable`
			# writes. It must name the unit, not /dev/null.
			for link in "${root}"/{etc,usr/lib}/systemd/user/gnome-session-initialized.target.wants/"${unit}"; do
				[[ -L "$link" && "$(readlink "$link")" == */"${unit}" ]] && continue 2
			done
		fi
		# Keep the failure legible for a base where the preset is the
		# mechanism: say which unit and how it is enabled.
		echo "missing enabled Pantheon session user unit: ${unit}" >&2
		echo "   (systemctl --global enable ${unit}, WantedBy=gnome-session-initialized.target)" >&2
		missing=1
	done
	if ((missing)); then
		exit 1
	fi
	return 0
}

# The Secret Service (org.freedesktop.secrets) provider the GNOME-family
# sessions keep credentials in. It is /usr/bin/gnome-keyring-daemon on every
# base except Fedora ELN, which dropped gnome-keyring for oo7 (tunaOS#3810;
# measured against dl.fedoraproject.org/pub/eln/1 on 2026-10-24): no ELN repo
# publishes gnome-keyring, oo7-daemon obsoletes gnome-keyring < 51 and pam_oo7
# obsoletes gnome-keyring-pam < 51. On ELN the PAM module is required with the
# daemon: ELN's gdm wires pam_oo7 into its stacks to unlock the store with the
# login password, which is what gnome-keyring-pam did. Read ID or VARIANT_ID
# from os-release here; IS_ELN comes from the build-time lib.sh, which a booted
# image does not have.
#
# Fedora Rawhide (GNOME 51) is the same case without being ELN: its gdm
# requires pam_oo7 (measured with mdapi.fedoraproject.org/rawhide/pkg/gdm,
# 2026-11-13), pam_oo7 requires oo7-daemon, and the bonito-rawhide gnome build
# stopped at "missing executable /usr/bin/gnome-keyring-daemon" (run
# 43281761441). os-release names no Rawhide once 90-image-info.sh rebrands it,
# so the PAM module decides: pam_oo7 shipped means oo7 is the provider and the
# daemon must come with it; otherwise gnome-keyring-daemon is required.
# $1 is a filesystem root for the regression test; empty in the image.
require_secret_service() {
	local root="${1:-}" os_release
	local oo7=false
	for os_release in "$root/etc/os-release" "$root/usr/lib/os-release"; do
		if [[ -r "$os_release" ]] &&
			grep -qE '^(ID|VARIANT_ID)="?eln"?$' "$os_release"; then
			oo7=true
			break
		fi
	done
	if ! "$oo7" && compgen -G "$root/usr/lib*/security/pam_oo7.so" >/dev/null; then
		oo7=true
	fi
	if "$oo7"; then
		require_any_executable "$root/usr/libexec/oo7-daemon"
		require_any_file "$root/usr/lib*/security/pam_oo7.so"
	else
		require_any_executable "$root/usr/bin/gnome-keyring-daemon"
	fi
}

# Super+T opens the terminal in the Pantheon session (elementary OS does).
# marlin:pantheon shipped without it: Arch's gnome-settings-daemon 51.1 has no
# media-keys `terminal` key, so elementary's terminal=['<Super>t'] override
# had nothing to set, and Super+T opened nothing (iso-builder run 48433823821).
# Accept either binding, read from the compiled schemas as the session reads
# them: Ubuntu's media-keys `terminal` key (gurnard), or io.elementary.
# settings-daemon's application-shortcuts (pantheon-terminal-shortcut.sh).
# The memory backend reads schema defaults and overrides only, not a user's
# dconf. The regression test points GSETTINGS_SCHEMA_DIR and
# TUNAOS_CONTRACT_ROOT at a tree; both are unset in the image.
pantheon_terminal_shortcut_contract() {
	local value
	if ! command -v gsettings >/dev/null 2>&1; then
		echo "missing required command: gsettings (to read the Pantheon Super+T binding)" >&2
		exit 1
	fi
	value="$(XDG_CURRENT_DESKTOP=Pantheon GSETTINGS_BACKEND=memory \
		gsettings get org.gnome.settings-daemon.plugins.media-keys terminal 2>/dev/null || true)"
	if [[ "$value" == *"'<Super>t'"* ]]; then
		return 0
	fi
	value="$(XDG_CURRENT_DESKTOP=Pantheon GSETTINGS_BACKEND=memory \
		gsettings get io.elementary.settings-daemon.applications application-shortcuts 2>/dev/null || true)"
	if [[ "$value" == *"io.elementary.terminal"*"'<Super>t'"* ]]; then
		# The key does nothing unless the daemon runs. Arch ships its unit
		# disabled; the binding is dead without the .wants link.
		if compgen -G "${TUNAOS_CONTRACT_ROOT:-}/etc/systemd/user/gnome-session-initialized.target.wants/io.elementary.settings-daemon.service" >/dev/null ||
			compgen -G "${TUNAOS_CONTRACT_ROOT:-}/usr/lib/systemd/user/gnome-session-initialized.target.wants/io.elementary.settings-daemon.service" >/dev/null; then
			return 0
		fi
		echo "Super+T is bound in io.elementary.settings-daemon.applications, but" >&2
		echo "io.elementary.settings-daemon.service is not enabled for gnome-session-initialized.target" >&2
		exit 1
	fi
	echo "Super+T does not open the terminal in the Pantheon session: neither" >&2
	echo "org.gnome.settings-daemon.plugins.media-keys terminal nor" >&2
	echo "io.elementary.settings-daemon.applications application-shortcuts binds <Super>t" >&2
	echo "(run build_scripts/desktop/pantheon-terminal-shortcut.sh)" >&2
	exit 1
}
# The configured terminal font must resolve to a monospaced font. yellowfin:gnome
# and albacore:gnome set "Adwaita Mono 11" and did not ship it: fontconfig
# answered with Noto Sans and the terminal had wide gaps between the letters
# (tunaOS#5970). A missing font is not an error to fontconfig, so ask what the
# name resolves to: spacing 100 is FC_MONO, and a proportional font has none.
#
# A schema override can hold one value per session ([...interface:ubuntu]), so
# read the key once for each XDG_CURRENT_DESKTOP the image's sessions set. The
# memory backend reads the compiled schema default, not a user's dconf.
# A non-FHS base reports and does not fail: no such image was measured.
# $1 is a filesystem root for the regression test; empty in the image.
require_monospace_terminal_font() {
	local root="${1:-}" session names value family match failed=0
	local -A seen=()
	require_command gsettings
	require_command fc-match
	while IFS= read -r session; do
		names="$(sed -n 's/^DesktopNames=//p' "$session" | head -n 1)"
		names="${names%;}"
		names="${names//;/:}"
		[[ -n "$names" ]] && seen["$names"]=1
	done < <(tunaos_glob_matches "${root}/usr/share/wayland-sessions/*.desktop")
	((${#seen[@]} > 0)) || seen[GNOME]=1
	for names in "${!seen[@]}"; do
		value="$(XDG_CURRENT_DESKTOP="$names" GSETTINGS_BACKEND=memory \
			gsettings get org.gnome.desktop.interface monospace-font-name 2>/dev/null || true)"
		# 'Adwaita Mono 11' -> Adwaita Mono
		family="$(sed -E "s/^'(.*)'\$/\1/; s/ [0-9.]+\$//" <<<"$value")"
		# Pango reads style words at the end as a style: on EL10, 'Red Hat Mono
		# Regular 10' is the family Red Hat Mono. fc-match takes them as a part
		# of the family name and answers with another font.
		while [[ "$family" =~ ^(.+)\ (Regular|Normal|Roman|Book|Thin|Light|Medium|Bold|Heavy|Black|Italic|Oblique|(Extra|Ultra|Semi|Demi)-?(Light|Bold))$ ]]; do
			family="${BASH_REMATCH[1]}"
		done
		match=""
		[[ -z "$family" ]] || match="$(fc-match -f '%{family}|%{spacing}' "$family" 2>/dev/null || true)"
		if [[ "${match##*|}" == 100 ]]; then
			echo "terminal font (${names}): ${family} -> ${match%|*}"
			continue
		fi
		echo "terminal font is not monospaced: session ${names} sets monospace-font-name=${value:-<unreadable>}, which resolves to '${match%|*}' (spacing '${match##*|}', want 100)" >&2
		failed=1
	done
	((failed)) || return 0
	if [[ "${IS_HUMMINGBIRD:-false}" == "true" ]]; then
		waive
		return 0
	fi
	[[ -z "$(tunaos_nonfhs_sw)" ]] || return 0
	exit 1
}
# contract-helpers: end

# xfce's greeter is the one desktop piece NO other gate can see missing.
# xfce.sh installs its DM stack via install_available: lightdm first, greetd
# as the fallback — and greetd's stock config runs `agreety --cmd /bin/sh`,
# a text prompt into a bare shell. If gtkgreet (or cage, its kiosk host)
# fails to land, xfce.sh deliberately leaves that stock config in place, the
# installed system still reaches graphical.target with an ACTIVE
# display-manager.service, and both the runtime contract's dm check and the
# LUKS gate read green — xfce.sh's own comment documents the blindness.
# So assert the greeter statically, on exactly the branch xfce.sh's enable
# logic takes: greetd is this image's DM if and only if lightdm did not land.
# An X11 display manager with no X server is a crash loop, not a login screen.
#
# lightdm spawns an X server for its greeter. It only RECOMMENDS one, and
# every apt install here runs --no-install-recommends, so on Debian/Ubuntu the
# server arrives only if a manifest names it. When it does not, lightdm exits
# 1 and display-manager.service restarts it until systemd gives up:
#
#   × lightdm.service - Light Display Manager
#       Process: ExecStart=/usr/sbin/lightdm (code=exited, status=1/FAILURE)
#      lightdm.service: Start request repeated too quickly.
#
# Nothing else in this file sees that. require_any_unit asks whether the DM
# unit EXISTS, which it does; the boot gate reports a desktop contract
# timeout; and lightdm writes the actual reason -- "Seat seat0: Can't create
# display server for greeter" -- to /var/log/lightdm/lightdm.log and nowhere
# a CI artifact looks. So the image publishes, the gate fails opaquely, and
# the cause is one absent package.
#
# Paid for twice before this check existed: gurnard:pantheon (LUKS run
# 31215923156, bisected) and then flounder:xfce + flounder-sid:xfce (run
# 34541165610), because the fix for the first was a comment in one manifest
# and the second manifest never read it.
#
# Asserted here rather than only over the manifests because this runs INSIDE
# the image, so it holds however the packages got there -- apt, a base image
# that already carried lightdm, or a distro whose packaging differs.
# Deliberately silent when lightdm is absent: greetd/gtkgreet and
# cosmic-greeter are Wayland and need no X server.
x11_display_manager_has_a_server() {
	command -v lightdm >/dev/null 2>&1 || return 0
	# Xorg is /usr/bin/Xorg on some families and /usr/lib/xorg/Xorg on
	# Debian/Ubuntu, where it is not always on PATH.
	command -v Xorg >/dev/null 2>&1 && return 0
	local root="${TUNAOS_VERIFY_ROOT:-}"
	compgen -G "${root}/usr/lib/xorg/Xorg" >/dev/null && return 0
	compgen -G "${root}/usr/libexec/Xorg" >/dev/null && return 0
	echo "lightdm is installed but no X server is (Xorg, /usr/lib/xorg/Xorg, /usr/libexec/Xorg) — lightdm cannot create a display server for its greeter, exits 1, and display-manager.service crash-loops; the reason is logged only to /var/log/lightdm/lightdm.log" >&2
	if [[ "${IS_HUMMINGBIRD:-false}" == "true" ]]; then
		waive
		return 0
	fi
	exit 1
}

xfce_greetd_greeter_contract() {
	command -v lightdm >/dev/null 2>&1 && return 0
	command -v greetd >/dev/null 2>&1 || return 0
	require_command gtkgreet
	require_command cage
	local root="${TUNAOS_VERIFY_ROOT:-}"
	local greetd_conf="${root}/etc/greetd/config.toml"
	# The live ISO has no greeter: desktop-xfce.sh replaces greetd's config with
	# an [initial_session] that autologins liveuser into startxfce4, so the
	# installer opens without a login. That config is correct for live media and
	# must not read as "stock agreety"; the installed system's greeter is the one
	# this contract guards (yellowfin-xfce iso-builder run 43429679278).
	if grep -qs '^\[initial_session\]' "$greetd_conf" &&
		grep -qs '^[[:space:]]*command[[:space:]]*=.*startxfce4' "$greetd_conf"; then
		return 0
	fi
	# greetd-gtkgreet.sh points greetd at a wrapper
	# (/usr/libexec/tunaos/greetd-session) that picks cage's renderer and
	# then execs gtkgreet, so follow an absolute launcher to its contents.
	local launcher reason=""
	launcher=$(sed -n 's/^[[:space:]]*command[[:space:]]*=[[:space:]]*"\([^" ]*\).*/\1/p' "$greetd_conf" 2>/dev/null | head -n 1)
	if ! grep -qs 'gtkgreet' "$greetd_conf" &&
		! { [[ "$launcher" == /* ]] && grep -qs 'gtkgreet' "${root}${launcher}"; }; then
		reason="greetd is the display manager but ${greetd_conf} does not launch gtkgreet — stock agreety boots users to a text prompt, not a login screen"
	elif ! grep -qs '[^[:space:]]' "${root}/etc/greetd/environments"; then
		# gtkgreet offers `-c` plus the lines of this file and starts the
		# selected one; with neither, a login PAM accepts starts nothing and
		# drops back to the greeter (tunaOS#4491).
		reason="gtkgreet's session list ${root}/etc/greetd/environments is missing or empty — its \"Command to run on login\" box is empty, so an accepted login starts no session"
	elif command -v xfwl4 >/dev/null 2>&1 &&
		grep -qsE '^startxfce4 --wayland[[:space:]]*$' "${root}/etc/greetd/environments"; then
		# `startxfce4 --wayland` with no compositor looks for labwc, which EL10 does
		# not install, and exits at once: the login is accepted and the greeter
		# returns (yellowfin-xfce, GPU probe run 43783037763).
		reason="gtkgreet's session list ${root}/etc/greetd/environments offers bare 'startxfce4 --wayland' but xfwl4 is the installed compositor; the session exits at once because startxfce4 looks for labwc"
	elif command -v xfwl4 >/dev/null 2>&1 &&
		grep -qsE '^[[:space:]]*(dbus-run-session[[:space:]]+)?startxfce4[[:space:]]+--wayland' "${root}/etc/greetd/environments"; then
		# startxfce4 --wayland wraps the compositor in dbus-run-session, so the
		# desktop runs on a private bus, and on EL10 that bus cannot exec the
		# AT-SPI bus launcher (tunaOS#5281, image-installer run 46795115142).
		reason="gtkgreet's session list ${root}/etc/greetd/environments starts XFCE with startxfce4 --wayland, which runs the desktop on a private D-Bus; use /usr/libexec/tunaos/xfce-wayland-session xfwl4 (the user bus)"
	elif grep -qs '^/usr/libexec/tunaos/xfce-wayland-session' "${root}/etc/greetd/environments" &&
		[[ ! -x "${root}/usr/libexec/tunaos/xfce-wayland-session" ]]; then
		reason="gtkgreet's session list ${root}/etc/greetd/environments names /usr/libexec/tunaos/xfce-wayland-session, but the image has no executable launcher there"
	fi
	[[ -z "$reason" ]] && return 0
	echo "$reason" >&2
	if [[ "${IS_HUMMINGBIRD:-false}" == "true" && "${desktop:-}" != cosmic ]]; then
		waive
		return 0
	fi
	exit 1
}

# PORTAL/KEYRING/GVFS PATHS — measured, one container per packaging family.
# Never add a glob you have not seen resolve on a real distro: an invented
# pattern that matches nothing turns a working desktop red, which is exactly
# what '/usr/lib/*/gvfs/gvfsd' did to sailfin and marlin.
#
#   family          gvfsd                          portal-gnome / portal-gtk
#   Fedora / EL     /usr/libexec/gvfsd             /usr/libexec/...
#   Debian/Ubuntu   /usr/libexec/gvfsd AND         /usr/libexec/...
#                   /usr/lib/gvfs/gvfsd
#                   (package is gvfs-daemons, NOT gvfs — plain gvfs ships
#                    only libgvfsdbus.so, so probing gvfs finds nothing)
#   openSUSE        /usr/libexec/gvfs/gvfsd        /usr/libexec/...
#   Arch            /usr/lib/gvfsd                 /usr/lib/...
#
# gnome-keyring-daemon is /usr/bin/gnome-keyring-daemon on all five; Fedora
# ELN ships oo7 instead (require_secret_service).
#
# GNOME version floor. Maintainer directive 2026-09-03: nothing below GNOME 50
# ships as a tunaOS GNOME image, and 51 is the target as it releases. Measured
# the same day from the published .packages artifacts: yellowfin 49.5, albacore
# 49.4 and skipjack 49.5 (EL 10.2's own GNOME -- the GNOME 50 COPR in
# gnome.yaml was never taking effect), guppy 49.7 (Gentoo's tree tops out at
# 49.9), bonito/sailfin/marlin 50.4, wahoo 51~beta. A contract that let those
# promote was calling a 49 image green under a 50 policy; this is the check
# that stops that. The number is deliberately a constant here and NOT read
# from the manifest: this script runs inside the image with nothing but
# itself mounted, so the manifest's `minimum_version:` is the documented
# policy and tests/test_the_gnome_floor_is_enforced.py holds the two equal.
GNOME_MINIMUM_MAJOR=50

# The installed gnome-shell's major version, from the binary first (works on
# the bases with no package database -- flounder and guppy, tunaos-packages
# #135) and the package manager as a fallback. Empty when neither answers.
gnome_shell_major() {
	local v=""
	v="$(gnome-shell --version 2>/dev/null | grep -oE '[0-9]+' | head -1)" || true
	if [[ -z "$v" ]] && command -v rpm >/dev/null 2>&1; then
		v="$(rpm -q --qf '%{VERSION}\n' gnome-shell 2>/dev/null | grep -oE '^[0-9]+' | head -1)" || true
	fi
	if [[ -z "$v" ]] && command -v dpkg-query >/dev/null 2>&1; then
		v="$(dpkg-query -W -f '${Version}\n' gnome-shell 2>/dev/null | grep -oE '^[0-9]+' | head -1)" || true
	fi
	if [[ -z "$v" ]] && command -v pacman >/dev/null 2>&1; then
		v="$(pacman -Q gnome-shell 2>/dev/null | grep -oE '[0-9]+' | head -1)" || true
	fi
	if [[ -z "$v" ]] && command -v qlist >/dev/null 2>&1; then
		v="$(qlist -Iv gnome-base/gnome-shell 2>/dev/null | grep -oE '[0-9]+' | head -1)" || true
	fi
	printf '%s' "$v"
}

require_gnome_at_least() {
	local floor="$1" major
	major="$(gnome_shell_major)"
	if [[ -z "$major" ]]; then
		echo "cannot determine the installed GNOME version: gnome-shell --version failed and no package manager knows gnome-shell" >&2
		if [[ "${IS_HUMMINGBIRD:-false}" == "true" && "${desktop:-}" != cosmic ]]; then
			waive
			return 0
		fi
		exit 1
	fi
	if ((major < floor)); then
		echo "GNOME ${major} is below the floor: nothing below GNOME ${floor} ships (maintainer directive 2026-09-03; the target is 51). This image's gnome-shell reports major version ${major}." >&2
		if [[ "${IS_HUMMINGBIRD:-false}" == "true" && "${desktop:-}" != cosmic ]]; then
			waive
			return 0
		fi
		exit 1
	fi
	echo "GNOME ${major} meets the floor of ${floor}"
}

# Yellowfin ed95623a shipped gnome-shell 50.0-3 without its common RPM
# (tunaOS#2750). GDM crashed before login despite the binary/version checks.
# Ask GLib to load the compiled schema: an XML file alone is insufficient.
require_gnome_shell_schema() {
	if command -v gsettings >/dev/null 2>&1 &&
		gsettings list-keys org.gnome.shell >/dev/null; then
		return 0
	fi
	echo "missing or unreadable compiled GSettings schema: org.gnome.shell; GNOME cannot start its greeter or desktop" >&2
	if [[ "${IS_HUMMINGBIRD:-false}" == "true" && "${desktop:-}" != cosmic ]]; then
		waive
		return 0
	fi
	exit 1
}

# GDM's keyfile parser accepts surrounding whitespace and case-insensitive
# booleans; ignore comments so only an active setting can bypass the greeter.
gdm_autologin_enabled() {
	local config="${1:-/etc/gdm/custom.conf}"
	awk '
		/^[[:space:]]*#/ { next }
		{
			line = $0
			sub(/[[:space:]]*#.*/, "", line)
			if (tolower(line) ~ /^[[:space:]]*automaticloginenable[[:space:]]*=[[:space:]]*true[[:space:]]*$/) {
				found = 1
			}
		}
		END { exit !found }
	' "$config"
}

# Argument: GDM binary. Print the config path compiled into it, empty if none
# is recognised. Debian's gdm3 loads /etc/gdm3/daemon.conf, Ubuntu's gdm3
# /etc/gdm3/custom.conf, and Fedora/Arch's gdm /etc/gdm/custom.conf.
tuna_gdm_compiled_config() {
	local binary="${1:-}" candidate
	[[ -n "$binary" && -r "$binary" ]] || return 0
	for candidate in /etc/gdm3/daemon.conf /etc/gdm3/custom.conf /etc/gdm/custom.conf; do
		if grep -aFq -- "$candidate" "$binary"; then
			printf '%s\n' "$candidate"
			return 0
		fi
	done
}

# Arguments: GDM config, optional filesystem root. Probe the installed binary,
# never a caller-supplied version. Empty inherited Session is safe only with
# GDM 51's compiled fallback capability; older GDM must inherit Tuna directly.
tuna_fresh_account_session_contract() {
	local config="$1" root="${2:-}" template_type template_dir template
	local binary="" candidate version session=tuna compiled
	if [[ -n "$root" ]]; then
		for candidate in /usr/sbin/gdm /usr/bin/gdm /usr/sbin/gdm3 /usr/bin/gdm3; do
			if [[ -x "${root}${candidate}" ]]; then
				binary="${root}${candidate}"
				break
			fi
		done
	else
		binary="$(command -v gdm || command -v gdm3 || true)"
	fi
	version="$("$binary" --version 2>/dev/null)" || version=""
	if [[ ! "$version" =~ ^[Gg][Dd][Mm]3?[[:space:]]+([0-9]+)\.[0-9]+([.-][0-9A-Za-z.-]+)?[[:space:]]*$ ]]; then
		echo "cannot determine the installed GDM version: ${binary:-missing}" >&2
		return 1
	fi
	compiled="$(tuna_gdm_compiled_config "$binary")"
	if [[ -n "$compiled" && "${root}${compiled}" != "$config" ]]; then
		echo "GDM loads ${compiled}, not ${config}; settings there are ignored" >&2
		return 1
	fi
	if ((10#${BASH_REMATCH[1]} >= 51)) && grep -aFq 'daemon/FallbackSession' "$binary"; then
		session=""
	fi
	for template_type in standard administrator; do
		template=""
		for template_dir in /run /etc /usr/local/share /usr/share; do
			if [[ -f "${root}${template_dir}/accountsservice/user-templates/${template_type}" ]]; then
				template="${root}${template_dir}/accountsservice/user-templates/${template_type}"
				break
			fi
		done
		awk -v session="$session" '
			/^\[/ { in_user = ($0 == "[User]"); next }
			in_user && /^Session=/ { count++; if ($0 == "Session=" session) found = 1 }
			END { exit !(count == 1 && found) }
		' "${template:-/dev/null}" || {
			echo "AccountsService ${template_type} template must set [User] Session=${session}: ${template:-missing}" >&2
			return 1
		}
	done
	awk '
		/^\[/ { in_daemon = ($0 == "[daemon]"); next }
		in_daemon && /^FallbackSession=/ { count++; if ($0 == "FallbackSession=tuna") found = 1 }
		END { exit !(count == 1 && found) }
	' "$config" || {
		echo "GDM does not fall back to the Tuna session in $config" >&2
		return 1
	}
	if grep -q '^DefaultSession=' "$config"; then
		echo "GDM has no DefaultSession key; $config must use FallbackSession" >&2
		return 1
	fi
}
# The shell of a niri image is DMS. Debian trixie packages no DMS
# (tunaos-packages#1428), so there it is the waybar session of config.kdl.
# ID and VERSION_ID, because 90-image-info.sh replaces VERSION_CODENAME; sid has
# no VERSION_ID of its own.
require_niri_shell() {
	local os_release="${TUNAOS_OS_RELEASE:-/etc/os-release}" program
	if ! command -v dms >/dev/null &&
		grep -qE '^ID="?debian"?$' "$os_release" &&
		grep -qE '^VERSION_ID="?13"?$' "$os_release"; then
		for program in waybar swaync swaybg nm-applet; do
			require_command "$program"
		done
		return 0
	fi
	require_command dms
}

case "$desktop" in
gnome)
	experience="projectbluefin/bluefin-lts"
	require_command gnome-shell
	require_gnome_at_least "$GNOME_MINIMUM_MAJOR"
	require_gnome_shell_schema
	# Ubuntu names its GNOME session `ubuntu.desktop`, not `gnome*.desktop`.
	# Measured on the published grouper:gnome: /usr/share/wayland-sessions
	# contains exactly `ubuntu.desktop`, /usr/share/xsessions does not exist,
	# and gnome-shell IS installed — so the old glob reported a working GNOME
	# desktop as broken. A contract that fails a healthy image is worse than no
	# contract: it trains people to ignore it.
	require_any_glob \
		'/usr/share/wayland-sessions/*gnome*.desktop' \
		'/usr/share/wayland-sessions/ubuntu*.desktop'
	require_any_unit gdm gdm3
	dm_pattern='^(gdm|gdm3)\.service$'
	# Session-can-start is not the same as desktop-is-usable, and the gap
	# between them is exactly how sailfin:gnome shipped. openSUSE's
	# patterns-gnome-gnome provides gnome-shell, a wayland session and gdm
	# — every check above — while providing no file manager, no portal
	# backend, no keyring and no gvfs. It passed this gate with 192
	# packages against yellowfin:gnome's 576 (tunaos-packages#132).
	#
	# These four are required because without them the desktop is not
	# merely sparse, it is broken in ways a user hits immediately: no way
	# to browse files, Flatpak file dialogs and screenshots fail (portal),
	# saved credentials fail (keyring), removable media and network shares
	# do not mount (gvfs).
	#
	# Deliberately scoped to GNOME. Every one was verified present in
	# yellowfin:gnome and albacore:gnome before being made mandatory — a
	# requirement that has not been checked against a known-good image
	# turns working builds red instead of catching broken ones. Extend to
	# kde/xfce/niri/cosmic the same way: measure a healthy image first.
	require_command nautilus
	# One glob per packaging family — see the measured table above the case.
	# openSUSE (/usr/libexec/gvfs/gvfsd, owned by gvfs-1.60.1 on Tumbleweed)
	# and Arch (/usr/lib/gvfsd) were the two real paths missing: sailfin:gnome
	# installed gvfs, gvfs-backends and gvfs-fuse and still failed this gate.
	# NB Debian does NOT use a multiarch triplet here — measured, it is plain
	# /usr/lib/gvfs/gvfsd (plus /usr/libexec/gvfsd), so no /usr/lib/*/ arm is
	# needed and none is kept.
	require_any_glob \
		'/usr/libexec/gvfsd' \
		'/usr/libexec/gvfs/gvfsd' \
		'/usr/lib/gvfsd' \
		'/usr/lib/gvfs/gvfsd'
	# Portal backend and keyring, measured the same way (table above the case):
	# /usr/libexec on Fedora, EL, Debian, Ubuntu and openSUSE; /usr/lib on Arch.
	require_any_glob \
		'/usr/libexec/xdg-desktop-portal-gnome' \
		'/usr/lib/xdg-desktop-portal-gnome'
	require_secret_service
	# User systemd units: audio (pipewire/wireplumber) user unit definitions.
	require_any_user_unit pipewire wireplumber
	# Extensions are deliberately user-managed. Extension Manager is offered
	# below, but the image does not require or build a system extension.
	# dconf compiled database: every keyfile dir /etc/dconf/db/<name>.d/ must have
	# a compiled /etc/dconf/db/<name>. Iterate instead of hardcoding local/gdm —
	# distros ship their own keyfile dirs (ibus.d on Arch) already compiled by
	# package postinst; hardcoding local/gdm fails those falsely.
	for _dcf_dir in /etc/dconf/db/*.d; do
		[[ -d "$_dcf_dir" ]] || continue
		if compgen -G "$_dcf_dir/*" >/dev/null 2>&1; then
			_dcf_name="${_dcf_dir%.d}"
			_dcf_name="${_dcf_name##*/}"
			if [[ ! -s "/etc/dconf/db/${_dcf_name}" ]]; then
				echo "missing compiled dconf database: keyfiles in ${_dcf_dir} but /etc/dconf/db/${_dcf_name} is missing or empty (run dconf update)" >&2
				exit 1
			fi
		fi
	done
	;;
kde)
	experience="ublue-os/aurora"
	require_command plasmashell
	require_glob '/usr/share/wayland-sessions/*plasma*.desktop'
	# KDE 6.5+ renames SDDM to plasmalogin; both are in the wild.
	require_any_unit sddm plasmalogin
	# A Plasma session is not a usable desktop on its own. sailfin:kde
	# shipped plasmashell, kwin6 and systemsettings with NO file manager and
	# NO terminal, because patterns-kde-kde resolves to the shell only.
	# dolphin and konsole are the two the user cannot work without, and they
	# are the only KDE applications listed EXPLICITLY in every manifest
	# section that builds KDE — kde.yaml apt/fedora/el10/zypper/emerge plus
	# kde-arch.yaml and kde-debian.yaml — so requiring them cannot redden a
	# variant that is building correctly. Deliberately NOT asserted:
	# xdg-desktop-portal-kde (absent from the emerge list, and guppy builds
	# KDE) and plasma6-nm/kwallet (nowhere explicit; they arrive as
	# dependencies, which differ per distro).
	require_command dolphin
	require_command konsole
	dm_pattern='^(sddm|plasmalogin)\.service$'
	;;

tuna)
	experience="tunaos/tuna"
	# The package is tuna-desktop (formerly roost, tuna-desktop#536). It must
	# be what is installed, and nothing may still need the old package name.
	# Compare exact names from the native database: `pacman -Q`/`rpm -q` on
	# the old name would match tuna-desktop through its provides=roost and
	# pass for the wrong reason.
	tuna_backend="$(tuna_package_backend)"
	installed_packages="$(tuna_installed_package_names "$tuna_backend")"
	grep -qx 'tuna-desktop' <<<"$installed_packages" || {
		echo "the tuna-desktop package is not installed" >&2
		exit 1
	}
	if grep -qx 'roost' <<<"$installed_packages"; then
		echo "the old roost package is installed beside tuna-desktop" >&2
		exit 1
	fi
	tuna_greeter_contract "$tuna_backend" || exit 1
	tuna_programs="$(tuna_session_programs)" || {
		echo "tuna-compositor does not report its version" >&2
		exit 1
	}
	for binary in $tuna_programs; do
		require_command "$binary"
		"$binary" --version
		[[ "$(tuna_installed_file_owner "$tuna_backend" "/usr/bin/$binary")" == tuna-desktop ]] || {
			echo "/usr/bin/$binary is not owned by the installed tuna-desktop package" >&2
			exit 1
		}
	done
	# Settings hides Remote Desktop when the distribution service is absent.
	# Check the installed image, including adapters which override primary TOML.
	require_command grdctl
	tuna_grd_cli="$(readlink -f "$(command -v grdctl)")"
	[[ "$(tuna_installed_file_owner "$tuna_backend" "$tuna_grd_cli")" == gnome-remote-desktop ]] || {
		echo "grdctl is not owned by the installed gnome-remote-desktop package" >&2
		exit 1
	}
	# Execute the native CLI without a user bus, credential writes or a listener.
	"$tuna_grd_cli" --help >/dev/null
	require_any_executable '/usr/libexec/gnome-remote-desktop-daemon' \
		'/usr/lib/gnome-remote-desktop-daemon' '/usr/lib/*/gnome-remote-desktop-daemon'
	require_unit gnome-remote-desktop
	require_user_unit gnome-remote-desktop
	require_command gsettings
	[[ "$(GSETTINGS_BACKEND=memory gsettings get org.gnome.desktop.remote-desktop.rdp enable)" == false ]] || {
		echo "the installed RDP schema enables sharing by default" >&2
		exit 1
	}
	require_glob '/usr/share/wayland-sessions/tuna.desktop'
	grep -qx 'Exec=tuna-session' /usr/share/wayland-sessions/tuna.desktop
	grep -qx 'DesktopNames=Tuna;GNOME;' /usr/share/wayland-sessions/tuna.desktop
	require_glob '/etc/pam.d/tuna-lock'
	require_glob '/usr/lib/systemd/user/tuna-session.target'
	# Upgrades from the roost flavor: the hidden session entry display
	# managers remember and the PAM service a session started before the
	# upgrade still asks for. The roost-* binary links were dropped in
	# v1.0.0-beta.2 (tuna-os/tuna-desktop#775), so none may remain.
	for name in compositor session shell-host shell-gtk ibus-bridge greeter; do
		if [[ -e "/usr/bin/roost-$name" || -L "/usr/bin/roost-$name" ]]; then
			echo "/usr/bin/roost-$name is still installed" >&2
			exit 1
		fi
	done
	require_glob '/usr/share/wayland-sessions/roost.desktop'
	grep -qx 'Exec=tuna-session' /usr/share/wayland-sessions/roost.desktop
	grep -qx 'NoDisplay=true' /usr/share/wayland-sessions/roost.desktop
	require_glob '/etc/pam.d/roost-lock'
	# GDM enumerates Wayland sessions directly; Tuna needs its named session,
	# not a greetd environments list or a second launcher.
	require_glob '/usr/share/wayland-sessions/tuna.desktop'
	grep -qx 'Name=Tuna Desktop' /usr/share/wayland-sessions/tuna.desktop
	grep -qx 'Exec=tuna-session' /usr/share/wayland-sessions/tuna.desktop
	require_glob '/usr/share/xdg-desktop-portal/tuna-portals.conf'
	for portal in ScreenCast Screenshot; do
		require_portal_preference /usr/share/xdg-desktop-portal/tuna-portals.conf "org.freedesktop.impl.portal.$portal" gnome
	done
	require_portal_preference /usr/share/xdg-desktop-portal/tuna-portals.conf org.freedesktop.impl.portal.Access gtk
	# Arch ships it under /usr/lib, Fedora, EL and Debian under /usr/libexec,
	# openSUSE under /usr/libexec/gnome-shell (gnome-shell-calendar). The
	# shell reaches it by D-Bus activation, so the path is the package's.
	require_any_glob '/usr/lib/gnome-shell-calendar-server' '/usr/libexec/gnome-shell-calendar-server' '/usr/libexec/gnome-shell/gnome-shell-calendar-server'
	require_command ibus-daemon
	require_command orca
	require_secret_service
	# beta.1 starts graphical-session.target only after this import succeeds;
	# without it every portal fails (tuna-os/tuna-desktop#691).
	require_command dbus-update-activation-environment
	require_command wpctl
	# Every Tuna base uses the canonical gdm.service unit. Debian and Ubuntu
	# retain gdm3 as the package and executable name.
	tuna_gdm_unit=gdm
	if [[ "$tuna_backend" == dpkg ]]; then
		tuna_gdm_command=gdm3
		tuna_gdm_package=gdm3
		# Debian builds gdm3 with -Dcustom-conf=/etc/gdm3/daemon.conf and
		# never reads custom.conf; Ubuntu reads custom.conf. IS_UBUNTU is
		# only set at build time (detected_os has no /run/context in a booted
		# image), so the compiled path below decides and this only covers an
		# unreadable binary.
		tuna_gdm_config=/etc/gdm3/daemon.conf
		[[ -r "$tuna_gdm_config" ]] || tuna_gdm_config=/etc/gdm3/custom.conf
	else
		tuna_gdm_command=gdm
		tuna_gdm_package=gdm
		tuna_gdm_config=/etc/gdm/custom.conf
	fi
	require_command "$tuna_gdm_command"
	# GDM loads exactly one config file, compiled into its binary: a
	# FallbackSession written anywhere else is ignored and the greeter session
	# starts for a fresh account (flounder-sid:tuna, tuna-os/tuna-desktop#1050).
	tuna_gdm_compiled="$(tuna_gdm_compiled_config "$(command -v "$tuna_gdm_command" || true)")"
	[[ -z "$tuna_gdm_compiled" ]] || tuna_gdm_config="$tuna_gdm_compiled"
	grep -qx "$tuna_gdm_package" <<<"$installed_packages" || {
		echo "the ${tuna_gdm_package} package is not installed; Tuna has no login screen" >&2
		exit 1
	}
	for tuna_removed_package in greetd greetd-gtkgreet gtkgreet cage; do
		if grep -qx "$tuna_removed_package" <<<"$installed_packages"; then
			echo "the ${tuna_removed_package} package remains after Tuna migrated to GDM" >&2
			exit 1
		fi
	done
	require_any_glob '/usr/libexec/xdg-desktop-portal-gnome' '/usr/lib/xdg-desktop-portal-gnome'
	require_any_glob '/usr/libexec/xdg-desktop-portal-gtk' '/usr/lib/xdg-desktop-portal-gtk'
	# Power profiles on the Fedora and EL bases come from tuned-ppd, the
	# provider their GNOME flavors ship; Arch, openSUSE and the apt bases use
	# power-profiles-daemon, as their GNOME flavors do. Either one answers the
	# Quick Settings power-mode API.
	if [[ "$tuna_backend" == rpm ]] && ! command -v zypper >/dev/null 2>&1; then
		grep -qx 'tuned-ppd' <<<"$installed_packages" || {
			echo "tuned-ppd is not installed; the Tuna power-mode menu has no provider" >&2
			exit 1
		}
	else
		grep -qx 'power-profiles-daemon' <<<"$installed_packages" || {
			echo "power-profiles-daemon is not installed; the Tuna power-mode menu has no provider" >&2
			exit 1
		}
	fi
	# No SSH host keys baked into the image (tunaOS#3287): every install would
	# share them. 99-cleanup.sh drops them where the machine regenerates its
	# own. Build time only; a booted machine has its generated keys.
	if [[ "$mode" != --runtime ]] && compgen -G '/etc/ssh/ssh_host_*' >/dev/null; then
		echo "the image ships SSH host keys:" /etc/ssh/ssh_host_* >&2
		exit 1
	fi
	# Exactly one display manager may own display-manager.service and VT1.
	tuna_dm="$(readlink -f /etc/systemd/system/display-manager.service 2>/dev/null || true)"
	[[ "${tuna_dm##*/}" == "${tuna_gdm_unit}.service" ]] || {
		echo "display-manager.service is '${tuna_dm:-unset}', not ${tuna_gdm_unit}.service" >&2
		exit 1
	}
	if [[ -e /etc/systemd/system/graphical.target.wants/greetd.service ]]; then
		echo "greetd.service is enabled beside GDM; two display managers would race for seat0/VT1" >&2
		exit 1
	fi
	[[ -r "$tuna_gdm_config" ]] || {
		echo "GDM configuration is missing or unreadable: $tuna_gdm_config" >&2
		exit 1
	}
	if gdm_autologin_enabled "$tuna_gdm_config"; then
		echo "GDM automatic login is enabled; the login screen is bypassed" >&2
		exit 1
	fi
	tuna_fresh_account_session_contract "$tuna_gdm_config" || exit 1
	require_unit "$tuna_gdm_unit"
	# GDM offers every visible Wayland session and falls back to its own
	# default when nothing is pre-selected, so only Tuna may be offered.
	for tuna_gdm_other in /usr/share/wayland-sessions/*.desktop; do
		case "$(basename "$tuna_gdm_other")" in
		tuna*.desktop | roost.desktop) continue ;;
		esac
		if ! grep -qx 'NoDisplay=true' "$tuna_gdm_other"; then
			echo "GDM offers a second, non-Tuna session: $tuna_gdm_other" >&2
			exit 1
		fi
	done

	# GNOME Shell's greeter carries the variant accent. The Tuna login screen
	# (tuna_greeter_contract above) does not load GNOME Shell's stylesheets.
	if [[ ! -e /etc/systemd/user/gnome-session@gnome-login.target.d/gnome-login.session.conf ]]; then
		# Preserve each Tuna variant's distro-derived accent without replacing the
		# GNOME Shell resource shipped by its package.
		require_glob /usr/share/tunaos/identity.env
		tuna_gdm_accent="$(awk -F"'" '$1 == "TUNAOS_ACCENT=" { print $2; exit }' /usr/share/tunaos/identity.env)"
		[[ "$tuna_gdm_accent" =~ ^#[[:xdigit:]]{6}$ ]] || {
			echo "Tuna variant accent is invalid in /usr/share/tunaos/identity.env" >&2
			exit 1
		}
		for tuna_gdm_stylesheet in gnome-shell-dark.css gnome-shell-light.css gnome-shell-high-contrast.css; do
			tuna_gdm_theme_file="/usr/share/tunaos/gdm-theme/$tuna_gdm_stylesheet"
			require_glob "$tuna_gdm_theme_file"
			grep -Fqx "  background-color: ${tuna_gdm_accent};" "$tuna_gdm_theme_file" || {
				echo "Tuna GDM theme overlay lacks the variant accent: $tuna_gdm_theme_file" >&2
				exit 1
			}
		done
		tuna_gdm_theme_drop_in=/etc/systemd/user/org.gnome.Shell@gdm.service.d/tunaos-gdm-theme.conf
		require_glob "$tuna_gdm_theme_drop_in"
		grep -Fqx 'Environment=G_RESOURCE_OVERLAYS=/org/gnome/shell/theme=/usr/share/tunaos/gdm-theme' "$tuna_gdm_theme_drop_in" || {
			echo "the GDM greeter is not configured to load the Tuna theme overlay" >&2
			exit 1
		}
	fi
	dm_pattern="^${tuna_gdm_unit}\\.service$"
	;;
niri)
	experience="zirconium-dev/zirconium"
	require_command niri
	require_glob '/usr/share/wayland-sessions/*niri*.desktop'
	require_unit greetd
	# niri is only a compositor: it has no portal, no secret store and no
	# shell of its own. sailfin:niri shipped `niri` and `greetd` and nothing
	# else. The shell is DMS on every base but trixie (require_niri_shell): its
	# package, or on openSUSE the build in Containerfile.opensuse. The portal and
	# the keyring:
	# both are explicit in every niri section that builds (fedora, el10,
	# zypper, pacman). Accept the gtk backend alongside gnome — a variant may
	# reasonably ship only the former.
	require_any_glob \
		'/usr/libexec/xdg-desktop-portal-gnome' '/usr/lib/xdg-desktop-portal-gnome' \
		'/usr/libexec/xdg-desktop-portal-gtk' '/usr/lib/xdg-desktop-portal-gtk'
	require_any_glob '/usr/bin/gnome-keyring-daemon'
	require_niri_shell
	dm_pattern='^greetd\.service$'
	;;
cosmic)
	experience="tunaos/cosmic"
	require_command cosmic-comp
	require_glob '/usr/share/wayland-sessions/*cosmic*.desktop'
	require_unit greetd
	# Extended per tunaOS#916's own checklist item, with the same discipline
	# GNOME/KDE/XFCE were held to: measure the manifest first, then require.
	#
	# cosmic-files and xdg-desktop-portal-cosmic are explicit, non-optional
	# entries in manifests/desktops/cosmic.yaml's apt, fedora, el10 and zypper
	# sections, and in cosmic-arch.yaml's pacman section — the same bar
	# dolphin/konsole (kde) and thunar (xfce) were required on ("explicit in
	# every manifest section that builds"). Without a file manager COSMIC is
	# not merely sparse, it is unusable the same way sailfin:gnome was
	# (tunaos-packages#132, the issue that started this whole contract).
	#
	# el10 used to be excluded because both packages came from the
	# best-effort yselkowitz/cosmic-epel COPR block; since #3132 they come
	# from the Tideforge tier repo as plain required packages, so el10 is
	# held to the same bar.
	#
	# Binary path for cosmic-files confirmed live (mdapi.fedoraproject.org
	# rawhide file list, 2026-08-08): /usr/bin/cosmic-files, so a plain PATH
	# check is correct. xdg-desktop-portal-cosmic confirmed the same way:
	# /usr/libexec/xdg-desktop-portal-cosmic on Fedora — matching this same
	# file's already-twice-measured portal convention (libexec on Fedora/EL/
	# Debian/Ubuntu/openSUSE, lib on Arch, see the table above the case
	# statement), which xdg-desktop-portal-cosmic packaging follows for the
	# same reason its sibling backends (-gnome, -gtk) do: all three build
	# from the same upstream xdg-desktop-portal libexecdir convention per
	# distro. Not independently re-measured on Ubuntu/openSUSE/Arch in this
	# change (no zstd tooling available to read their repodata here) — recorded
	# so the next person knows which half of this is live-verified and which
	# is carried over from an already-established pattern, same as this
	# file's own stated rule asks for.
	require_command cosmic-files
	require_any_glob \
		'/usr/libexec/xdg-desktop-portal-cosmic' \
		'/usr/lib/xdg-desktop-portal-cosmic'
	# cosmic-greeter.service is accepted alongside greetd.service because it is
	# greetd: `ExecStart=greetd --config /etc/greetd/cosmic-greeter.toml`, with
	# `Provides: x-display-manager` and `Pre-Depends: greetd` on the deb. On
	# Ubuntu its postinst claims the display-manager.service alias, so
	# `systemctl show -P Id display-manager.service` reports cosmic-greeter
	# there while Fedora/EL10 report greetd. Pinning only greetd would fail
	# grouper:cosmic on a correctly-wired COSMIC login screen.
	dm_pattern='^(greetd|cosmic-greeter)\.service$'
	;;
xfce)
	experience="tunaos/xfce"
	require_command xfce4-session
	require_any_glob '/usr/share/xsessions/*xfce*.desktop' '/usr/share/wayland-sessions/*xfce*.desktop'
	require_any_unit gdm gdm3 lightdm greetd
	# sailfin:xfce shipped a session with no file manager thumbnails, no
	# gvfs and NO portal at all — Flatpak file dialogs were simply broken.
	# thunar and xdg-desktop-portal-gtk are explicit in every xfce section
	# that builds (fedora, el10, apt, zypper, pacman). NOT asserted:
	# xfce4-terminal — Debian gets it via the `xfce4` metapackage's
	# Recommends, which an apt build may legitimately not install.
	require_command thunar
	require_any_glob \
		'/usr/libexec/xdg-desktop-portal-gtk' '/usr/lib/xdg-desktop-portal-gtk'

	# xfwl4 reads xfwm4's THEME DATA and panics without it — not a warning, a
	# hard abort before the session exists:
	#
	#   xfwl4::backend::udev: Using renderD128 as primary GPU
	#   smithay::wayland::socket: Created new socket name="wayland-1"
	#   thread 'main' panicked at src/core/state.rs:260:74:
	#   Failed to load initial config: Failed to find theme named Default
	#
	# yellowfin:xfce in installer-smoke run 31183217981 booted to a console of
	# that backtrace: no desktop, no installer, nothing to screenshot. It reads
	# like the GPU-less runner limitation and is not — the same log line says a
	# render node WAS found.
	#
	# xfce.sh already pulls xfwm4 for this reason, but through
	# install_available, which is best-effort by design and skips silently when
	# the package does not resolve on a base. So the theme data can be absent
	# with nothing in the build log to say so, and the first symptom is a
	# compositor panic on a user's machine. Assert it here instead: an image
	# whose compositor cannot start is not a shippable image.
	#
	# Guarded on xfwl4 being present because the X11 branch (xfwm4 as the WM on
	# bases without the Wayland stack) pulls the same package as a dependency
	# and would never reach this state.
	if command -v xfwl4 >/dev/null 2>&1; then
		require_any_glob \
			'/usr/share/themes/Default/xfwm4/themerc' \
			'/usr/share/themes/Default/xfwm4'
	fi

	xfce_greetd_greeter_contract
	dm_pattern='^(gdm|gdm3|lightdm|greetd)\.service$'
	;;
pantheon)
	# gurnard only: Pantheon comes exclusively from ppa:elementary-os/stable
	# (manifests/desktops/pantheon.yaml). Until 2026-08-07 this case did not
	# exist, so gurnard:pantheon sailed through the LUKS gates with
	# desktop_contract=absent — a green cell whose desktop was never proven
	# (run 31074188677, found by the full-matrix contract audit). The asserts
	# mirror what the manifest actually installs, nothing invented: `gala` is
	# the compositor package and its binary keeps that name, the session
	# entry ships as pantheon.desktop, and the manifest pins
	# display_manager: lightdm.
	experience="tunaos/pantheon"
	require_command gala
	# Session entries measured from the PPA deb itself (pantheon-xsession-
	# settings 8.1.0+r419, dpkg -c, 2026-08-07): xsessions/pantheon.desktop
	# and wayland-sessions/pantheon-wayland.desktop. The first run of this
	# contract (31187758113) failed here and the failure was REAL: no package
	# in the manifest shipped any session entry at all — the greeter had
	# nothing to launch. pantheon-xsession-settings is that package; the
	# manifest now installs it.
	require_any_glob '/usr/share/xsessions/pantheon*.desktop' \
		'/usr/share/wayland-sessions/pantheon*.desktop'
	require_any_unit lightdm
	pantheon_terminal_shortcut_contract
	require_pantheon_session_user_units
	dm_pattern='^lightdm\.service$'
	;;
*) exit 0 ;;
esac

# Outside the case on purpose: lightdm is not one desktop's concern. xfce uses
# it on Debian, pantheon uses it on Ubuntu, and the two paid for the same
# missing package separately. Whichever desktop is being verified, if the image
# ended up with lightdm it needs an X server.
x11_display_manager_has_a_server

# Outside the case on purpose: every desktop needs a screen reader.
require_screen_reader
# Only the GNOME-shell sessions read this key for their terminal.
if [[ "$desktop" == gnome || "$desktop" == tuna ]]; then
	require_monospace_terminal_font
fi

# A graphical login is not operable without the system message bus. Some
# display managers (SDDM and greetd) remain active when dbus-broker has failed,
# so the display-manager check below cannot stand in for this one. That exact
# shape emitted DESKTOP_CONTRACT_OK on yellowfin:niri in tunaOS#2664.
#
# Resolve dbus.service instead of assuming dbus-broker: supported bases may use
# dbus-daemon, and the contract is about the bus rather than its implementation.
verify_system_bus() {
	local bus_unit state
	bus_unit=$(systemctl show -P Id dbus.service 2>/dev/null || true)
	bus_unit="${bus_unit:-dbus.service}"
	if systemctl is-active --quiet "$bus_unit" 2>/dev/null; then
		return 0
	fi
	state=$(systemctl is-active "$bus_unit" 2>/dev/null || true)
	report_fail "system_bus_inactive unit=${bus_unit} state=${state:-unknown}"
}

if [[ "$mode" == --runtime ]]; then
	# Each check is individually gated so a single failure doesn't
	# kill the script silently via `set -e`. The final marker is
	# written to the serial console regardless of partial failures.
	ok=1
	report_fail() {
		local reason="$1"
		echo "TUNAOS_DESKTOP_CONTRACT_FAIL reason=${reason}" | tee /dev/ttyS0 2>/dev/null || true
		ok=0
	}
	verify_system_bus
	if ! command -v remora >/dev/null 2>&1; then
		report_fail remora_not_found
	fi
	if ! compgen -G '/usr/share/tunaos/experience-contracts/remora' >/dev/null 2>&1; then
		report_fail remora_contract_missing
	fi
	check_rpak_runtime
	if [[ -e /usr/bin/flatpak && -e /usr/bin/rpak && /usr/bin/flatpak -ef /usr/bin/rpak ]]; then
		report_fail flatpak_replaced_by_rpak
	fi
	# NB: never check `is-active graphical.target` here. This service is
	# WantedBy=graphical.target, and targets gain implicit After= on their
	# wants — the target cannot become active until this script exits, so
	# that check self-deadlocks into a guaranteed failure. Assert the boot
	# *default* instead; liveness comes from the display-manager check below.
	if [[ "$(systemctl get-default 2>/dev/null)" != graphical.target ]]; then
		report_fail default_target_not_graphical
	fi
	# Check the display-manager.service alias (every DM registers it) and
	# verify its Id resolves to a DM this desktop's contract allows — robust
	# to per-distro unit names (gdm vs gdm3, lightdm vs greetd for xfce).
	dm_id=$(systemctl show -P Id display-manager.service 2>/dev/null || true)
	if ! systemctl is-active --quiet display-manager.service 2>/dev/null; then
		report_fail "dm_inactive desktop=$desktop"
		# `dm_inactive` alone is not a diagnosis, and the reason why is
		# structural: the DM logs to the journal, while the E2E gate can only
		# read the serial console, so the actual error is invisible and every
		# hypothesis costs a full image build. Ship the evidence with the
		# failure — this is how a greetd exiting instantly on a missing
		# greeter account looked identical to one whose greeter could not
		# render.
		{
			systemctl show \
				--property=Id,ActiveState,SubState,Result,ExecMainStatus,NRestarts \
				display-manager.service
			[[ -n "$dm_id" ]] && journalctl -b --no-pager -n 25 -u "$dm_id"
		} 2>&1 | sed 's/^/dm_diag: /' | tee /dev/ttyS0 2>/dev/null || true
	elif [[ ! "$dm_id" =~ $dm_pattern ]]; then
		report_fail "dm_mismatch dm=${dm_id:-unknown} expected=${dm_pattern}"
	fi
	if [[ "$ok" -eq 1 ]]; then
		# e2e_checks= tells the E2E harness whether this image has the checks
		# unit (build_scripts/install-e2e-runtime-checks.sh). That unit runs
		# only on a boot with tunaos.e2e, so a harness boot of an image that has
		# it must also print TUNAOS_INSTALL_CHECKS_RESULT. scripts/iso-e2e.sh
		# fails on `installed` with no RESULT line: a credential that no longer
		# reaches the guest is a dead gate, not a skip (tunaOS#5193).
		e2e_checks=absent
		[[ -f "${TUNAOS_VERIFY_ROOT:-}/usr/lib/systemd/system/tunaos-e2e-runtime-checks.service" ]] &&
			e2e_checks=installed
		echo "TUNAOS_DESKTOP_CONTRACT_OK desktop=$desktop experience=$experience e2e_checks=$e2e_checks" | tee /dev/ttyS0 2>/dev/null || true
	fi
	# Always emit a final summary marker (OK or FAIL) so the gate has a
	# deterministic signal regardless of which individual reason fired.
	if [[ "$ok" -eq 0 ]]; then
		echo "TUNAOS_DESKTOP_CONTRACT_FAIL desktop=$desktop" | tee /dev/ttyS0 2>/dev/null || true
	fi
	marker_emitted=1
else
	# ── Static unit-graph validation (pattern from secureblue's
	# validate_systemd_unit_files.sh) ── catches unit typos, missing
	# executables and broken dependency graphs before the image ships.
	# Warn-only by default (upstream units carry pre-existing noise on some
	# variants); SYSTEMD_VERIFY_FATAL=1 enforces, mirroring BOOTC_LINT_FATAL.
	#
	# --man=no matches e2e-runtime-checks.sh (bootc images strip man pages,
	# which fails systemd-analyze's man-existence check). --recursive-errors=no
	# verifies the target itself without warning on upstream units we do not
	# ship; the transitive sweep stays informational below. --user needs
	# XDG_RUNTIME_DIR in container builds (without a logind session it exits 1
	# with "Failed to lookup RuntimeDirectory path: No such device or address").
	if command -v systemd-analyze >/dev/null 2>&1; then
		verify_rc=0
		systemd-analyze verify --man=no --recursive-errors=no graphical.target || verify_rc=$?
		_xdg_runtime_tmp=""
		_xdg_runtime_dir="${XDG_RUNTIME_DIR:-}"
		if [[ -z "$_xdg_runtime_dir" ]]; then
			_xdg_runtime_tmp="$(mktemp -d)"
			chmod 700 "$_xdg_runtime_tmp"
			_xdg_runtime_dir="$_xdg_runtime_tmp"
		fi
		XDG_RUNTIME_DIR="$_xdg_runtime_dir" \
			systemd-analyze verify --user --man=no --recursive-errors=no default.target || verify_rc=$?
		_sys_warnings="$(systemd-analyze verify --man=no --recursive-errors=yes graphical.target 2>&1 || true)"
		if [[ -n "$_sys_warnings" ]]; then
			echo "# systemd-analyze warnings across graphical.target (informational):"
			sed 's/^/#   /' <<<"$_sys_warnings"
		fi
		_user_warnings="$(XDG_RUNTIME_DIR="$_xdg_runtime_dir" \
			systemd-analyze verify --user --man=no --recursive-errors=yes default.target 2>&1 || true)"
		if [[ -n "$_user_warnings" ]]; then
			echo "# systemd-analyze warnings across user default.target (informational):"
			sed 's/^/#   /' <<<"$_user_warnings"
		fi
		[[ -n "$_xdg_runtime_tmp" ]] && rm -rf "$_xdg_runtime_tmp"
		if [[ "$verify_rc" -ne 0 ]]; then
			echo "::warning::systemd-analyze verify reported unit problems (desktop=${desktop})"
			if [[ "${SYSTEMD_VERIFY_FATAL:-0}" -eq 1 ]]; then
				echo "ERROR: SYSTEMD_VERIFY_FATAL=1 and unit verification failed" >&2
				exit 1
			fi
		fi
	fi

	# ── Launcher validation (pattern from ublue-os/aurora's 20-tests.sh) ──
	# desktop-file-validate every shipped launcher; exit code only reflects
	# errors (not warnings), but stock distro apps still carry occasional
	# errors, so warn-only by default with DESKTOP_VALIDATE_FATAL=1 to
	# enforce. Session files are excluded: DesktopNames et al. are legal in
	# session entries but flagged by the validator.
	if command -v desktop-file-validate >/dev/null 2>&1 && compgen -G '/usr/share/applications/*.desktop' >/dev/null; then
		invalid=0
		while IFS= read -r f; do
			if ! desktop-file-validate "$f" >/dev/null 2>&1; then
				echo "invalid desktop file: $f"
				desktop-file-validate "$f" 2>&1 | sed 's/^/  /' || true
				invalid=$((invalid + 1))
			fi
		done < <(find /usr/share/applications -maxdepth 1 -name '*.desktop')
		if [[ "$invalid" -gt 0 ]]; then
			echo "::warning::${invalid} desktop file(s) failed validation (desktop=${desktop})"
			if [[ "${DESKTOP_VALIDATE_FATAL:-0}" -eq 1 ]]; then
				echo "ERROR: DESKTOP_VALIDATE_FATAL=1 and desktop files failed validation" >&2
				exit 1
			fi
		fi
	fi

	# ── Codec baseline ──
	# "Codecs installed" was promised on every family and verified on none —
	# the EL10 x86_64_v2 leg shipped ffmpeg-free only (no H.264/H.265 at
	# all) and marlin shipped gst-plugins-ugly without gst-libav (x264
	# ENcoder present, no mainstream DEcoder), and both were green. Two
	# file-level proofs, both cheap and network-free:
	#
	# 1. The GStreamer libav plugin exists — the piece that lets totem,
	#    thumbnailers and WebKit decode through libavcodec. One measured
	#    path per packaging family (repo rule: no unmeasured globs):
	#      rpm/openSUSE/Gentoo  /usr/lib64/gstreamer-1.0/libgstlibav.so
	#      Arch                 /usr/lib/gstreamer-1.0/libgstlibav.so
	#      Debian/Ubuntu        /usr/lib/<triplet>/gstreamer-1.0/libgstlibav.so
	#      (the apt path MEASURED on ubuntu:noble — gstreamer1.0-libav ships
	#      /usr/lib/x86_64-linux-gnu/gstreamer-1.0/libgstlibav.so)
	# 2. `ffmpeg -decoders` actually lists h264 — the plugin above routes
	#    into libavcodec, so a free-codec libavcodec (the exact v2 failure)
	#    is caught here even though the plugin file exists.
	require_any_glob \
		'/usr/lib64/gstreamer-1.0/libgstlibav.so' \
		'/usr/lib/gstreamer-1.0/libgstlibav.so' \
		'/usr/lib/*/gstreamer-1.0/libgstlibav.so'
	require_command ffmpeg
	if command -v ffmpeg >/dev/null 2>&1; then
		# NEVER pipe ffmpeg straight into `grep -q` here. grep -q exits at the
		# first match, ffmpeg is still writing its ~30 KB decoder list, gets
		# SIGPIPE, exits 141 — and under this script's `set -o pipefail` the
		# pipeline reports failure WITH the decoder present. That is not a
		# race in practice: measured on ubuntu:noble (ffmpeg 6.1.1, h264
		# decoder confirmed in the output), the piped form returned 141 on
		# five out of five runs and failed gurnard:pantheon's proof build
		# (run 31196812732) with a message blaming a "crippled libavcodec"
		# the image did not have. Capture first, then grep the variable —
		# and keep "ffmpeg would not run" distinct from "ffmpeg runs but
		# cannot decode", because their fixes live in different places
		# (packaging deps vs codec sourcing).
		# Both failure branches dump the evidence that names the cause,
		# because this check fired on guppy:xfce (run 31201546516) with a
		# freshly source-built ffmpeg 8.1.2 whose USE line showed x264 —
		# a build where the native h264 decoder should be unconditional —
		# while the same check passes inside the July guppy:gnome image
		# and against Alpine's 8.1.2. Three container reproductions of the
		# tooling stage could not replicate it (portage tree drift), so
		# the next failing run must answer for itself: WHICH ffmpeg ran,
		# what its configure line disabled, what it printed to stderr
		# (previously discarded), and what the decoder list actually held.
		_ffmpeg_diag() {
			{
				echo "codec_diag: ffmpeg=$(command -v ffmpeg)"
				ffmpeg -version 2>&1 | head -2 | sed 's/^/codec_diag: /'
				ffmpeg -version 2>&1 | tr ' ' '\n' | grep -- '--disable-\(everything\|decoders\|decoder=[a-z0-9_]*\)' | sed 's/^/codec_diag: configure /'
				echo "codec_diag: decoders_stdout_bytes=${#_ffmpeg_decoders}"
				echo "codec_diag: decoders_stderr: ${_ffmpeg_stderr:-<empty>}"
				grep -i 'h26' <<<"$_ffmpeg_decoders" | head -5 | sed 's/^/codec_diag: h26x /'
			} >&2 || true
		}
		_ffmpeg_decoders=""
		_ffmpeg_stderr=""
		_ffmpeg_rc=0
		_ffmpeg_stderr_file="$(mktemp)"
		_ffmpeg_decoders="$(ffmpeg -hide_banner -decoders 2>"$_ffmpeg_stderr_file")" || _ffmpeg_rc=$?
		_ffmpeg_stderr="$(head -c 2048 "$_ffmpeg_stderr_file")"
		rm -f "$_ffmpeg_stderr_file"
		if ((_ffmpeg_rc != 0)); then
			echo "ffmpeg is installed but would not run (broken dependencies?) — cannot verify codecs" >&2
			_ffmpeg_diag
			if [[ "${IS_HUMMINGBIRD:-false}" != "true" ]]; then
				exit 1
			fi
			waive
		elif ! grep -q ' h264 ' <<<"$_ffmpeg_decoders"; then
			echo "ffmpeg cannot decode h264 — a free/crippled libavcodec is installed" >&2
			_ffmpeg_diag
			# ELN (wahoo) is the one base where this is a measured property of
			# the upstream compose rather than a packaging mistake this repo
			# can fix, so it is named, marked and let through — never silently.
			#
			# Measured on the pinned eln-bootc digest, 2026-08-25:
			#   - eln-{baseos,appstream,crb,extras} carry no ffmpeg and no
			#     gstreamer1-plugins-ugly; RPM Fusion publishes no ELN branch.
			#   - ffmpeg-free 8.1.2 lists exactly one h264 entry,
			#     `libopenh264 ... (codec h264)` — which does not match the
			#     ' h264 ' decoder-column test above, and would not deserve to:
			#   - the only openh264 in ELN is `noopenh264-2.6.0-5.eln158`,
			#     Fedora's API-compatible STUB. Encoding a 1s testsrc through
			#     it produced a 0-byte file ("Nothing was written into output
			#     file"), so the decoder is present in the list and does
			#     nothing. That is the crippled case, correctly detected.
			#   - no hevc/H.265 decoder is listed at all.
			#
			# So wahoo has NO working H.264 or H.265 path, and the marker says
			# so in the build log rather than a green cell implying otherwise.
			# Remove this branch — do not extend it — the day ELN gains a
			# functional codec source. It must never be widened to accept
			# `libopenh264` generally: on a base where the real openh264 is
			# installed that name means working decode, and on this one it
			# means the stub, so the name cannot carry the distinction.
			if [[ "${IS_ELN:-false}" == "true" ]]; then
				echo "TUNAOS_CODEC_GAP: ELN publishes no functional H.264/H.265 decoder (ffmpeg-free + noopenh264 stub, no RPM Fusion ELN branch); wahoo images cannot play mainstream video (tunaOS: ELN preview lane)" >&2
			elif [[ "${IS_HUMMINGBIRD:-false}" != "true" ]]; then
				exit 1
			fi
			waive
		fi
	fi

	# ── KDE version-skew guard (pattern from ublue-os/aurora's 20-tests.sh) ──
	# Mid-compose repo skew can ship kwin/kscreen from a newer Plasma than
	# plasma-desktop; the session then crashes at login while every package
	# transaction "succeeded". Version equality across installed Plasma core
	# packages is a hard invariant on rpm variants — fail the build on skew.
	if [[ "$desktop" == kde ]] && command -v rpm >/dev/null 2>&1; then
		if plasma_ver=$(rpm -q --qf '%{VERSION}' plasma-desktop 2>/dev/null); then
			for pkg in kscreen kwin; do
				if pkg_ver=$(rpm -q --qf '%{VERSION}' "$pkg" 2>/dev/null); then
					if [[ "$plasma_ver" != "$pkg_ver" ]]; then
						echo "ERROR: KDE version skew: plasma-desktop=${plasma_ver} but ${pkg}=${pkg_ver}" >&2
						exit 1
					fi
				fi
			done
		fi
		# Qt skew is the same failure mode one layer down (aurora compares
		# qt6-qtbase against qt6-filesystem as a repo-freshness indicator).
		if qt_ver=$(rpm -q --qf '%{VERSION}' qt6-qtbase 2>/dev/null); then
			if qtfs_ver=$(rpm -q --qf '%{VERSION}' qt6-filesystem 2>/dev/null); then
				if [[ "$qt_ver" != "$qtfs_ver" ]]; then
					echo "ERROR: Qt version skew: qt6-qtbase=${qt_ver} but qt6-filesystem=${qtfs_ver}" >&2
					exit 1
				fi
			fi
		fi
	fi

	# ── Flatpak baseline (store + browser + a remote that can serve them) ──
	# Asserts exactly what the build now lays down, nothing aspirational:
	# tuna-flatpak-remote.sh bakes the Flathub remote on every base, and
	# flatpak-preinstall.sh declares the common curated set
	# from the primary policy and enables its service where available.
	# Installed apps remain separate from declarations. The generated policy
	# adapter is installed by the recipe and checked against a frozen fixture.
	if command -v flatpak >/dev/null 2>&1; then
		require_glob '/etc/flatpak/remotes.d/flathub.flatpakrepo'
		require_rpak_integration
		if [[ -e /usr/bin/flatpak && -e /usr/bin/rpak && /usr/bin/flatpak -ef /usr/bin/rpak ]]; then
			echo "/usr/bin/flatpak must remain the real Flatpak engine, not rpak" >&2
			if [[ "${IS_HUMMINGBIRD:-false}" != "true" ]]; then
				exit 1
			fi
		fi
		_fp_policy=/usr/share/flatpak/tunaos-preinstall-policy.tsv
		require_glob "$_fp_policy"
		_fp_apps=()
		while IFS=$'\t' read -r _fp_scope _fp_app _fp_branch _fp_remote; do
			[[ "$_fp_scope" == '#'* || -z "$_fp_scope" ]] && continue
			if [[ "$_fp_scope" == '*' || "$_fp_scope" == "$desktop" ]]; then
				_fp_apps+=("${_fp_app}:${_fp_branch}")
				# An app published on FlatPark or a project's tuna-os remote
				# installs only if that remote is registered system-wide
				# (tuna-flatpak-remote.sh).
				if [[ "$_fp_remote" == flatpark || "$_fp_remote" == tuna-os ]]; then
					require_glob "/etc/flatpak/remotes.d/${_fp_remote}.flatpakrepo"
				fi
			fi
		done <"$_fp_policy"
		if [[ ${#_fp_apps[@]} -gt 0 ]]; then
			require_glob '/usr/share/flatpak/preinstall.d/*.preinstall'
		fi
		for _fp_spec in "${_fp_apps[@]}"; do
			_fp_app="${_fp_spec%:*}"
			_fp_branch="${_fp_spec##*:}"
			if ! awk -v header="[Flatpak Preinstall ${_fp_app}]" -v branch="$_fp_branch" '
				function finish() { if (active) { found = 1; if (value != branch) bad = 1 } }
				FNR == 1 { finish(); active = 0; value = "" }
				{ sub(/\r$/, "") }
				/^\[/ { finish(); active = ($0 == header); value = ""; next }
				active && /^Branch=/ { value = substr($0, 8) }
				END { finish(); exit (!found || bad) }
			' /usr/share/flatpak/preinstall.d/*.preinstall; then
				echo "missing or conflicting flatpak preinstall declaration: ${_fp_app}/${_fp_branch}" >&2
				if [[ "${IS_HUMMINGBIRD:-false}" != "true" ]]; then
					exit 1
				fi
			fi
		done
		# Where the unit exists, declarations without the service are inert —
		# that combination shipped: preinstall files with nothing to run them.
		# A unit whose flatpak has no `preinstall` command (common's copy on
		# noble) fails every boot instead, so there it must be masked.
		if [[ -f /usr/lib/systemd/system/flatpak-preinstall.service ]] && ! flatpak preinstall --help >/dev/null 2>&1; then
			if [[ "$(systemctl is-enabled flatpak-preinstall.service 2>/dev/null)" != masked ]]; then
				echo "flatpak-preinstall.service is shipped but this flatpak has no 'preinstall' command, and the unit is not masked — it would fail every boot" >&2
				exit 1
			fi
			echo "info: this base's flatpak has no 'preinstall' command; flatpak-preinstall.service is masked and declarations are documentation until it does"
		elif [[ -f /usr/lib/systemd/system/flatpak-preinstall.service ]]; then
			if ! systemctl is-enabled flatpak-preinstall.service >/dev/null 2>&1; then
				echo "flatpak-preinstall.service is shipped but not enabled — the declared flatpaks would never install" >&2
				if [[ "${IS_HUMMINGBIRD:-false}" != "true" ]]; then
					exit 1
				fi
			fi
		else
			echo "info: this base's flatpak ships no flatpak-preinstall.service; declarations are documentation until it does"
		fi
	fi

	# ── Branding & Asset Contract ──
	# Wallpapers: shipping only upstream artwork means a user sees upstream background on login.
	if ! compgen -G "/usr/share/backgrounds/tunaos*" >/dev/null &&
		! compgen -G "/usr/share/backgrounds/*/tunaos*" >/dev/null &&
		! compgen -G "/usr/share/backgrounds/bluefin*" >/dev/null; then
		echo "::warning::missing required path: /usr/share/backgrounds/tunaos* (branding wallpaper)" >&2
		if [[ "${WALLPAPER_CHECK_FATAL:-0}" -eq 1 ]]; then
			exit 1
		fi
	fi

	# dconf compiled database: every keyfile dir /etc/dconf/db/<name>.d/ must have
	# a compiled /etc/dconf/db/<name>. Iterate instead of hardcoding local/gdm —
	# distros ship their own keyfile dirs (ibus.d on Arch) already compiled by
	# package postinst; hardcoding local/gdm fails those falsely.
	for _dcf_dir in /etc/dconf/db/*.d; do
		[[ -d "$_dcf_dir" ]] || continue
		if compgen -G "$_dcf_dir/*" >/dev/null 2>&1; then
			_dcf_name="${_dcf_dir%.d}"
			_dcf_name="${_dcf_name##*/}"
			if [[ ! -s "/etc/dconf/db/${_dcf_name}" ]]; then
				echo "missing compiled dconf database: keyfiles in ${_dcf_dir} but /etc/dconf/db/${_dcf_name} is missing or empty (run dconf update)" >&2
				if [[ "${IS_HUMMINGBIRD:-false}" != "true" ]]; then
					exit 1
				fi
			fi
		fi
	done

	install -d /usr/share/tunaos/experience-contracts
	if ((TUNAOS_CONTRACT_WAIVED > 0)); then
		# NOT "passed". The requirements above were unmet and only the
		# hummingbird exemption let the build continue.
		#
		# The CONSUMED signal is the ::warning:: and the marker line below:
		# the warning surfaces as a CI annotation, and TUNAOS_DESKTOP_CONTRACT_*
		# markers are what scripts/iso-e2e.sh greps for.
		#
		# The contract FILE is written for correctness, not because something
		# reads it yet -- today only install-remora.sh writes a sibling and
		# nothing but tests reads either. gen-matrix-status.py takes its
		# per-cell verdicts from a sweep's all.json, not from files inside the
		# image, so wiring this into matrix scoring means teaching that sweep
		# about it. Worth doing; not done here. Claiming otherwise would be
		# the same shape of error as the "contract passed" line this block
		# replaces.
		printf 'desktop=%s\nexperience=%s\nvalidated_at_build=false\nwaived_requirements=%s\n' \
			"$desktop" "$experience" "$TUNAOS_CONTRACT_WAIVED" \
			>"/usr/share/tunaos/experience-contracts/${desktop}"
		echo "::warning::desktop experience contract WAIVED: ${desktop} (${experience}) — ${TUNAOS_CONTRACT_WAIVED} requirement(s) unmet; this image is NOT a verified ${desktop} desktop"
		echo "TUNAOS_DESKTOP_CONTRACT_WAIVED desktop=${desktop} missing=${TUNAOS_CONTRACT_WAIVED}"
	else
		printf 'desktop=%s\nexperience=%s\nvalidated_at_build=true\n' "$desktop" "$experience" \
			>"/usr/share/tunaos/experience-contracts/${desktop}"
		echo "desktop experience contract passed: $desktop ($experience)"
	fi
fi
