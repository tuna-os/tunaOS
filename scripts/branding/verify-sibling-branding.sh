#!/usr/bin/env bash
# Runtime branding check of a BuildStream sibling image (Tromsø, Brussels,
# Ohio, Athens). render-sibling-branding.py installs it as
# /usr/libexec/<project id>/verify-sibling-branding with a unit that runs it on
# every boot, and installs the values it expects, rendered from tunaos.toml:
#
#   /usr/share/<project id>/sibling-branding.env   name, accent, splash, ...
#   /usr/share/<project id>/sibling-os-release     the os-release branding keys
#
# It reads what the running system shows and prints one verdict line, in the
# format of the variants' verify-branding.sh --runtime, which the boot gates
# of the sibling repositories require on the serial console:
#
#   TUNAOS_BRANDING_OK variant=<id> desktop=<desktop> checks=<n> skipped=<k>
#   TUNAOS_BRANDING_FAIL variant=<id> desktop=<desktop> failed=<id,id,...>
#
# Every path is read under SIBLING_BRANDING_ROOT, and every command is looked
# up on PATH, so tests run it over a fixture tree.
set -uo pipefail

R="${SIBLING_BRANDING_ROOT:-}"

# Upstream names that a user must never see in the identity. The same list as
# build_scripts/checks/verify-branding-runtime.sh, word-matched.
DENYLIST=(ubuntu debian fedora centos almalinux "alma linux" kitten rocky rhel
	"red hat" redhat opensuse suse gentoo "arch linux" archlinux elementary
	bluefin aurora bazzite "universal blue" ublue "gnome os" "kde linux")

failed=()
checks=0
skipped=0

pass() {
	checks=$((checks + 1))
	echo "  ok: [$1] $2"
}
skip() {
	checks=$((checks + 1))
	skipped=$((skipped + 1))
	echo "  skip: [$1] $2"
}
fail() {
	checks=$((checks + 1))
	failed+=("$1")
	echo "  FAIL: [$1] $2" >&2
}

deny_hits() {
	local text name hits=()
	text=" $(printf '%s' "${1,,}" | tr -c 'a-z0-9' ' ' | tr -s ' ') "
	for name in "${DENYLIST[@]}"; do
		[[ "$text" == *" ${name} "* ]] && hits+=("$name")
	done
	printf '%s' "${hits[*]}"
}

osr_get() { # <file> <key>
	[[ -r "$1" ]] || return 0
	sed -n "s/^${2}=//p" "$1" | head -1 | sed -E 's/^"(.*)"$/\1/; s/^'"'"'(.*)'"'"'$/\1/'
}

shopt -s nullglob
envs=("${R}"/usr/share/*/sibling-branding.env)
shopt -u nullglob
if [[ ${#envs[@]} -ne 1 ]]; then
	echo "TUNAOS_BRANDING_FAIL variant=unknown desktop=unknown failed=expected-values (found ${#envs[@]} sibling-branding.env files)"
	exit 1
fi
EXPECTED_ENV="${envs[0]}"
EXPECTED_OSR="$(dirname "$EXPECTED_ENV")/sibling-os-release"
# shellcheck source=/dev/null
. "$EXPECTED_ENV"
: "${SIBLING_ID:?}" "${SIBLING_NAME:?}" "${SIBLING_DESKTOP:?}" "${TUNAOS_PROJECT_NAME:?}" "${TUNAOS_PROJECT_ID:?}"

# os-release: every key the config renders, in both files a reader may open.
check_os_release() {
	local file key want got diffs="" denied="" keys
	# VARIANT and VARIANT_ID name the desktop; a flavor of the image (Ohio's
	# NVIDIA and gaming builds) names itself there instead. Both stay under
	# the denylist below.
	keys="$(sed -n 's/^\([A-Z_]*\)=.*/\1/p' "$EXPECTED_OSR" | grep -vxE 'VARIANT|VARIANT_ID')"
	for file in "${R}/usr/lib/os-release" "${R}/etc/os-release"; do
		[[ -e "$file" ]] || continue
		for key in $keys; do
			want="$(osr_get "$EXPECTED_OSR" "$key")"
			got="$(osr_get "$file" "$key")"
			[[ "$got" == "$want" ]] || diffs+="${file#"$R"}:${key}='${got}' want '${want}'; "
		done
		for key in NAME PRETTY_NAME VARIANT DEFAULT_HOSTNAME LOGO HOME_URL DOCUMENTATION_URL SUPPORT_URL BUG_REPORT_URL; do
			got="$(osr_get "$file" "$key")"
			[[ -z "$(deny_hits "$got")" ]] || denied+="${file#"$R"}:${key}='${got}'; "
		done
	done
	if [[ ! -r "${R}/usr/lib/os-release" ]]; then
		fail os-release.config "no /usr/lib/os-release"
	elif [[ -n "$diffs" ]]; then
		fail os-release.config "${diffs%; }"
	else
		pass os-release.config "every rendered key matches tunaos.toml (NAME=${SIBLING_NAME})"
	fi
	if [[ -n "$denied" ]]; then
		fail os-release.denylist "${denied%; }"
	else
		pass os-release.denylist "no upstream name in the identity keys"
	fi
}

# The hostname: the installer's /etc/hostname, else DEFAULT_HOSTNAME.
check_hostname() {
	local now static
	now="$(cat "${R}/proc/sys/kernel/hostname" 2>/dev/null || true)"
	static="$(sed -e 's/#.*//' -e '/^[[:space:]]*$/d' "${R}/etc/hostname" 2>/dev/null | head -1 | tr -d '[:space:]')"
	if [[ -z "$now" ]]; then
		skip hostname "no /proc/sys/kernel/hostname"
	elif [[ "$now" == localhost* || -n "$(deny_hits "$now")" ]]; then
		fail hostname "hostname '${now}' is a default or an upstream name"
	elif [[ -n "$static" && "$now" == "$static" ]]; then
		pass hostname "'${now}' from /etc/hostname"
	elif [[ -z "$static" && "$now" == "$SIBLING_DEFAULT_HOSTNAME" ]]; then
		pass hostname "'${now}' is DEFAULT_HOSTNAME"
	else
		fail hostname "hostname '${now}', want '${static:-$SIBLING_DEFAULT_HOSTNAME}'"
	fi
}

check_fastfetch() {
	local out home
	if ! command -v fastfetch >/dev/null 2>&1; then
		fail fastfetch "fastfetch is not installed"
		return
	fi
	if [[ ! -r "${R}/etc/xdg/fastfetch/config.jsonc" ]]; then
		fail fastfetch "no /etc/xdg/fastfetch/config.jsonc"
		return
	fi
	home="$(mktemp -d)"
	# A new account: no ~/.config/fastfetch, so fastfetch reads /etc/xdg.
	out="$(HOME="$home" XDG_CONFIG_HOME="$home/.config" XDG_CONFIG_DIRS="${R}/etc/xdg" \
		fastfetch --pipe -l none 2>&1 || true)"
	rm -rf "$home"
	# Two lines, as render-sibling-branding.py writes the config: the `system`
	# module names the sibling and the project, `built on` names the base.
	local system base
	system="$(sed -n 's/^system[[:space:]][[:space:]]*//p' <<<"$out" | sed 's/[[:space:]]*$//')"
	base="$(sed -n 's/^built on[[:space:]][[:space:]]*//p' <<<"$out" | sed 's/[[:space:]]*$//')"
	if [[ "$system" != *"${SIBLING_NAME}"*"part of ${TUNAOS_PROJECT_NAME}" ]]; then
		fail fastfetch "the 'system' line does not name '${SIBLING_NAME}' and 'part of ${TUNAOS_PROJECT_NAME}': '${system}'"
	elif [[ "$base" != "$SIBLING_BASE" ]]; then
		fail fastfetch "the 'built on' line is '${base}', want '${SIBLING_BASE}'"
	else
		pass fastfetch "names ${SIBLING_NAME}, part of ${TUNAOS_PROJECT_NAME}, built on ${SIBLING_BASE}"
	fi
}

is_live_boot() {
	grep -qE '(^|[[:space:]])(dakota\.live|tunaos\.live|rd\.live\.image|root=live:|boot=live)' "${R}/proc/cmdline" 2>/dev/null
}

BOOTC_STATUS_LOADED=0
BOOTC_STATUS_JSON=""

bootc_status_json() {
	local bootc_bin
	if [[ "$BOOTC_STATUS_LOADED" -eq 0 ]]; then
		BOOTC_STATUS_LOADED=1
		bootc_bin="$(command -v bootc 2>/dev/null || true)"
		# Under SIBLING_BRANDING_ROOT, ignore host system bootc binaries so fixture
		# tests do not read the test runner's /sysroot unless a stub is on PATH.
		if [[ -n "$bootc_bin" ]] && { [[ -z "$R" ]] || [[ "$bootc_bin" != /usr/* && "$bootc_bin" != /bin/* && "$bootc_bin" != /sbin/* ]]; }; then
			BOOTC_STATUS_JSON="$("$bootc_bin" status --json 2>/dev/null || true)"
		fi
	fi
	[[ -n "$BOOTC_STATUS_JSON" ]] || return 1
	printf '%s\n' "$BOOTC_STATUS_JSON"
}

# Switched/upgraded installations retain prior deployment state (status.rollback
# or multiple deployment trees), unlike fresh installs and live media.
is_switched_machine() {
	local json rc root_dir d deploy_count=0
	is_live_boot && return 1
	if json="$(bootc_status_json)" && command -v python3 >/dev/null 2>&1; then
		python3 -c '
import json, sys
try:
    doc = json.load(sys.stdin)
except Exception:
    sys.exit(2)
status = doc.get("status") if isinstance(doc, dict) else None
if not isinstance(status, dict):
    sys.exit(2)
sys.exit(0 if isinstance(status.get("booted"), dict) and isinstance(status.get("rollback"), dict) else 1)
' <<<"$json"
		rc=$?
		[[ $rc -ne 2 ]] && return "$rc"
	fi
	shopt -s nullglob
	for root_dir in "${R}/sysroot/state/deploy" "${R}/state/deploy" "${R}"/sysroot/ostree/deploy/*/deploy "${R}"/ostree/deploy/*/deploy; do
		[[ -d "$root_dir" ]] || continue
		deploy_count=0
		for d in "${root_dir}"/*/etc; do
			[[ -d "$d" ]] && deploy_count=$((deploy_count + 1))
		done
		[[ $deploy_count -ge 1 ]] && break
	done
	shopt -u nullglob
	[[ $deploy_count -ge 2 ]]
}

check_issue() {
	local issue="${R}/etc/issue" factory="${R}/usr/share/factory/etc/issue"
	if [[ ! -r "$issue" ]]; then
		fail issue "no /etc/issue"
	elif grep -q 'S{PRETTY_NAME}' "$issue" && grep -q "built on ${SIBLING_BASE}" "$issue" &&
		grep -q "38;2;${SIBLING_ACCENT_RGB//,/;}m" "$issue"; then
		pass issue "PRETTY_NAME in ${SIBLING_ACCENT}, built on ${SIBLING_BASE}"
	elif [[ -r "$factory" && -s "$factory" ]] && cmp -s "$issue" "$factory" && is_switched_machine; then
		pass issue "retained generic banner matching /usr/share/factory/etc/issue on switched system"
	else
		fail issue "/etc/issue is not the rendered banner: $(head -1 "$issue" | tr -d '\033')"
	fi
}

check_plymouth() {
	local theme="" file
	# plymouthd.conf in /etc wins over the distribution defaults.
	for file in "${R}/etc/plymouth/plymouthd.conf" "${R}/usr/share/plymouth/plymouthd.defaults"; do
		[[ -r "$file" ]] || continue
		theme="$(sed -n 's/^[[:space:]]*Theme[[:space:]]*=[[:space:]]*//p' "$file" | tail -1)"
		[[ -n "$theme" ]] && break
	done
	if [[ "$theme" != "$SIBLING_PLYMOUTH" ]]; then
		fail plymouth "selected theme '${theme}', tunaos.toml says '${SIBLING_PLYMOUTH}'"
	elif [[ ! -r "${R}/usr/share/plymouth/themes/${theme}/${theme}.plymouth" ]]; then
		fail plymouth "theme '${theme}' is selected but /usr/share/plymouth/themes/${theme}/${theme}.plymouth is missing"
	else
		pass plymouth "theme ${theme}"
	fi
}

check_logo() {
	local logo
	logo="$(osr_get "${R}/usr/lib/os-release" LOGO)"
	if [[ "$logo" != "$TUNAOS_PROJECT_ID" ]]; then
		fail logo "LOGO='${logo}', want '${TUNAOS_PROJECT_ID}'"
	elif [[ -r "${R}/usr/share/icons/hicolor/scalable/apps/${logo}.svg" && -r "${R}/usr/share/pixmaps/${logo}.svg" ]]; then
		pass logo "icon ${logo} installed"
	else
		fail logo "no icon file for LOGO=${logo}"
	fi
}

active_deployment_ids() {
	local json got="" tok target
	local -a cmdline_tokens=()
	if json="$(bootc_status_json)" && command -v python3 >/dev/null 2>&1; then
		got="$(
			python3 -c '
import json, sys
try:
    doc = json.load(sys.stdin)
except Exception:
    sys.exit(1)
status = doc.get("status") if isinstance(doc, dict) else None
if not isinstance(status, dict):
    sys.exit(1)
found = False
for name in ("booted", "staged"):
    slot = status.get(name)
    if not isinstance(slot, dict):
        continue
    found = True
    cfs = slot.get("composefs")
    if isinstance(cfs, dict) and isinstance(cfs.get("verity"), str) and cfs["verity"]:
        print("composefs:" + cfs["verity"].lower())
    ost = slot.get("ostree")
    if isinstance(ost, dict):
        checksum = ost.get("checksum")
        serial = ost.get("deploySerial")
        if isinstance(checksum, str) and checksum and serial is not None:
            print(f"ostree_deploy:{checksum}.{serial}")
sys.exit(0 if found else 1)
' <<<"$json" 2>/dev/null || true
		)"
	fi
	if [[ -n "$got" ]]; then
		printf '%s\n' "$got"
		return 0
	fi
	if [[ -r "${R}/proc/cmdline" ]]; then
		read -r -a cmdline_tokens <"${R}/proc/cmdline" || true
		for tok in "${cmdline_tokens[@]}"; do
			case "$tok" in
			composefs=* | composefs.digest=*)
				tok="${tok#*=}"
				tok="${tok#\?}"
				tok="${tok##*:}"
				[[ -n "$tok" ]] && printf 'composefs:%s\n' "${tok,,}"
				;;
			ostree=*)
				tok="${tok#ostree=}"
				if [[ -n "$tok" ]]; then
					printf 'ostree_path:%s\n' "$tok"
					if [[ -L "${R}${tok}" ]]; then
						target="$(readlink "${R}${tok}" 2>/dev/null || true)"
						[[ -n "$target" ]] && printf 'ostree_deploy:%s\n' "${target##*/}"
					fi
				fi
				;;
			esac
		done
	fi
}

entry_deployment_ids() { # <entry-file>
	local line key val tok target
	while IFS= read -r line || [[ -n "$line" ]]; do
		line="${line%%#*}"
		read -r key val <<<"$line" || true
		case "$key" in
		linux | initrd | efi)
			if [[ "$val" =~ bootc_composefs-([0-9A-Fa-f]+) ]]; then
				printf 'composefs:%s\n' "${BASH_REMATCH[1],,}"
			fi
			;;
		options)
			for tok in $val; do
				case "$tok" in
				composefs=* | composefs.digest=*)
					tok="${tok#*=}"
					tok="${tok#\?}"
					tok="${tok##*:}"
					[[ -n "$tok" ]] && printf 'composefs:%s\n' "${tok,,}"
					;;
				ostree=*)
					tok="${tok#ostree=}"
					if [[ -n "$tok" ]]; then
						printf 'ostree_path:%s\n' "$tok"
						if [[ -L "${R}${tok}" ]]; then
							target="$(readlink "${R}${tok}" 2>/dev/null || true)"
							[[ -n "$target" ]] && printf 'ostree_deploy:%s\n' "${target##*/}"
						fi
					fi
					;;
				esac
			done
			;;
		esac
	done <"$1"
}

entry_matches_active() { # <entry-file> <active-ids>
	local eid aid
	while IFS= read -r eid; do
		[[ -n "$eid" ]] || continue
		while IFS= read -r aid; do
			[[ -n "$aid" && "$eid" == "$aid" ]] && return 0
		done <<<"$2"
	done < <(entry_deployment_ids "$1")
	return 1
}

# Boot loader entries take their title from PRETTY_NAME. A live medium and a
# composefs system with an unmounted ESP have none to read. On switched or
# upgraded systems, scope checks to the booted and staged deployments so older
# rollback entries from a previous OS are skipped without modification.
check_boot_entries() {
	local entry title active_ids="" bad="" n=0 total=0 skipped_old=0 esp_total=0
	active_ids="$(active_deployment_ids)"
	shopt -s nullglob
	for entry in "${R}"/boot/loader/entries/*.conf "${R}"/boot/efi/loader/entries/*.conf "${R}"/efi/loader/entries/*.conf; do
		[[ -r "$entry" ]] || continue
		if [[ "${entry##*/}" == bootc-migrate-rollback.conf ]]; then
			skipped_old=$((skipped_old + 1))
			continue
		fi
		total=$((total + 1))
		[[ "$entry" == "${R}/boot/loader/entries/"* ]] || esp_total=$((esp_total + 1))
		if [[ -n "$active_ids" ]] && ! entry_matches_active "$entry" "$active_ids"; then
			skipped_old=$((skipped_old + 1))
			continue
		fi
		title="$(sed -n 's/^title[[:space:]]\+//p' "$entry" | head -1)"
		n=$((n + 1))
		[[ "$title" == "${SIBLING_NAME}"* ]] || bad+="${entry#"$R"}: '${title}'; "
	done
	shopt -u nullglob
	if [[ $total -eq 0 ]]; then
		skip boot.bls "no boot loader entries readable"
	elif [[ $n -eq 0 && $esp_total -eq 0 ]] && grep -q '^composefs:' <<<"$active_ids" &&
		! grep -qv '^composefs:' <<<"$active_ids"; then
		# A composefs deployment boots from an entry on the ESP. With the ESP
		# unmounted, /boot/loader/entries holds only entries of other
		# deployments, such as the ostree entries a switch from an ostree
		# system leaves on the old /boot: the booted entry is not readable.
		skip boot.bls "booted composefs entry is on the unmounted ESP (${skipped_old} entries of other deployments skipped)"
	elif [[ $n -eq 0 ]]; then
		fail boot.bls "no boot loader entry matches booted/staged deployment (${skipped_old} non-active skipped)"
	elif [[ -n "$bad" ]]; then
		fail boot.bls "${bad%; }"
	else
		local note=""
		[[ $skipped_old -gt 0 ]] && note=" (${skipped_old} non-active skipped)"
		pass boot.bls "${n} entries titled ${SIBLING_NAME}${note}"
	fi
}

echo "Branding of ${SIBLING_NAME} against tunaos.toml ([[sibling_images]] ${SIBLING_ID}):"
check_os_release
check_hostname
check_fastfetch
check_issue
check_plymouth
check_logo
check_boot_entries

if [[ ${#failed[@]} -eq 0 ]]; then
	echo "TUNAOS_BRANDING_OK variant=${SIBLING_ID} desktop=${SIBLING_DESKTOP,,} checks=${checks} skipped=${skipped}"
	exit 0
fi
failed_ids="$(
	IFS=,
	echo "${failed[*]}"
)"
echo "TUNAOS_BRANDING_FAIL variant=${SIBLING_ID} desktop=${SIBLING_DESKTOP,,} failed=${failed_ids}"
exit 1
