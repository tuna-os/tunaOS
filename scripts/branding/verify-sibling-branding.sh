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
	if [[ "$out" == *"${SIBLING_NAME}"*"part of ${TUNAOS_PROJECT_NAME}, built on ${SIBLING_BASE}"* ]]; then
		pass fastfetch "names ${SIBLING_NAME}, part of ${TUNAOS_PROJECT_NAME}"
	else
		fail fastfetch "output does not name '${SIBLING_NAME}' and 'part of ${TUNAOS_PROJECT_NAME}': $(printf '%s' "$out" | grep -m1 -i 'part of\|system' | tr -d '\033')"
	fi
}

check_issue() {
	local issue="${R}/etc/issue"
	if [[ ! -r "$issue" ]]; then
		fail issue "no /etc/issue"
	elif grep -q 'S{PRETTY_NAME}' "$issue" && grep -q "built on ${SIBLING_BASE}" "$issue" &&
		grep -q "38;2;${SIBLING_ACCENT_RGB//,/;}m" "$issue"; then
		pass issue "PRETTY_NAME in ${SIBLING_ACCENT}, built on ${SIBLING_BASE}"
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

# Boot loader entries take their title from PRETTY_NAME. A live medium and a
# composefs system with an unmounted ESP have none to read.
check_boot_entries() {
	local entry title bad="" n=0
	shopt -s nullglob
	for entry in "${R}"/boot/loader/entries/*.conf "${R}"/boot/efi/loader/entries/*.conf "${R}"/efi/loader/entries/*.conf; do
		title="$(sed -n 's/^title[[:space:]]\+//p' "$entry" | head -1)"
		n=$((n + 1))
		[[ "$title" == "${SIBLING_NAME}"* ]] || bad+="${entry#"$R"}: '${title}'; "
	done
	shopt -u nullglob
	if [[ $n -eq 0 ]]; then
		skip boot.bls "no boot loader entries readable"
	elif [[ -n "$bad" ]]; then
		fail boot.bls "${bad%; }"
	else
		pass boot.bls "${n} entries titled ${SIBLING_NAME}"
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
