# shellcheck shell=bash
# Runtime branding assertions: what a user of the INSTALLED, RUNNING system
# sees, as opposed to what the image tree contains. Sourced by
# verify-branding.sh --runtime; it defines functions and records results, it
# prints no verdict of its own.
#
# WHY THIS EXISTS
#
# The build-time contract proved layers 1 and 2 (docs/BRANDING.md) and still
# every one of these shipped on installed systems (BrandScout audit,
# strict-run logs t38 yellowfin:xfce and t68 bonito:niri):
#
#   Boot000A "AlmaLinux Kitten"  \EFI\almalinux\shimx64.efi   UEFI boot entry
#   fedora login:                                              live hostname
#   flatpak-add-fedora-repos.service "Add Fedora flatpak repositories"
#
# None of them exists in an image tree: the firmware entry is written at
# install, the hostname is decided at boot, and the remote is added by a unit
# at boot. Only a check on the booted system can see them.
#
# Every file read is prefixed with TUNAOS_BRANDING_ROOT and every external
# command is looked up on PATH, so tests/bats/test_branding_runtime.bats runs
# each assertion over a fixture tree with stub binaries.

R="${TUNAOS_BRANDING_ROOT:-}"

# Path of a file under /usr/share (tunaOS#5242). A non-FHS base (NixOS) keeps
# /usr for bootc only and reaches the rest through XDG_DATA_DIRS and the system
# profile, so resolve through those. The FHS spelling wins when it exists, and
# is printed when nothing exists, so callers' -r tests fail as they always did.
# It never returns non-zero, so an assignment from it is safe under set -e.
# TUNAOS_NONFHS_SW overrides the profile root for tests.
tunaos_share() {
	local rel="$1" dir
	local -a dirs
	if [[ -e "${R}/usr/share/${rel}" ]]; then
		printf '%s\n' "${R}/usr/share/${rel}"
		return 0
	fi
	IFS=: read -r -a dirs <<<"${XDG_DATA_DIRS:-}"
	dirs+=("${TUNAOS_NONFHS_SW:-/run/current-system/sw}/share")
	for dir in "${dirs[@]}"; do
		[[ -n "$dir" && -e "${dir%/}/${rel}" ]] || continue
		printf '%s\n' "${dir%/}/${rel}"
		return 0
	done
	printf '%s\n' "${R}/usr/share/${rel}"
}

# Upstream names a user must never be shown. Word match (see deny_hits), so
# "arch" alone is not here: it is a word in ordinary text ("search" is not, but
# "x86_64 arch" is). "arch linux" and "archlinux" carry the brand.
BRANDING_DENYLIST=(
	ubuntu debian fedora centos almalinux "alma linux" kitten rocky rhel
	"red hat" redhat opensuse suse gentoo "arch linux" archlinux elementary
	bluefin aurora bazzite "universal blue" ublue
)

# The denylisted names found in $1, space separated; empty when clean.
# Lower-cased and split on every non-alphanumeric character, so
# "almalinux.org", "fedora-logo-icon" and "AlmaLinux Kitten" all match.
deny_hits() {
	local text name hits=()
	text=" $(printf '%s' "${1,,}" | tr -c 'a-z0-9' ' ' | tr -s ' ') "
	for name in "${BRANDING_DENYLIST[@]}"; do
		[[ "$text" == *" ${name} "* ]] && hits+=("$name")
	done
	printf '%s' "${hits[*]}"
}

# docs/BRANDING.md: "A variant is TunaOS first. It also shows the distro it is
# built on." 90-image-info.sh writes that attribution into /etc/issue as
# "<variant> - built on <base>"; it is the one place an upstream name belongs.
strip_attribution() {
	sed -E 's/[[:space:]]*-?[[:space:]]*[Bb]uilt on .*$//'
}

# ------------------------------------------------------------------ report --

declare -ga BRANDING_CHECK_IDS=()
declare -gA BRANDING_CHECK_STATUS=() BRANDING_CHECK_DETAIL=()

# Checks whose failure is reported as `warn` and does not fail the verdict,
# each until the fix it waits on has merged. Name each id with that fix and
# remove it the day the fix lands; an advisory check nobody retires is a dead
# gate. Empty: initramfs.identity blocks since tunaOS#4880 named the
# initramfs after the variant on every base path.
BRANDING_ADVISORY_IDS=()

# record <id> <pass|fail|skip> <detail>
record() {
	local id="$1" status="$2" detail="${3:-}" advisory
	if [[ "$status" == fail ]]; then
		for advisory in "${BRANDING_ADVISORY_IDS[@]}"; do
			[[ "$id" == "$advisory" ]] && status=warn
		done
	fi
	BRANDING_CHECK_IDS+=("$id")
	BRANDING_CHECK_STATUS[$id]="$status"
	# One serial line carries the whole report; bound each detail.
	BRANDING_CHECK_DETAIL[$id]="${detail:0:400}"
	case "$status" in
	pass) echo "  ok: [${id}] ${detail}" ;;
	skip) echo "  skip: [${id}] ${detail}" ;;
	warn) echo "  WARN (advisory): [${id}] ${detail}" >&2 ;;
	*) echo "  FAIL: [${id}] ${detail}" >&2 ;;
	esac
}

json_str() {
	local s="$1"
	s="${s//\\/\\\\}"
	s="${s//\"/\\\"}"
	s="$(printf '%s' "$s" | tr '\n\t\r' '   ' | tr -d '\000-\037')"
	printf '"%s"' "$s"
}

# ------------------------------------------------------------- os-release --

osr_get() { # <file> <key>
	[[ -r "$1" ]] || return 0
	sed -n "s/^${2}=//p" "$1" 2>/dev/null | head -1 | sed -E 's/^"(.*)"$/\1/; s/^'"'"'(.*)'"'"'$/\1/'
}

# Keys a user or a desktop shows. ID, ID_LIKE, VERSION_ID, PLATFORM_ID and
# CPE-style fields name the base on purpose: package tooling reads them.
BRANDING_VISIBLE_KEYS=(NAME PRETTY_NAME VARIANT VARIANT_ID VERSION_CODENAME
	DEFAULT_HOSTNAME LOGO HOME_URL DOCUMENTATION_URL SUPPORT_URL BUG_REPORT_URL)

# The publish name 90-image-info.sh wrote, e.g. "bonito" for bonito-rawhide.
expected_image_name() {
	sed -n 's/^[[:space:]]*"image-name":[[:space:]]*"\([^"]*\)".*/\1/p' \
		"${R}/usr/share/ublue-os/image-info.json" 2>/dev/null | head -1
}

check_os_release() {
	local etc="${R}/etc/os-release" usr="${R}/usr/lib/os-release" key a b diffs="" hits="" file
	if [[ ! -r "$usr" && ! -r "$etc" ]]; then
		record os-release.agree fail "no readable /etc/os-release or /usr/lib/os-release"
		record os-release.name fail "no os-release"
		record os-release.denylist fail "no os-release"
		return
	fi
	# Both exist on bases that ship a real /etc/os-release (marlin, filesystem
	# 2025.10.12): readers that open /etc first then show the upstream name.
	if [[ -L "$etc" && "$(readlink -f "$etc")" == "$(readlink -f "$usr")" ]]; then
		record os-release.agree pass "/etc/os-release -> /usr/lib/os-release"
	elif [[ ! -e "$etc" ]]; then
		record os-release.agree pass "/etc/os-release absent; readers fall back to /usr/lib/os-release"
	elif [[ ! -r "$usr" ]]; then
		record os-release.agree fail "/usr/lib/os-release missing while /etc/os-release exists"
	else
		for key in "${BRANDING_VISIBLE_KEYS[@]}"; do
			a="$(osr_get "$etc" "$key")"
			b="$(osr_get "$usr" "$key")"
			[[ "$a" == "$b" ]] || diffs+="${key}: /etc='${a}' /usr/lib='${b}'; "
		done
		if [[ -n "$diffs" ]]; then
			record os-release.agree fail "${diffs%; }"
		else
			record os-release.agree pass "user-visible keys identical in /etc and /usr/lib"
		fi
	fi

	file="$etc"
	[[ -r "$file" ]] || file="$usr"
	local name pretty image want
	name="$(osr_get "$file" NAME)"
	pretty="$(osr_get "$file" PRETTY_NAME)"
	image="$(expected_image_name)"
	if [[ -z "$image" ]]; then
		record os-release.name fail "no image-name in /usr/share/ublue-os/image-info.json to compare NAME/PRETTY_NAME with"
	else
		want="${image^}"
		if [[ "$name" == "$want" && "$pretty" == "$want" ]]; then
			record os-release.name pass "NAME=PRETTY_NAME=${want}"
		else
			record os-release.name fail "NAME='${name}' PRETTY_NAME='${pretty}', want '${want}' (image-name ${image})"
		fi
	fi

	for file in "$etc" "$usr"; do
		[[ -r "$file" ]] || continue
		for key in "${BRANDING_VISIBLE_KEYS[@]}"; do
			a="$(osr_get "$file" "$key")"
			b="$(deny_hits "$a")"
			[[ -z "$b" ]] || hits+="${file#"$R"}:${key}='${a}' (${b}); "
		done
	done
	if [[ -n "$hits" ]]; then
		record os-release.denylist fail "${hits%; }"
	else
		record os-release.denylist pass "no upstream name in ${BRANDING_VISIBLE_KEYS[*]}"
	fi
}

# --------------------------------------------------------------- hostname --

# The initramfs carries its own os-release (usr/lib/initrd-release), and
# systemd in the initrd names the host from it before the root is mounted:
# the console said "fedora" through early boot on bonito (t68).
initrd_default_hostname() {
	local kver img
	kver="${TUNAOS_BRANDING_KVER:-$(uname -r)}"
	img="${R}/usr/lib/modules/${kver}/initramfs.img"
	[[ -r "$img" ]] && command -v lsinitrd >/dev/null 2>&1 || return 0
	lsinitrd -f usr/lib/initrd-release "$img" 2>/dev/null | sed -n 's/^DEFAULT_HOSTNAME=//p' | tr -d "\"'" | head -1
}

# hostnamed's HostnameSource: static (/etc/hostname), transient (set at run
# time, by NetworkManager from DHCP or reverse DNS) or default (os-release
# DEFAULT_HOSTNAME). Empty when hostnamed cannot be asked.
hostname_source() {
	busctl get-property org.freedesktop.hostname1 /org/freedesktop/hostname1 \
		org.freedesktop.hostname1 HostnameSource 2>/dev/null | sed -n 's/^s "\(.*\)"$/\1/p'
}

check_hostname() {
	local now static default hits initrd file="${R}/etc/os-release"
	[[ -r "$file" ]] || file="${R}/usr/lib/os-release"
	default="$(osr_get "$file" DEFAULT_HOSTNAME)"
	now="$(cat "${R}/proc/sys/kernel/hostname" 2>/dev/null || true)"
	static="$(sed -e 's/#.*//' -e '/^[[:space:]]*$/d' "${R}/etc/hostname" 2>/dev/null | head -1 | tr -d '[:space:]')"
	hits="$(deny_hits "$now")"
	initrd="$(initrd_default_hostname)"
	if [[ -n "$initrd" && "$initrd" != "$default" ]]; then
		record hostname fail "initramfs initrd-release DEFAULT_HOSTNAME='${initrd}' differs from os-release '${default}' (early boot names the host '${initrd}')"
	elif [[ -n "$hits" ]]; then
		record hostname fail "hostname '${now}' names upstream (${hits}); DEFAULT_HOSTNAME=${default:-unset} /etc/hostname=${static:-unset}"
	elif [[ -z "$now" || "$now" == localhost || "$now" == localhost.localdomain || "$now" == "(none)" ]]; then
		record hostname fail "hostname '${now}' is a fallback, not DEFAULT_HOSTNAME=${default:-unset} or an installer-set /etc/hostname"
	elif [[ -n "$default" && "$now" == "$default" ]]; then
		record hostname pass "hostname=${now} (DEFAULT_HOSTNAME)"
	elif [[ -n "$static" && "$now" == "$static" ]]; then
		record hostname pass "hostname=${now} (installer-set /etc/hostname)"
	elif [[ -z "$static" && "$(hostname_source)" == transient ]]; then
		# No installer ran (the Gate boots the image's qcow2), so NetworkManager
		# named the host from the network: bonito:kde became
		# ip-10-0-2-15.us-west-2.compute.internal from the runner's reverse DNS.
		# Images with system_files' NetworkManager hostname-mode=none (#5397)
		# do not take this branch; images built before it still can.
		record hostname pass "hostname=${now} (transient, set from the network; DEFAULT_HOSTNAME=${default:-unset}, no /etc/hostname)"
	else
		record hostname fail "hostname '${now}' is neither DEFAULT_HOSTNAME=${default:-unset} nor /etc/hostname=${static:-unset}"
	fi
}

# systemd in the initramfs greets the console with the initrd's own
# os-release: yellowfin:xfce's initramfs says
#   PRETTY_NAME="AlmaLinux Kitten 10 (Lion Cub) dracut-107-11.el10 (Initramfs)"
# so early boot prints "Welcome to AlmaLinux Kitten 10 ..." under a variant's
# splash, and in full on a console without one.
check_initramfs_identity() {
	local kver img rel hits="" key value
	kver="${TUNAOS_BRANDING_KVER:-$(uname -r)}"
	img="${R}/usr/lib/modules/${kver}/initramfs.img"
	if [[ ! -r "$img" ]]; then
		record initramfs.identity fail "no initramfs at /usr/lib/modules/${kver}/initramfs.img"
		return
	fi
	if ! command -v lsinitrd >/dev/null 2>&1; then
		record initramfs.identity skip "lsinitrd is not installed to read usr/lib/initrd-release"
		return
	fi
	rel="$(lsinitrd -f usr/lib/initrd-release "$img" 2>/dev/null || true)"
	if [[ -z "$rel" ]]; then
		record initramfs.identity skip "the initramfs has no usr/lib/initrd-release"
		return
	fi
	for key in NAME PRETTY_NAME DEFAULT_HOSTNAME; do
		value="$(sed -n "s/^${key}=//p" <<<"$rel" | head -1 | tr -d "\"'")"
		[[ -z "$(deny_hits "$value")" ]] || hits+="${key}='${value}'; "
	done
	if [[ -n "$hits" ]]; then
		record initramfs.identity fail "initrd-release names upstream: ${hits%; }"
	else
		record initramfs.identity pass "initrd-release names no upstream"
	fi
}

# ------------------------------------------------------------ boot entries --

# Composefs bootc on systemd-boot keeps its Type #1 entries on an ESP that the
# running system does not mount: the Gate's grouper:tuna boot had none under
# /boot, /boot/efi or /efi (run 44910904203). esp_mounts mounts every ESP
# read-only and prints the mount points; esp_release undoes one. A fixture
# root never touches the host's disks.
esp_mounts() {
	[[ -z "$R" ]] || return 0
	local dev mnt
	while read -r dev; do
		mnt="$(mktemp -d)" || continue
		if mount -o ro "$dev" "$mnt" 2>/dev/null; then
			echo "$mnt"
		else
			rmdir "$mnt"
		fi
	done < <(lsblk -nrpo PATH,PARTTYPE 2>/dev/null | awk 'tolower($2) == "c12a7328-f81f-11d2-ba4b-00a0c93ec93b" { print $1 }')
}

esp_release() {
	umount "$1" 2>/dev/null
	rmdir "$1" 2>/dev/null || true
}

# dracut live media, or tacklebox live media (Escape Hatch USB sticks boot with
# root=tbox:CDLABEL=... tacklebox.live.squashimg=...; escape-hatch#1050).
is_live_boot() {
	grep -qE '(^| )(rd\.live\.image|root=live:|root=tbox:|tacklebox\.live\.)' "${R}/proc/cmdline" 2>/dev/null
}

check_boot_bls() {
	local pretty dir f title found=0 uki=0 bad="" good="" esp rollback="" file="${R}/etc/os-release"
	local -a dirs=() esps=()
	[[ -r "$file" ]] || file="${R}/usr/lib/os-release"
	pretty="$(osr_get "$file" PRETTY_NAME)"
	for dir in /boot /boot/efi /efi; do
		[[ -d "${R}${dir}/loader/entries" ]] && dirs+=("${R}${dir}")
		compgen -G "${R}${dir}/EFI/Linux/*.efi" >/dev/null && uki=1
	done
	if [[ "${#dirs[@]}" -eq 0 ]]; then
		mapfile -t esps < <(esp_mounts)
		for esp in "${esps[@]}"; do
			[[ -d "${esp}/loader/entries" ]] && dirs+=("$esp")
			compgen -G "${esp}/EFI/Linux/*.efi" >/dev/null && uki=1
		done
	fi
	for dir in "${dirs[@]}"; do
		for f in "${dir}/loader/entries"/*.conf; do
			[[ -f "$f" ]] || continue
			# The way back after a switch from Fedora or Ubuntu: bootc-rebase
			# (tuna-os/media-writer) writes this one entry for the OLD system,
			# so it names that system ("Previous system (Fedora Linux 43)") on
			# purpose. Only this exact file name is exempt.
			if [[ "${f##*/}" == bootc-migrate-rollback.conf ]]; then
				rollback="${f#"$R"}"
				BRANDING_ROLLBACK_ENTRY="$rollback"
				continue
			fi
			title="$(sed -n 's/^title[[:space:]]\+//p' "$f" | head -1)"
			found=$((found + 1))
			if [[ -n "$pretty" && "$title" == "$pretty"* && -z "$(deny_hits "$title")" ]]; then
				good+="'${title}' "
			else
				bad+="${f#"$R"}: '${title}'; "
			fi
		done
	done
	for esp in "${esps[@]}"; do
		esp_release "$esp"
	done
	if [[ "$found" -eq 0 ]]; then
		if [[ "$uki" -eq 1 ]]; then
			record boot.bls skip "no BLS entries; type-2 UKI entries take their title from the UKI's embedded os-release"
		elif is_live_boot; then
			record boot.bls skip "live media boots without boot loader entries"
		else
			record boot.bls fail "no boot loader entries under /boot, /boot/efi, /efi or an unmounted ESP"
		fi
	elif [[ -n "$bad" ]]; then
		record boot.bls fail "titles not starting with PRETTY_NAME '${pretty}': ${bad%; }"
	else
		record boot.bls pass "${found} entr$([[ "$found" -eq 1 ]] && echo y || echo ies): ${good% }${rollback:+ (not checked: ${rollback}, the Previous system entry of a migration)}"
	fi
}

# Boot#### entries straight from efivarfs, for images without efibootmgr, as
# "<BootNNNN>\t<label>\t<loader path>". Layout (UEFI 2.10 §3.1.3): 4 bytes
# efivarfs attributes, then EFI_LOAD_OPTION: UINT32 Attributes, UINT16
# FilePathListLength, CHAR16 Description[] NUL-terminated, then the device
# path, whose MEDIA_FILEPATH node holds the loader path as CHAR16 too.
efivar_entries() {
	local v num
	for v in "${R}"/sys/firmware/efi/efivars/Boot[0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f]-8be4df61-93ca-11d2-aa0d-00e098032b8c; do
		[[ -r "$v" ]] || continue
		num="${v##*/Boot}"
		num="${num%%-*}"
		printf 'Boot%s\t' "$num"
		od -An -v -tu1 -j10 "$v" 2>/dev/null | tr -s ' \n' '\n\n' | awk '
			NF == 0 { next }
			{ b[n++] = $1 }
			END {
				for (i = 0; i + 1 < n; i += 2) {
					if (b[i] == 0 && b[i + 1] == 0) break
					if (b[i + 1] == 0 && b[i] >= 32 && b[i] < 127) printf "%c", b[i]; else printf "?"
				}
				printf "\t"
				for (i += 2; i + 1 < n; i += 2) {
					if (b[i + 1] == 0 && b[i] >= 32 && b[i] < 127) printf "%c", b[i]; else printf "|"
				}
				printf "\n"
			}'
	done
}

# The same three columns from efibootmgr -v. efibootmgr 18 separates label
# and device path with a tab; older releases with spaces before the path.
efibootmgr_entries() {
	efibootmgr -v 2>/dev/null | sed -n 's/^\(Boot[0-9A-Fa-f]\{4\}\)\*\{0,1\} \(.*\)$/\1\t\2/p' | while IFS=$'\t' read -r num rest; do
		local label path
		if [[ "$rest" == *$'\t'* ]]; then
			label="${rest%%$'\t'*}"
			path="${rest#*$'\t'}"
		else
			label="$(sed -E 's/[[:space:]]+(HD|PciRoot|VenHw|FvVol|Fv|MAC|BBS|VenMsg)\(.*$//' <<<"$rest")"
			path="${rest#"$label"}"
		fi
		printf '%s\t%s\t%s\n' "$num" "$label" "$path"
	done
}

# True when the system was installed from an older image than the booted one.
# bootc writes .bootc-aleph.json once, at the installation. False when either
# time is unknown, so the check stays strict.
installed_from_older_image() {
	local installed booted
	installed="$(jq -r '.timestamp // empty' "${R}/sysroot/.bootc-aleph.json" 2>/dev/null)"
	booted="$(bootc status --json 2>/dev/null | jq -r '.status.booted.image.timestamp // empty' 2>/dev/null)"
	# Both are RFC 3339 in UTC; compare to the second.
	[[ -n "$installed" && -n "$booted" && "${installed:0:19}" < "${booted:0:19}" ]]
}

check_boot_efi() {
	local entries num label path hits bad="" shims="" stale="" named=0 n=0 name file="${R}/etc/os-release"
	[[ -r "$file" ]] || file="${R}/usr/lib/os-release"
	name="$(osr_get "$file" NAME)"
	if [[ ! -d "${R}/sys/firmware/efi" ]]; then
		record boot.efi skip "not booted through UEFI"
		return
	fi
	if command -v efibootmgr >/dev/null 2>&1 && [[ -z "$R" ]]; then
		entries="$(efibootmgr_entries)"
	else
		entries="$(efivar_entries)"
	fi
	while IFS=$'\t' read -r num label path; do
		[[ -n "$num" ]] || continue
		n=$((n + 1))
		# The entry bootupd/shim's fallback creates for the installed system
		# (\EFI\<vendor>\shim*.efi) carries the system's name. Composefs /
		# systemd-boot bases create none.
		if grep -qiE '\\EFI\\[^\\|]+\\shim[^\\|)]*\.efi' <<<"$path"; then
			shims+="${num}='${label}' "
			if [[ -n "$name" && "$label" == "$name" ]]; then
				named=1
				hits="$(deny_hits "$label")"
				[[ -z "$hits" ]] || bad+="${num} '${label}' (${hits}); "
			else
				stale+="${num} '${label}' loads $(grep -oiE '\\EFI\\[^\\|]+\\shim[^\\|)]*\.efi' <<<"$path" | head -1) but is not labelled NAME '${name}'; "
			fi
		else
			hits="$(deny_hits "$label")"
			[[ -z "$hits" ]] || bad+="${num} '${label}' (${hits}); "
		fi
	done <<<"$entries"
	# A shim entry with another name is a branding fault of this image, except
	# where the image did not write it (tunaOS#5972):
	#   - a move from another system keeps that system's entry until the user
	#     commits, next to one with this system's name;
	#   - bootupd writes the entry at the installation and never renames it, so
	#     an upgraded system keeps the name that its first image wrote.
	local kept=""
	if [[ -n "$stale" && "$named" -eq 1 && -n "${BRANDING_ROLLBACK_ENTRY:-}" ]]; then
		kept="$stale"
		stale=""
	fi
	if [[ -z "$bad" && -n "$stale" ]] && installed_from_older_image; then
		record boot.efi skip "installed from an older image, which wrote: ${stale%; }"
		return
	fi
	bad+="$stale"
	if [[ "$n" -eq 0 ]]; then
		record boot.efi fail "UEFI boot but no Boot#### entry readable (efibootmgr/efivarfs)"
	elif [[ -n "$bad" ]]; then
		record boot.efi fail "firmware boot entries: ${bad%; }"
	else
		record boot.efi pass "${n} firmware boot entries, none names upstream; shim entries: ${shims:-none}${kept:+(not checked, a migration can still go back: ${kept%; })}"
	fi
}

# ---------------------------------------------------------------- splash --

expected_plymouth_theme() {
	local variant theme="" tsv
	tsv="$(tunaos_share tunaos/branding/variant-identity.tsv)"
	# install-branding-contract.sh installs the generated table; without it the
	# project default would be a wrong expectation for every variant with its
	# own theme (yellowfin: tropical-fish), so report nothing rather than guess.
	[[ -r "$tsv" ]] || return 0
	variant="$(sed -n "s/^TUNAOS_VARIANT=//p" "$(tunaos_share tunaos/identity.env)" 2>/dev/null | tr -d "'\"" | head -1)"
	[[ -n "$variant" ]] || return 0
	theme="$(awk -F'\t' -v id="$variant" '!/^#/ && $1 == id { print $6; exit }' "$tsv")"
	if [[ -z "$theme" ]]; then
		theme="$(sed -n 's/^TUNAOS_PLYMOUTH_THEME=//p' "$(tunaos_share tunaos/identity-config.env)" 2>/dev/null | tr -d "'\"" | head -1)"
	fi
	printf '%s' "$theme"
}

check_initramfs_plymouth() {
	local theme kver img listing
	theme="$(expected_plymouth_theme)"
	if [[ -z "$theme" ]]; then
		record initramfs.plymouth fail "no expected theme: /usr/share/tunaos/branding/variant-identity.tsv or identity.env TUNAOS_VARIANT missing"
		return
	fi
	if ! compgen -G "${R}/usr/*bin/plymouthd" >/dev/null && ! compgen -G "${R}/usr/libexec/plymouth/plymouthd*" >/dev/null; then
		record initramfs.plymouth skip "plymouth is not installed; no splash to brand (want theme ${theme})"
		return
	fi
	local configured
	configured="$(sed -n 's/^[[:space:]]*Theme[[:space:]]*=[[:space:]]*//p' "${R}/etc/plymouth/plymouthd.conf" 2>/dev/null | tail -1)"
	if [[ "$configured" != "$theme" ]]; then
		record initramfs.plymouth fail "/etc/plymouth/plymouthd.conf Theme='${configured}', want '${theme}' (branding.plymouth)"
		return
	fi
	kver="${TUNAOS_BRANDING_KVER:-$(uname -r)}"
	# The booted initramfs: bootc/ostree copy /usr/lib/modules/<kver>/initramfs.img
	# of the booted deployment to /boot byte for byte, and this root IS that
	# deployment.
	img="${R}/usr/lib/modules/${kver}/initramfs.img"
	if [[ ! -r "$img" ]]; then
		record initramfs.plymouth fail "no initramfs at /usr/lib/modules/${kver}/initramfs.img"
		return
	fi
	if command -v lsinitrd >/dev/null 2>&1; then
		listing="$(lsinitrd "$img" 2>/dev/null || true)"
	elif command -v lsinitramfs >/dev/null 2>&1; then
		listing="$(lsinitramfs "$img" 2>/dev/null || true)"
	else
		record initramfs.plymouth skip "neither lsinitrd nor lsinitramfs is installed to list ${img#"$R"}"
		return
	fi
	if grep -qF "share/plymouth/themes/${theme}/${theme}.plymouth" <<<"$listing"; then
		record initramfs.plymouth pass "booted initramfs (kernel ${kver}) carries themes/${theme}/${theme}.plymouth"
	else
		local present
		present="$(grep -oE 'share/plymouth/themes/[^/]+/' <<<"$listing" | sort -u | sed 's#share/plymouth/themes/##; s#/$##' | tr '\n' ' ')"
		record initramfs.plymouth fail "booted initramfs lacks themes/${theme}; themes present: ${present:-none}"
	fi
}

# --------------------------------------------------------------- flatpak --

check_flatpak_remotes() {
	local got want url expected_file missing fedora
	expected_file="$(tunaos_share tunaos/flatpak-remotes.expected)"
	if ! command -v flatpak >/dev/null 2>&1; then
		record flatpak.remotes skip "flatpak is not installed"
		return
	fi
	# Every configured remote must be there, at its URL. More remotes are the
	# user's own: an upgrade or a move keeps them (escape-hatch ADR 0002).
	# --show-disabled: flatpak-add-fedora-repos.service adds fedora-testing
	# disabled, which is still a configured upstream remote.
	got="$(flatpak remotes --system --show-disabled --columns=name,url 2>/dev/null | awk 'NF { u = $2; sub(/\/$/, "", u); print $1 "\t" u }' | sort -u)"
	# A Fedora remote fails even when it is an extra one.
	fedora="$(awk -F'\t' 'tolower($1) ~ /^fedora/ || tolower($2) ~ /fedoraproject\.org/ { print $1 }' <<<"$got" | tr '\n' ' ')"
	if [[ -r "$expected_file" ]]; then
		want="$(awk -F'\t' 'NF { u = $2; sub(/\/$/, "", u); print $1 "\t" u }' "$expected_file" | sort -u)"
	else
		# Fallback for images that predate flatpak-remotes.expected: the names
		# tuna-flatpak-remote.sh registers (flathub always; tuna-os when
		# tunaos.toml [flatpak_preinstall] remote_url is set).
		url="$(sed -n 's/^TUNAOS_FLATPAK_REMOTE_URL=//p' "$(tunaos_share tunaos/identity-config.env)" 2>/dev/null | tr -d "'\"")"
		want="$(printf 'flathub\n%s' "${url:+tuna-os}" | sed '/^$/d' | sort -u)"
		got="$(cut -f1 <<<"$got" | sort -u)"
	fi
	missing="$(comm -13 <(printf '%s\n' "$got") <(printf '%s\n' "$want"))"
	if [[ -z "$missing" && -z "$fedora" ]]; then
		record flatpak.remotes pass "system remotes: $(cut -f1 <<<"$got" | tr '\n' ' ')"
	else
		record flatpak.remotes fail "system remotes [$(tr '\n\t' '; ' <<<"$got")]: missing [$(tr '\n\t' '; ' <<<"$missing")], Fedora [${fedora% }]"
	fi
}

# ------------------------------------------------------ installer catalog --

# The TunaOS-branded installer's default list shows this project's images
# only: Bonito's installer listed "Aurora > Aurora DX > Fedora 43"
# (ghcr.io/ublue-os/aurora-dx:43, t68 walkthrough-niri.json:689-803). Other
# projects stay reachable through a custom image reference, not the catalog.
check_installer_catalog() {
	local catalog="${R}/etc/bootc-installer/images.json" recipe="${R}/etc/bootc-installer/recipe.json"
	local own ns ref bad="" n=0 found_own=0
	if [[ ! -r "$catalog" ]]; then
		record installer.catalog skip "no /etc/bootc-installer/images.json on this system"
		return
	fi
	own="$(grep -o '"imgref":[[:space:]]*"[^"]*"' "$recipe" 2>/dev/null | head -1 | sed 's/.*"\([^"]*\)"$/\1/')"
	if [[ -z "$own" ]]; then
		record installer.catalog fail "images.json present but recipe.json names no imgref to compare with"
		return
	fi
	ns="${own%/*}/"
	while IFS= read -r ref; do
		n=$((n + 1))
		[[ "$ref" == "$own" ]] && found_own=1
		[[ "$ref" == "$ns"* ]] || bad+="${ref} "
	done < <(grep -o '"imgref":[[:space:]]*"[^"]*"' "$catalog" | sed 's/.*"\([^"]*\)"$/\1/')
	if [[ -n "$bad" ]]; then
		record installer.catalog fail "catalog lists images outside ${ns}: ${bad% }"
	elif [[ "$found_own" -ne 1 ]]; then
		record installer.catalog fail "catalog (${n} images) does not list this image ${own}"
	else
		record installer.catalog pass "${n} catalog image(s), all under ${ns}"
	fi
}

# ------------------------------------------------------- fastfetch, issue --

check_fastfetch() {
	local pretty out shell_out os hits project file="${R}/etc/os-release" tmp
	[[ -r "$file" ]] || file="${R}/usr/lib/os-release"
	pretty="$(osr_get "$file" PRETTY_NAME)"
	project="$(sed -n 's/^TUNAOS_PROJECT_NAME=//p' "$(tunaos_share tunaos/identity-config.env)" 2>/dev/null | tr -d "'\"" | head -1)"
	if ! command -v fastfetch >/dev/null 2>&1; then
		record fastfetch skip "fastfetch is not installed"
		record motd skip "fastfetch is not installed; no interactive-shell readback"
		return
	fi
	# What a user typing `fastfetch` gets: an interactive login shell, so the
	# profile.d aliases apply. ublue-fastfetch.sh aliases it to Bluefin's
	# config; only zz-tunaos-fastfetch.sh sorting later keeps ours, and a
	# non-interactive shell expands no aliases and hides exactly that. A fresh
	# HOME stands for a new account. The markers separate fastfetch's output
	# from the login banner, which is judged on its own (motd).
	tmp="$(mktemp -d)"
	shell_out="$(cd "$tmp" && env -i PATH="$PATH" TERM=dumb HOME="$tmp" USER=root LOGNAME=root \
		XDG_CONFIG_HOME="$tmp/.config" XDG_CACHE_HOME="$tmp/.cache" \
		timeout 60 bash -lic 'echo __TUNAOS_FF_BEGIN__; fastfetch --pipe -l none; echo __TUNAOS_FF_END__' 2>/dev/null </dev/null || true)"
	rm -rf -- "$tmp"
	out="$(sed -n '/^__TUNAOS_FF_BEGIN__$/,/^__TUNAOS_FF_END__$/p' <<<"$shell_out" | sed '1d;$d')"
	# The OS module's line: keyed "system" by 90-image-info.sh's config
	# ("system    Yellowfin  ·  part of TunaOS, built on AlmaLinux Kitten"),
	# "OS:" by fastfetch's own default. The attribution is allowed.
	os="$(grep -m1 -E '^[[:space:]]*(OS|system)([[:space:]]|:)' <<<"$out" || true)"
	# The OS line takes the whole denylist. The rest of the output describes
	# the machine ("host KubeVirt (RHEL-9.8.0 PC ...)" on a hypervisor), so it
	# is judged only for the projects whose config could have loaded instead.
	# The `image` line is the booted image's reference, chosen by whoever
	# installed it: escape-hatch installs albacore:gnome as
	# localhost/e2e-bluefin-ssh, which failed this check (#6435).
	hits="$(deny_hits "$(strip_attribution <<<"$os")")"
	local other
	other="$(deny_hits "$(grep -vE '^[[:space:]]*image([[:space:]]|:)' <<<"$out")")"
	other="$(tr ' ' '\n' <<<"$other" | grep -xE 'bluefin|aurora|bazzite|universal|blue|ublue' | tr '\n' ' ')"
	hits="${hits}${other:+ ${other}}"
	hits="${hits# }"
	if [[ -z "$out" ]]; then
		record fastfetch fail "fastfetch --pipe -l none in an interactive login shell printed nothing"
	elif [[ -n "$pretty" && "$out" != *"$pretty"* ]]; then
		record fastfetch fail "fastfetch output does not name '${pretty}' (OS line: '${os}')"
	elif [[ -n "$project" && "$os" != *"part of ${project}"* ]]; then
		record fastfetch fail "fastfetch OS line lacks 'part of ${project}' (the variant's config did not load): '${os}'"
	elif [[ -n "$hits" ]]; then
		record fastfetch fail "fastfetch output names upstream (${hits}): '${os}'"
	else
		record fastfetch pass "OS line: ${os}"
	fi
	# Whatever an interactive login prints besides fastfetch: ublue's umotd
	# banner links projectbluefin.io and offers "ujust bluefin-cli".
	local banner
	banner="$(sed '/^__TUNAOS_FF_BEGIN__$/,/^__TUNAOS_FF_END__$/d' <<<"$shell_out" | sed -E 's/\x1b\[[0-9;]*[A-Za-z]//g')"
	hits="$(deny_hits "$(strip_attribution <<<"$banner")")"
	if [[ -n "$hits" ]]; then
		record motd fail "interactive login banner names upstream (${hits}): $(grep -m3 -iE "$(sed 's/ /|/g' <<<"$hits")" <<<"$banner" | tr '\n' ' ')"
	else
		record motd pass "interactive login banner names no upstream project"
	fi
}

check_issue() {
	local pretty issue body hits="" f file="${R}/etc/os-release"
	[[ -r "$file" ]] || file="${R}/usr/lib/os-release"
	pretty="$(osr_get "$file" PRETTY_NAME)"
	issue="${R}/etc/issue"
	if [[ ! -r "$issue" ]]; then
		record issue fail "/etc/issue is missing; agetty shows its compiled default"
		return
	fi
	# agetty expands \S{PRETTY_NAME} (and bare \S) from os-release itself.
	if ! grep -qF -- "$pretty" "$issue" && ! grep -qE '\\S(\{PRETTY_NAME\})?' "$issue"; then
		record issue fail "/etc/issue names neither '${pretty}' nor \\S{PRETTY_NAME}"
		return
	fi
	for f in "$issue" "${R}"/etc/issue.d/*.issue "${R}"/run/issue.d/*.issue; do
		[[ -r "$f" ]] || continue
		body="$(sed -E 's/\x1b\[[0-9;]*m//g; s/\\[a-zA-Z](\{[^}]*\})?//g' "$f" | strip_attribution)"
		f="$(deny_hits "$body")"
		[[ -z "$f" ]] || hits+="${f} "
	done
	if [[ -n "$hits" ]]; then
		record issue fail "login banner names upstream outside the 'built on' attribution: ${hits% }"
	else
		record issue pass "/etc/issue names the variant"
	fi
}

# ---------------------------------------------------- applied look, users --

# Accounts a person logs into: uid 1000-59999 with an existing home.
human_users() {
	local passwd
	if [[ -n "$R" ]]; then passwd="$(cat "${R}/etc/passwd" 2>/dev/null)"; else passwd="$(getent passwd)"; fi
	awk -F: '$3 >= 1000 && $3 < 60000 && $7 !~ /(nologin|false)$/ { print $1 ":" $6 }' <<<"$passwd" |
		while IFS=: read -r u h; do [[ -d "${R}${h}" ]] && printf '%s:%s\n' "$u" "$h"; done
}

# What a wallpaper path is: the variant's, another system-shipped one
# (TunaOS ships only the variant's, docs/BRANDING.md "Wallpapers", so any
# other system path is an upstream leftover), or the user's own file.
wallpaper_class() {
	local p="${1#\'}"
	p="${p%\'}"
	p="${p#file://}"
	case "$p" in
	"") echo default ;;
	/usr/share/backgrounds/tunaos/* | /usr/share/wallpapers/TunaOS*) echo variant ;;
	/usr/share/* | /usr/lib/* | /usr/local/share/* | /opt/*) echo system-other ;;
	*) echo user ;;
	esac
}

user_dconf_read() { # <home> <key>
	local h="$1" key="$2" tmp out
	tmp="$(mktemp -d)"
	chmod 0700 "$tmp"
	out="$(HOME="${R}${h}" XDG_CONFIG_HOME="${R}${h}/.config" XDG_RUNTIME_DIR="$tmp" \
		DCONF_PROFILE="${DCONF_PROFILE:-user}" dconf read "$key" 2>/dev/null || true)"
	rm -rf -- "$tmp"
	printf '%s' "$out"
}

check_user_look() {
	local desktop="$1" users u h v cls per="" bad="" n=0 f
	case "$desktop" in
	gnome | pantheon | kde | cosmic | xfce) ;;
	*) return 0 ;;
	esac
	users="$(human_users)"
	if [[ -z "$users" ]]; then
		record "desktop.${desktop}.user" skip "no human account yet; the system default (desktop.${desktop}) is what a new user gets"
		return
	fi
	while IFS=: read -r u h; do
		n=$((n + 1))
		v=""
		case "$desktop" in
		gnome | pantheon)
			if command -v dconf >/dev/null 2>&1; then
				v="$(user_dconf_read "$h" /org/gnome/desktop/background/picture-uri)"
			fi
			;;
		kde)
			local laf=""
			if command -v kreadconfig6 >/dev/null 2>&1; then
				laf="$(HOME="${R}${h}" XDG_CONFIG_HOME="${R}${h}/.config" kreadconfig6 --group KDE --key LookAndFeelPackage 2>/dev/null || true)"
			fi
			if [[ -n "$laf" && "$laf" != org.tunaos.* ]]; then
				bad+="${u}: LookAndFeelPackage=${laf}; "
			fi
			f="${R}${h}/.config/plasma-org.kde.plasma.desktop-appletsrc"
			[[ -r "$f" ]] && v="$(sed -n 's/^Image=//p' "$f" | grep -v '^$' | head -1)"
			;;
		cosmic)
			f="${R}${h}/.config/cosmic/com.system76.CosmicBackground/v1/all"
			[[ -r "$f" ]] && v="$(sed -n 's/.*source:[[:space:]]*Path("\([^"]*\)").*/\1/p' "$f" | head -1)"
			;;
		xfce)
			f="${R}${h}/.config/xfce4/xfconf/xfce-perchannel-xml/xfce4-desktop.xml"
			if [[ -r "$f" ]]; then
				local img
				while IFS= read -r img; do
					[[ "$(wallpaper_class "$img")" == system-other ]] && bad+="${u}: xfdesktop last-image=${img}; "
				done < <(grep -o 'name="last-image" type="string" value="[^"]*"' "$f" | sed 's/.*value="\([^"]*\)"/\1/')
				v="$(grep -o 'name="last-image" type="string" value="[^"]*"' "$f" | sed 's/.*value="\([^"]*\)"/\1/' | head -1)"
			fi
			;;
		esac
		cls="$(wallpaper_class "$v")"
		per+="${u}=${cls}${v:+(${v})} "
		[[ "$cls" != system-other || "$desktop" == xfce ]] || bad+="${u}: wallpaper ${v}; "
	done <<<"$users"
	if [[ -n "$bad" ]]; then
		record "desktop.${desktop}.user" fail "upstream look applied to an account: ${bad%; }"
	else
		record "desktop.${desktop}.user" pass "${n} account(s): ${per% }"
	fi
}
