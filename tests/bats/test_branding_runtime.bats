#!/usr/bin/env bats
# The runtime branding contract: build_scripts/checks/verify-branding-runtime.sh
# (sourced by verify-branding.sh --runtime), the COSMIC/XFCE/Pantheon checkers
# and install-branding-contract.sh. Every assertion runs over a fixture root
# (TUNAOS_BRANDING_ROOT) with stub binaries on PATH, so each failure mode the
# installed system can show is produced here on purpose.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
CHECKS="${REPO_ROOT}/build_scripts/checks"

setup() {
	ROOT="$(mktemp -d)"
	STUB="${ROOT}.bin"
	mkdir -p "$STUB"
	export PATH="${STUB}:${PATH}"
	export TUNAOS_BRANDING_ROOT="$ROOT"
	mkdir -p "$ROOT"/{etc,usr/lib,usr/share/ublue-os,usr/share/tunaos/branding,proc/sys/kernel,usr/share/backgrounds/tunaos}
	cat >"$ROOT/usr/lib/os-release" <<'EOF'
NAME="Yellowfin"
PRETTY_NAME="Yellowfin"
ID="almalinux"
ID_LIKE="rhel centos fedora"
VARIANT_ID="yellowfin"
DEFAULT_HOSTNAME="yellowfin"
LOGO="tunaos"
HOME_URL="https://github.com/tuna-os/tunaos"
EOF
	ln -s ../usr/lib/os-release "$ROOT/etc/os-release"
	printf '{\n  "image-name": "yellowfin",\n  "image-flavor": "gnome"\n}\n' >"$ROOT/usr/share/ublue-os/image-info.json"
	printf "TUNAOS_VARIANT='yellowfin'\n" >"$ROOT/usr/share/tunaos/identity.env"
	printf 'TUNAOS_PLYMOUTH_THEME=tunaos\n' >"$ROOT/usr/share/tunaos/identity-config.env"
	printf '# header\nyellowfin\t#FFC702\tyellow\tAlmaLinux Kitten\thomage\ttropical-fish\n' \
		>"$ROOT/usr/share/tunaos/branding/variant-identity.tsv"
	echo yellowfin >"$ROOT/proc/sys/kernel/hostname"
	# hostnamed is never asked on the test host; tests that need it re-stub.
	stub busctl ':'
	# shellcheck source=build_scripts/checks/verify-branding-runtime.sh
	source "${CHECKS}/verify-branding-runtime.sh"
}

teardown() {
	rm -rf "$ROOT" "$STUB"
}

stub() { # <name> <body>
	printf '#!/usr/bin/env bash\n%s\n' "$2" >"${STUB}/$1"
	chmod +x "${STUB}/$1"
}

status_of() { echo "${BRANDING_CHECK_STATUS[$1]:-unrecorded}"; }

@test "the denylist matches brand words, not substrings" {
	# Falsification: use a substring test and "research" or "x86_64 arch" match.
	[ "$(deny_hits 'fedora-logo-icon')" = fedora ]
	[ "$(deny_hits 'AlmaLinux Kitten')" = "almalinux kitten" ]
	[ "$(deny_hits 'https://almalinux.org/')" = almalinux ]
	[ -z "$(deny_hits 'research x86_64 arch Yellowfin')" ]
	[ "$(deny_hits 'Arch Linux \r (\l)')" = "arch linux" ]
}

@test "the 'built on' attribution is the one allowed upstream name" {
	# Falsification: drop strip_attribution and the issue banner fails.
	printf '\e[1;38;2;255;199;2m\\S{PRETTY_NAME}\e[0m - built on AlmaLinux Kitten\n\\r (\\l)\n\n' >"$ROOT/etc/issue"
	check_issue
	[ "$(status_of issue)" = pass ]
}

@test "an upstream login banner fails the issue check" {
	# Falsification: skip the denylist pass over /etc/issue and this passes.
	printf 'Yellowfin\nFedora Linux 43 \\r (\\l)\n' >"$ROOT/etc/issue"
	check_issue
	[ "$(status_of issue)" = fail ]
}

@test "os-release: a real /etc copy that disagrees with /usr/lib fails" {
	# Falsification: compare only /usr/lib/os-release and this passes.
	rm "$ROOT/etc/os-release"
	sed 's/^PRETTY_NAME=.*/PRETTY_NAME="AlmaLinux Kitten 10"/' "$ROOT/usr/lib/os-release" >"$ROOT/etc/os-release"
	check_os_release
	[ "$(status_of os-release.agree)" = fail ]
	[ "$(status_of os-release.name)" = fail ]
	[ "$(status_of os-release.denylist)" = fail ]
	[[ "${BRANDING_CHECK_DETAIL[os-release.agree]}" == *"PRETTY_NAME"* ]]
}

@test "os-release: the branded identity passes and ID_LIKE may name the base" {
	# Falsification: add ID_LIKE to the judged keys and fedora/rhel fail this.
	check_os_release
	[ "$(status_of os-release.agree)" = pass ]
	[ "$(status_of os-release.name)" = pass ]
	[ "$(status_of os-release.denylist)" = pass ]
}

@test "hostname: DEFAULT_HOSTNAME and an installer-set name pass" {
	# Falsification: require DEFAULT_HOSTNAME only and the installer case fails.
	check_hostname
	[ "$(status_of hostname)" = pass ]
	BRANDING_CHECK_STATUS=()
	echo kitchen-pc >"$ROOT/proc/sys/kernel/hostname"
	echo kitchen-pc >"$ROOT/etc/hostname"
	check_hostname
	[ "$(status_of hostname)" = pass ]
}

@test "hostname: an upstream or fallback name fails (t68 'fedora login:')" {
	# Falsification: accept any hostname matching /etc/hostname and fedora passes.
	echo fedora >"$ROOT/proc/sys/kernel/hostname"
	echo fedora >"$ROOT/etc/hostname"
	check_hostname
	[ "$(status_of hostname)" = fail ]
	BRANDING_CHECK_STATUS=()
	echo localhost >"$ROOT/proc/sys/kernel/hostname"
	rm "$ROOT/etc/hostname"
	check_hostname
	[ "$(status_of hostname)" = fail ]
}

@test "hostname: a name the network set passes only without /etc/hostname (bonito:kde Gate)" {
	# Falsification: drop the HostnameSource branch and the Gate's reverse-DNS
	# name fails; accept it whatever the source and any stray name passes.
	echo ip-10-0-2-15.us-west-2.compute.internal >"$ROOT/proc/sys/kernel/hostname"
	check_hostname
	[ "$(status_of hostname)" = fail ]
	BRANDING_CHECK_STATUS=()
	stub busctl 'echo "s \"transient\""'
	check_hostname
	[ "$(status_of hostname)" = pass ]
	[[ "${BRANDING_CHECK_DETAIL[hostname]}" == *"transient, set from the network"* ]]
	BRANDING_CHECK_STATUS=()
	echo kitchen-pc >"$ROOT/etc/hostname"
	check_hostname
	[ "$(status_of hostname)" = fail ]
	BRANDING_CHECK_STATUS=()
	rm "$ROOT/etc/hostname"
	echo fedora >"$ROOT/proc/sys/kernel/hostname"
	check_hostname
	[ "$(status_of hostname)" = fail ]
}

@test "hostname: an initramfs naming another default host fails" {
	# Falsification: skip initrd-release and early boot's 'fedora' goes unseen.
	mkdir -p "$ROOT/usr/lib/modules/6.12.0"
	touch "$ROOT/usr/lib/modules/6.12.0/initramfs.img"
	export TUNAOS_BRANDING_KVER=6.12.0
	stub lsinitrd 'printf "NAME=\"Fedora Linux\"\nDEFAULT_HOSTNAME=\"fedora\"\n"'
	check_hostname
	[ "$(status_of hostname)" = fail ]
	[[ "${BRANDING_CHECK_DETAIL[hostname]}" == *"initrd-release DEFAULT_HOSTNAME='fedora'"* ]]
}

@test "an initramfs whose initrd-release names upstream fails (yellowfin:xfce)" {
	# Falsification: drop check_initramfs_identity's denylist and this reads pass;
	# leave initramfs.identity advisory and it reads warn (retired by #4880).
	mkdir -p "$ROOT/usr/lib/modules/6.12.0"
	touch "$ROOT/usr/lib/modules/6.12.0/initramfs.img"
	export TUNAOS_BRANDING_KVER=6.12.0
	stub lsinitrd 'printf "NAME=\"AlmaLinux Kitten\"\nPRETTY_NAME=\"AlmaLinux Kitten 10 (Lion Cub) dracut-107 (Initramfs)\"\n"'
	check_initramfs_identity
	[ "$(status_of initramfs.identity)" = fail ]
	BRANDING_CHECK_STATUS=()
	stub lsinitrd 'printf "NAME=\"Yellowfin\"\nPRETTY_NAME=\"Yellowfin (Initramfs)\"\n"'
	check_initramfs_identity
	[ "$(status_of initramfs.identity)" = pass ]
}

@test "an advisory id turns its failure into warn" {
	# Falsification: let record ignore BRANDING_ADVISORY_IDS and this reads fail.
	BRANDING_ADVISORY_IDS=(initramfs.identity)
	record initramfs.identity fail "initrd-release names upstream: almalinux"
	[ "$(status_of initramfs.identity)" = warn ]
	record hostname fail "upstream default host"
	[ "$(status_of hostname)" = fail ]
}

@test "boot entries must be titled with PRETTY_NAME" {
	# Falsification: pass on any title and the CentOS entry is accepted.
	mkdir -p "$ROOT/boot/loader/entries"
	printf 'title Yellowfin (ostree:0)\nversion 1\n' >"$ROOT/boot/loader/entries/ostree-1.conf"
	check_boot_bls
	[ "$(status_of boot.bls)" = pass ]
	BRANDING_CHECK_STATUS=()
	printf 'title CentOS Stream 10 (ostree:1)\n' >"$ROOT/boot/loader/entries/ostree-2.conf"
	check_boot_bls
	[ "$(status_of boot.bls)" = fail ]
}

@test "the migration's Previous system entry is exempt by its exact file name only" {
	# After a switch from Fedora or Ubuntu, bootc-rebase adds an entry that
	# names the old system (media-writer run 47149500833 failed on it).
	# Falsification: exempt by title and the second upstream entry passes.
	mkdir -p "$ROOT/boot/loader/entries"
	printf 'title Yellowfin (ostree:0)\n' >"$ROOT/boot/loader/entries/ostree-1.conf"
	printf 'title Previous system (Fedora Linux 43 (Cloud Edition))\n' \
		>"$ROOT/boot/loader/entries/bootc-migrate-rollback.conf"
	check_boot_bls
	[ "$(status_of boot.bls)" = pass ]
	BRANDING_CHECK_STATUS=()
	printf 'title Previous system (Fedora Linux 43 (Cloud Edition))\n' \
		>"$ROOT/boot/loader/entries/previous.conf"
	check_boot_bls
	[ "$(status_of boot.bls)" = fail ]
}

@test "no readable boot entries is a failure, not a pass" {
	# Falsification: record skip when nothing is found and this reads skip.
	check_boot_bls
	[ "$(status_of boot.bls)" = fail ]
}

@test "entries on an unmounted ESP are read and the ESP released (grouper:tuna composefs)" {
	# Falsification: look only under /boot, /boot/efi and /efi and this reads
	# fail; skip esp_release and the mount is left behind.
	ESP_FIXTURE="${ROOT}.esp"
	mkdir -p "${ESP_FIXTURE}/loader/entries"
	printf 'title Yellowfin (bootc composefs)\n' >"${ESP_FIXTURE}/loader/entries/bootc_composefs-1.conf"
	esp_mounts() { echo "$ESP_FIXTURE"; }
	esp_release() { echo "$1" >"${ROOT}.released"; }
	check_boot_bls
	[ "$(status_of boot.bls)" = pass ]
	[ "$(cat "${ROOT}.released")" = "$ESP_FIXTURE" ]
	BRANDING_CHECK_STATUS=()
	printf 'title AlmaLinux Kitten 10\n' >"${ESP_FIXTURE}/loader/entries/bootc_composefs-2.conf"
	check_boot_bls
	[ "$(status_of boot.bls)" = fail ]
	rm -rf "$ESP_FIXTURE" "${ROOT}.released"
}

# EFI_LOAD_OPTION bytes for efivarfs: 4 attribute bytes, UINT32 Attributes,
# UINT16 FilePathListLength, UCS-2 description, NUL, then a device path.
ucs2() { # <ascii>
	local c i
	for ((i = 0; i < ${#1}; i++)); do
		c="${1:i:1}"
		printf "\\x$(printf '%02x' "'$c")\\x00"
	done
}

@test "no boot loader entries is skipped on live media and fails when installed" {
	# Falsification: drop the is_live_boot branch, or its tacklebox patterns,
	# and a live boot fails; skip unconditionally and the installed boot passes.
	local cmdline
	for cmdline in 'root=live:CDLABEL=TUNAOS rd.live.image' \
		'root=tbox:CDLABEL=TUNAOS tacklebox.live.squashimg=LiveOS/squashfs.img'; do
		echo "BOOT_IMAGE=/vmlinuz ${cmdline}" >"$ROOT/proc/cmdline"
		BRANDING_CHECK_STATUS=()
		check_boot_bls
		[ "$(status_of boot.bls)" = skip ]
	done
	echo 'BOOT_IMAGE=/vmlinuz root=UUID=1' >"$ROOT/proc/cmdline"
	BRANDING_CHECK_STATUS=()
	check_boot_bls
	[ "$(status_of boot.bls)" = fail ]
}

efivar() { # <BootNNNN> <label> [loader path]
	local f="$ROOT/sys/firmware/efi/efivars/$1-8be4df61-93ca-11d2-aa0d-00e098032b8c"
	mkdir -p "${f%/*}"
	{
		printf '\x07\x00\x00\x00\x01\x00\x00\x00\x04\x00'
		ucs2 "$2"
		printf '\x00\x00'
		if [[ -n "${3:-}" ]]; then
			printf '\x04\x04\x40\x00'
			ucs2 "$3"
			printf '\x00\x00'
		fi
		printf '\x7f\xff\x04\x00'
	} >"$f"
}

@test "an upstream firmware boot entry fails (t38 'AlmaLinux Kitten')" {
	# Falsification: break the UCS-2 decoder and no label matches the denylist.
	efivar Boot0001 "UEFI QEMU HARDDISK"
	efivar Boot000A "AlmaLinux Kitten" '\EFI\almalinux\shimx64.efi'
	check_boot_efi
	[ "$(status_of boot.efi)" = fail ]
	[[ "${BRANDING_CHECK_DETAIL[boot.efi]}" == *"Boot000A 'AlmaLinux Kitten'"* ]]
}

@test "variant-labelled firmware entries pass; BIOS boots skip" {
	# Falsification: fail when /sys/firmware/efi is absent and BIOS reads fail.
	check_boot_efi
	[ "$(status_of boot.efi)" = skip ]
	BRANDING_CHECK_STATUS=()
	efivar Boot0001 "Yellowfin" '\EFI\almalinux\shimx64.efi'
	check_boot_efi
	[ "$(status_of boot.efi)" = pass ]
	[[ "${BRANDING_CHECK_DETAIL[boot.efi]}" == *"shim entries: Boot0001='Yellowfin'"* ]]
}

@test "a shim entry must carry os-release NAME, even with a neutral label" {
	# Falsification: judge labels by the denylist only and 'Linux' passes.
	efivar Boot0003 "Linux" '\EFI\almalinux\shimx64.efi'
	check_boot_efi
	[ "$(status_of boot.efi)" = fail ]
	[[ "${BRANDING_CHECK_DETAIL[boot.efi]}" == *"is not labelled NAME 'Yellowfin'"* ]]
}

aleph() { # <time of the installed image> <time of the booted image>
	mkdir -p "$ROOT/sysroot"
	printf '{"image":"x","timestamp":"%s"}' "$1" >"$ROOT/sysroot/.bootc-aleph.json"
	stub bootc "printf '{\"status\":{\"booted\":{\"image\":{\"timestamp\":\"$2\"}}}}'"
}

@test "an upgraded system keeps the entry its installation wrote: not judged (#5972)" {
	# Falsification: drop installed_from_older_image and the first case fails;
	# ignore the times and the fresh installation passes.
	efivar Boot000A "AlmaLinux Kitten" '\EFI\almalinux\shimx64.efi'
	aleph 2026-11-07T01:00:00Z 2026-12-19T20:39:52.526880367Z
	check_boot_efi
	[ "$(status_of boot.efi)" = skip ]
	[[ "${BRANDING_CHECK_DETAIL[boot.efi]}" == *"Boot000A 'AlmaLinux Kitten'"* ]]
	aleph 2026-12-19T20:39:52Z 2026-12-19T20:39:52.526880367Z
	check_boot_efi
	[ "$(status_of boot.efi)" = fail ]
	# An entry that is not the installed system's own is still judged.
	aleph 2026-11-07T01:00:00Z 2026-12-19T20:39:52Z
	efivar Boot000B "Fedora" '\EFI\BOOT\BOOTX64.EFI'
	check_boot_efi
	[ "$(status_of boot.efi)" = fail ]
}

@test "a migration keeps the old system's entry next to a named one (#5972)" {
	# Falsification: drop the BRANDING_ROLLBACK_ENTRY case and it fails.
	efivar Boot0008 "Fedora" '\EFI\fedora\shimx64.efi'
	BRANDING_ROLLBACK_ENTRY=/boot/loader/entries/bootc-migrate-rollback.conf
	check_boot_efi
	[ "$(status_of boot.efi)" = fail ]
	efivar Boot0009 "Yellowfin" '\EFI\fedora\shimx64.efi'
	check_boot_efi
	[ "$(status_of boot.efi)" = pass ]
	[[ "${BRANDING_CHECK_DETAIL[boot.efi]}" == *"Boot0008 'Fedora'"* ]]
	BRANDING_ROLLBACK_ENTRY=""
	check_boot_efi
	[ "$(status_of boot.efi)" = fail ]
}

@test "the booted initramfs must carry the variant's own splash theme" {
	# Falsification: expect the project default (tunaos) and yellowfin passes
	# with the wrong theme.
	mkdir -p "$ROOT/usr/sbin" "$ROOT/usr/lib/modules/6.12.0/" "$ROOT/etc/plymouth"
	touch "$ROOT/usr/sbin/plymouthd" "$ROOT/usr/lib/modules/6.12.0/initramfs.img"
	printf '[Daemon]\nTheme=tunaos\n' >"$ROOT/etc/plymouth/plymouthd.conf"
	check_initramfs_plymouth
	[[ "${BRANDING_CHECK_DETAIL[initramfs.plymouth]}" == *"Theme='tunaos', want 'tropical-fish'"* ]]
	BRANDING_CHECK_STATUS=()
	printf '[Daemon]\nTheme=tropical-fish\n' >"$ROOT/etc/plymouth/plymouthd.conf"
	export TUNAOS_BRANDING_KVER=6.12.0
	stub lsinitrd 'echo "-rw-r--r-- 1 root root 244 Jan 1 1970 usr/share/plymouth/themes/tunaos/tunaos.plymouth"'
	check_initramfs_plymouth
	[ "$(status_of initramfs.plymouth)" = fail ]
	[[ "${BRANDING_CHECK_DETAIL[initramfs.plymouth]}" == *"lacks themes/tropical-fish; themes present: tunaos"* ]]
	BRANDING_CHECK_STATUS=()
	stub lsinitrd 'echo "usr/share/plymouth/themes/tropical-fish/tropical-fish.plymouth"'
	check_initramfs_plymouth
	[ "$(status_of initramfs.plymouth)" = pass ]
}

@test "flatpak remotes: the configured ones must be there (bonito's fedora remotes fail)" {
	printf 'flathub\thttps://dl.flathub.org/repo/\ntuna-os\toci+https://tunaos.org/flatpak\n' \
		>"$ROOT/usr/share/tunaos/flatpak-remotes.expected"
	stub flatpak 'printf "tuna-os\toci+https://tunaos.org/flatpak\nflathub\thttps://dl.flathub.org/repo\n"'
	check_flatpak_remotes
	[ "$(status_of flatpak.remotes)" = pass ]
	BRANDING_CHECK_STATUS=()
	# A configured remote is missing.
	stub flatpak 'printf "flathub\thttps://dl.flathub.org/repo/\n"'
	check_flatpak_remotes
	[ "$(status_of flatpak.remotes)" = fail ]
	BRANDING_CHECK_STATUS=()
	# A configured remote has another URL.
	stub flatpak 'printf "flathub\thttps://example.org/repo\ntuna-os\toci+https://tunaos.org/flatpak\n"'
	check_flatpak_remotes
	[ "$(status_of flatpak.remotes)" = fail ]
}

@test "flatpak remotes: extra ones pass, but not a Fedora one (#5972, escape-hatch#1013)" {
	printf 'flathub\thttps://dl.flathub.org/repo/\n' >"$ROOT/usr/share/tunaos/flatpak-remotes.expected"
	# A bundle install's origin remote has no URL; an upgrade keeps tuna-os.
	stub flatpak 'printf "flathub\thttps://dl.flathub.org/repo/\nmediawriter-origin\t\ntuna-os\toci+https://tunaos.org/flatpak\n"'
	check_flatpak_remotes
	[ "$(status_of flatpak.remotes)" = pass ]
	BRANDING_CHECK_STATUS=()
	stub flatpak 'printf "flathub\thttps://dl.flathub.org/repo/\nfedora\toci+https://registry.fedoraproject.org/\n"'
	check_flatpak_remotes
	[ "$(status_of flatpak.remotes)" = fail ]
	BRANDING_CHECK_STATUS=()
	# Fedora's registry under another name.
	stub flatpak 'printf "flathub\thttps://dl.flathub.org/repo/\nmine\toci+https://registry.fedoraproject.org/\n"'
	check_flatpak_remotes
	[ "$(status_of flatpak.remotes)" = fail ]
}

@test "flatpak remotes: an image without the expected list compares names" {
	stub flatpak 'printf "flathub\thttps://dl.flathub.org/repo/\nmine\thttps://example.org/repo\n"'
	check_flatpak_remotes
	[ "$(status_of flatpak.remotes)" = pass ]
	BRANDING_CHECK_STATUS=()
	stub flatpak 'printf "mine\thttps://example.org/repo\n"'
	check_flatpak_remotes
	[ "$(status_of flatpak.remotes)" = fail ]
}

@test "the installer catalog lists this project's images only (t68 Aurora entry fails)" {
	# Falsification: compare only the recipe imgref and the Aurora leaf passes.
	mkdir -p "$ROOT/etc/bootc-installer"
	echo '{"imgref": "ghcr.io/tuna-os/bonito:niri"}' >"$ROOT/etc/bootc-installer/recipe.json"
	printf '[{"name":"Bonito","imgref": "ghcr.io/tuna-os/bonito:niri"},{"name":"Aurora DX","imgref": "ghcr.io/ublue-os/aurora-dx:43"}]\n' >"$ROOT/etc/bootc-installer/images.json"
	check_installer_catalog
	[ "$(status_of installer.catalog)" = fail ]
	[[ "${BRANDING_CHECK_DETAIL[installer.catalog]}" == *"ghcr.io/ublue-os/aurora-dx:43"* ]]
	BRANDING_CHECK_STATUS=()
	printf '[{"imgref": "ghcr.io/tuna-os/bonito:niri"},{"imgref":"ghcr.io/tuna-os/bonito:gnome"}]\n' >"$ROOT/etc/bootc-installer/images.json"
	check_installer_catalog
	[ "$(status_of installer.catalog)" = pass ]
}

@test "fastfetch must name the variant through the user's aliases; the attribution is allowed" {
	# Falsification: run fastfetch without an interactive login shell and the
	# alias to Bluefin's config below is never seen.
	printf "TUNAOS_PROJECT_NAME=TunaOS\n" >>"$ROOT/usr/share/tunaos/identity-config.env"
	stub fastfetch 'if [[ "${1:-}" == --config ]]; then printf "OS: Bluefin\n"; else printf "root@x\n---\nsystem    Yellowfin  ·  part of TunaOS, built on AlmaLinux Kitten\nkernel 6.12\n"; fi'
	check_fastfetch
	[ "$(status_of fastfetch)" = pass ]
	[ "$(status_of motd)" = pass ]
	BRANDING_CHECK_STATUS=()
	stub fastfetch 'printf "OS: AlmaLinux Kitten 10 x86_64\n"'
	check_fastfetch
	[ "$(status_of fastfetch)" = fail ]
}

@test "fastfetch: the image line's reference is not branding (#6435)" {
	# Falsification: judge the whole output, image line included, and the
	# escape-hatch install image's name fails a correctly branded system.
	printf "TUNAOS_PROJECT_NAME=TunaOS\n" >>"$ROOT/usr/share/tunaos/identity-config.env"
	stub fastfetch 'printf "system    Yellowfin  ·  part of TunaOS\nimage     localhost/e2e-bluefin-ssh:latest\nkernel    6.12\n"'
	check_fastfetch
	[ "$(status_of fastfetch)" = pass ]
	# Any other line naming that project still fails.
	BRANDING_CHECK_STATUS=()
	stub fastfetch 'printf "system    Yellowfin  ·  part of TunaOS\nimage     ghcr.io/tuna-os/yellowfin:gnome\ntheme     Bluefin\n"'
	check_fastfetch
	[ "$(status_of fastfetch)" = fail ]
}

@test "an account showing an upstream system wallpaper fails; its own picture passes" {
	# Falsification: classify every non-empty value as variant and both pass.
	mkdir -p "$ROOT/home/alice" "$ROOT/home/bob"
	printf 'root:x:0:0::/root:/bin/bash\nalice:x:1000:1000::/home/alice:/bin/bash\nbob:x:1001:1001::/home/bob:/bin/bash\n' >"$ROOT/etc/passwd"
	stub dconf 'case "$HOME" in *alice) echo "'"'"'file:///usr/share/backgrounds/gnome/adwaita-l.jxl'"'"'" ;; *) echo "'"'"'file:///home/bob/cat.png'"'"'" ;; esac'
	check_user_look gnome
	[ "$(status_of desktop.gnome.user)" = fail ]
	[[ "${BRANDING_CHECK_DETAIL[desktop.gnome.user]}" == *"alice"* ]]
	[[ "${BRANDING_CHECK_DETAIL[desktop.gnome.user]}" != *"bob:"* ]]
}

@test "no human account yet skips the per-account readback" {
	# Falsification: pass with zero accounts and the report overstates coverage.
	printf 'root:x:0:0::/root:/bin/bash\n' >"$ROOT/etc/passwd"
	check_user_look kde
	[ "$(status_of desktop.kde.user)" = skip ]
}

# ── per-desktop checkers ─────────────────────────────────────────────────────

wallpapers() { # <desktop>
	printf 'variant' >"$ROOT/usr/share/backgrounds/tunaos/yellowfin.jpg"
	cp "$ROOT/usr/share/backgrounds/tunaos/yellowfin.jpg" "$ROOT/usr/share/backgrounds/tunaos/tunaos-default.jpg"
}

dm() { # <unit>
	mkdir -p "$ROOT/etc/systemd/system"
	ln -sfn "/usr/lib/systemd/system/$1" "$ROOT/etc/systemd/system/display-manager.service"
}

greeter_state() { # what cosmic-set-branding.sh installs for the greeter
	mkdir -p "$ROOT/usr/libexec/tunaos" "$ROOT/usr/lib/systemd/system/cosmic-greeter.service.d"
	install -m0755 "${BATS_TEST_DIRNAME}/../../build_scripts/desktop/cosmic-greeter-wallpaper.sh" "$ROOT/usr/libexec/tunaos/cosmic-greeter-wallpaper"
	printf '[Service]\nExecStartPre=-/usr/libexec/tunaos/cosmic-greeter-wallpaper\n' \
		>"$ROOT/usr/lib/systemd/system/cosmic-greeter.service.d/50-tunaos-wallpaper.conf"
}

@test "cosmic: the stock cosmic-bg default fails, the variant's passes" {
	# Falsification: check only that the config file exists and stock passes.
	wallpapers
	dm cosmic-greeter.service
	greeter_state
	mkdir -p "$ROOT/usr/share/cosmic/com.system76.CosmicBackground/v1"
	echo '(output: "all", source: Path("/usr/share/backgrounds/cosmic/orion.jpg"))' >"$ROOT/usr/share/cosmic/com.system76.CosmicBackground/v1/all"
	run "${CHECKS}/verify-branding-cosmic.sh" yellowfin
	[ "$status" -eq 1 ]
	[[ "$output" == *"source=/usr/share/backgrounds/cosmic/orion.jpg"* ]]
	echo '(output: "all", source: Path("/usr/share/backgrounds/tunaos/tunaos-default.jpg"))' >"$ROOT/usr/share/cosmic/com.system76.CosmicBackground/v1/all"
	run "${CHECKS}/verify-branding-cosmic.sh" yellowfin
	[ "$status" -eq 0 ]
	[[ "$output" == *"TUNAOS_BRANDING_COSMIC_OK variant=yellowfin"* ]]
}

@test "xfce: the LightDM GTK greeter's last background= wins" {
	# Falsification: read the first conf.d file only and Debian's 01 wins wrongly.
	wallpapers
	dm lightdm.service
	mkdir -p "$ROOT/usr/share/lightdm/lightdm-gtk-greeter.conf.d" "$ROOT/etc/lightdm"
	printf '[greeter]\nbackground=/usr/share/images/desktop-base/login.svg\n' >"$ROOT/usr/share/lightdm/lightdm-gtk-greeter.conf.d/01_debian.conf"
	printf '[greeter]\nbackground=/usr/share/backgrounds/tunaos/tunaos-default.jpg\n' >"$ROOT/usr/share/lightdm/lightdm-gtk-greeter.conf.d/90-tunaos.conf"
	run "${CHECKS}/verify-branding-xfce.sh" yellowfin --runtime
	[ "$status" -eq 0 ]
	printf '[greeter]\nbackground=#000000\n' >"$ROOT/etc/lightdm/lightdm-gtk-greeter.conf"
	run "${CHECKS}/verify-branding-xfce.sh" yellowfin --runtime
	[ "$status" -eq 1 ]
	[[ "$output" == *"lightdm-gtk-greeter background=#000000"* ]]
}

@test "xfce: a greetd wrapper script is followed to gtkgreet's stylesheet (yellowfin:xfce)" {
	# Falsification: judge the command name only and the wrapper fails.
	wallpapers
	dm greetd.service
	mkdir -p "$ROOT/etc/greetd" "$ROOT/usr/libexec/tunaos"
	printf '[default_session]\ncommand = "/usr/libexec/tunaos/greetd-session"\n' >"$ROOT/etc/greetd/config.toml"
	printf '#!/usr/bin/env bash\nexec cage -s -- gtkgreet -s /etc/greetd/gtkgreet.css\n' >"$ROOT/usr/libexec/tunaos/greetd-session"
	echo 'window { background-image: url("file:///usr/share/backgrounds/tunaos/tunaos-default.jpg"); }' >"$ROOT/etc/greetd/gtkgreet.css"
	run "${CHECKS}/verify-branding-xfce.sh" yellowfin --runtime
	[ "$status" -eq 0 ]
}

@test "xfce: xfdesktop's compiled default backdrop must be the variant wallpaper" {
	# Falsification: skip the compiled-default check and stock xfce-x.svg passes.
	wallpapers
	dm greetd.service
	mkdir -p "$ROOT/etc/greetd" "$ROOT/usr/bin" "$ROOT/usr/share/backgrounds/xfce"
	printf '[default_session]\ncommand = "gtkgreet"\n' >"$ROOT/etc/greetd/config.toml"
	echo 'url("file:///usr/share/backgrounds/tunaos/tunaos-default.jpg")' >"$ROOT/etc/greetd/gtkgreet.css"
	printf 'ELF\0/usr/share/backgrounds/xfce/xfce-x.svg\0/usr/share/backgrounds/xfce/xfce-teal.png\0' >"$ROOT/usr/bin/xfdesktop"
	echo stock >"$ROOT/usr/share/backgrounds/xfce/xfce-x.svg"
	run "${CHECKS}/verify-branding-xfce.sh" yellowfin --runtime
	[ "$status" -eq 1 ]
	[[ "$output" == *"compiled default /usr/share/backgrounds/xfce/xfce-x.svg is not the variant wallpaper"* ]]
	ln -sfn ../tunaos/tunaos-default.jpg "$ROOT/usr/share/backgrounds/xfce/xfce-x.svg"
	run "${CHECKS}/verify-branding-xfce.sh" yellowfin --runtime
	[ "$status" -eq 0 ]
}

@test "xfce: the legacy xfce-teal.jpg name in xfdesktop is not a compiled default (tunaOS#6174)" {
	# Falsification: exclude only the .png legacy names and the absent jpg fails.
	wallpapers
	dm greetd.service
	mkdir -p "$ROOT/etc/greetd" "$ROOT/usr/bin" "$ROOT/usr/share/backgrounds/xfce"
	printf '[default_session]\ncommand = "gtkgreet"\n' >"$ROOT/etc/greetd/config.toml"
	echo 'url("file:///usr/share/backgrounds/tunaos/tunaos-default.jpg")' >"$ROOT/etc/greetd/gtkgreet.css"
	printf 'ELF\0/usr/share/backgrounds/xfce/xfce-teal.jpg\0/usr/share/images/desktop-base/default\0' >"$ROOT/usr/bin/xfdesktop"
	run "${CHECKS}/verify-branding-xfce.sh" yellowfin --runtime
	[ "$status" -eq 0 ]
}

@test "cosmic: a theme-specific default naming stock art fails, and so does a greeter with no state" {
	# Falsification: ignore CosmicBackground.Dark and the stock dark default
	# passes; drop check_greeter_state and the missing drop-in passes.
	wallpapers
	dm cosmic-greeter.service
	greeter_state
	for id in com.system76.CosmicBackground com.system76.CosmicBackground.Dark; do
		mkdir -p "$ROOT/usr/share/cosmic/$id/v1"
		echo '(source: Path("/usr/share/backgrounds/tunaos/tunaos-default.jpg"))' >"$ROOT/usr/share/cosmic/$id/v1/all"
	done
	run "${CHECKS}/verify-branding-cosmic.sh" yellowfin --runtime
	[ "$status" -eq 0 ]
	rm "$ROOT/usr/lib/systemd/system/cosmic-greeter.service.d/50-tunaos-wallpaper.conf"
	run "${CHECKS}/verify-branding-cosmic.sh" yellowfin --runtime
	[ "$status" -eq 1 ]
	greeter_state
	echo '(source: Path("/usr/share/backgrounds/cosmic/orion_nebula.jpg"))' >"$ROOT/usr/share/cosmic/com.system76.CosmicBackground.Dark/v1/all"
	run "${CHECKS}/verify-branding-cosmic.sh" yellowfin --runtime
	[ "$status" -eq 1 ]
}

@test "xfce: no first-login applier is needed (bonito:xfce run 45681331980)" {
	# The check asked for /etc/xdg/autostart/tunaos-xfce-wallpaper.desktop,
	# which xfce-set-branding.sh no longer ships, so every installed XFCE
	# system failed tunaos-branding-contract.service. The compiled-default
	# link is the contract; the test above falsifies it.
	wallpapers
	dm greetd.service
	mkdir -p "$ROOT/etc/greetd" "$ROOT/usr/bin" "$ROOT/usr/share/backgrounds/xfce"
	printf '[default_session]\ncommand = "gtkgreet"\n' >"$ROOT/etc/greetd/config.toml"
	echo 'url("file:///usr/share/backgrounds/tunaos/tunaos-default.jpg")' >"$ROOT/etc/greetd/gtkgreet.css"
	printf 'ELF\0/usr/share/backgrounds/xfce/xfce-x.svg\0' >"$ROOT/usr/bin/xfdesktop"
	ln -sfn ../tunaos/tunaos-default.jpg "$ROOT/usr/share/backgrounds/xfce/xfce-x.svg"
	run "${CHECKS}/verify-branding-xfce.sh" yellowfin --runtime
	[ "$status" -eq 0 ]
	[[ "$output" != *"first login"* ]]
}

@test "pantheon: the schema default is read as Pantheon reads it" {
	# Falsification: drop XDG_CURRENT_DESKTOP=Pantheon and the stub answers the
	# plain section, a false pass (gurnard:pantheon 263de4c818f4).
	wallpapers
	stub gsettings 'if [[ "${XDG_CURRENT_DESKTOP:-}" == Pantheon ]]; then echo "'"'"'file:///usr/share/backgrounds/elementaryos-default'"'"'"; else echo "'"'"'file:///usr/share/backgrounds/tunaos/tunaos-default.jpg'"'"'"; fi'
	ln -s tunaos/tunaos-default.jpg "$ROOT/usr/share/backgrounds/elementaryos-default"
	run "${CHECKS}/verify-branding-pantheon.sh" yellowfin --runtime
	[ "$status" -eq 1 ]
	[[ "$output" == *"session picture-uri='file:///usr/share/backgrounds/elementaryos-default'"* ]]
	stub gsettings 'echo "'"'"'file:///usr/share/backgrounds/tunaos/tunaos-default.jpg'"'"'"'
	run "${CHECKS}/verify-branding-pantheon.sh" yellowfin --runtime
	[ "$status" -eq 0 ]
}

@test "pantheon: the greeter's no-account fallback must be the variant wallpaper" {
	# Falsification: skip the elementaryos-default check and this passes.
	wallpapers
	stub gsettings 'echo "'"'"'file:///usr/share/backgrounds/tunaos/tunaos-default.jpg'"'"'"'
	run "${CHECKS}/verify-branding-pantheon.sh" yellowfin --runtime
	[ "$status" -eq 1 ]
	[[ "$output" == *"elementaryos-default is absent"* ]]
}

# ── installer and wiring ─────────────────────────────────────────────────────

@test "the installer lays down the checker, every desktop checker, the table and an enabled unit" {
	# Falsification: forget one desktop checker or the enable symlink and this fails.
	DEST="${ROOT}/img"
	TUNAOS_BUILD_CONTEXT="$REPO_ROOT" TUNAOS_BRANDING_DEST="$DEST" \
		run "${REPO_ROOT}/build_scripts/install-branding-contract.sh"
	[ "$status" -eq 0 ]
	for f in verify-branding verify-branding-gnome verify-branding-kde verify-branding-niri \
		verify-branding-cosmic verify-branding-xfce verify-branding-pantheon; do
		[ -x "$DEST/usr/libexec/tunaos/$f" ]
	done
	[ -f "$DEST/usr/libexec/tunaos/verify-branding-runtime.sh" ]
	[ -f "$DEST/usr/share/tunaos/branding/variant-identity.tsv" ]
	unit="$DEST/usr/lib/systemd/system/tunaos-branding-contract.service"
	grep -qx 'ExecStart=/usr/libexec/tunaos/verify-branding --runtime' "$unit"
	! grep -q 'ExecStart=-' "$unit"
	[ -L "$DEST/etc/systemd/system/multi-user.target.wants/tunaos-branding-contract.service" ]
	TUNAOS_BRANDING_DEST="$DEST" run "${REPO_ROOT}/build_scripts/install-branding-contract.sh" --desktop xfce
	grep -qx 'Environment=TUNAOS_BRANDING_DESKTOP=xfce' "$DEST/usr/lib/systemd/system/tunaos-branding-contract.service.d/10-desktop.conf"
}

@test "the installer is reached on every base: 90-image-info.sh calls it after its last exit" {
	# Falsification: move the call into 40-services.sh (whose apt/pacman paths
	# exit early and which Gentoo never runs) and this fails.
	info="${REPO_ROOT}/build_scripts/90-image-info.sh"
	call="$(grep -n '^/run/context/build_scripts/install-branding-contract.sh$' "$info" | cut -d: -f1)"
	[ -n "$call" ]
	last_exit="$(grep -nE '^[[:space:]]*exit[[:space:]]+0' "$info" | tail -1 | cut -d: -f1)"
	[ -z "$last_exit" ] || [ "$call" -gt "$last_exit" ]
	grep -q 'install-branding-contract.sh" --desktop "${_TD_DESKTOP}"' "${REPO_ROOT}/build_scripts/desktop/install-desktop.sh"
	grep -q 'install-branding-contract.sh --desktop "$desktop"' "${REPO_ROOT}/build_scripts/desktop/configure-desktop-runtime.sh"
}

@test "no unit runs a branding checker with failures ignored" {
	# Falsification: restore ExecStart=-/usr/libexec/tunaos/verify-branding.
	! grep -rnE 'ExecStart=-/usr/libexec/tunaos/verify-(branding|dms-greeter)' "${REPO_ROOT}/build_scripts"
	grep -q 'niri) companion desktop.niri.greeter verify-dms-greeter TUNAOS_DMS_GREETER_OK' "${REPO_ROOT}/build_scripts/checks/verify-branding.sh"
}


@test "companion: *_SKIP with exit 0 records skip rather than fail (tunaOS#5394)" {
	# Falsification: remove the *_SKIP branch in verify-branding.sh companion()
	# and verify-dms-greeter emitting TUNAOS_DMS_GREETER_SKIP records fail.
	here="$STUB"
	eval "$(sed -n '/^companion()/,/^}/p' "${REPO_ROOT}/build_scripts/checks/verify-branding.sh")"

	stub verify-dms-greeter 'echo "TUNAOS_DMS_GREETER_SKIP variant=sailfin reason=greeter-not-dms greeter=greetd mode=runtime"'
	companion desktop.niri.greeter verify-dms-greeter TUNAOS_DMS_GREETER_OK
	[ "$(status_of desktop.niri.greeter)" = skip ]

	stub verify-dms-greeter 'echo "TUNAOS_DMS_GREETER_OK variant=yellowfin greeter=dms mode=runtime"'
	companion desktop.niri.greeter verify-dms-greeter TUNAOS_DMS_GREETER_OK
	[ "$(status_of desktop.niri.greeter)" = pass ]

	stub verify-dms-greeter 'echo "TUNAOS_DMS_GREETER_SKIP variant=sailfin"; exit 1'
	companion desktop.niri.greeter verify-dms-greeter TUNAOS_DMS_GREETER_OK || true
	[ "$(status_of desktop.niri.greeter)" = fail ]

	stub verify-dms-greeter 'echo "no marker"'
	companion desktop.niri.greeter verify-dms-greeter TUNAOS_DMS_GREETER_OK || true
	[ "$(status_of desktop.niri.greeter)" = fail ]
}

# tunaOS#5242: a non-FHS base (NixOS) keeps /usr for bootc only; the identity
# files are reached through XDG_DATA_DIRS and the system profile.
@test "tunaos_share prefers the FHS path, then XDG_DATA_DIRS, then the system profile" {
	[ "$(tunaos_share tunaos/identity.env)" = "${ROOT}/usr/share/tunaos/identity.env" ]

	rm -r "$ROOT/usr/share/tunaos"
	mkdir -p "$ROOT/xdg/tunaos" "$ROOT/sw/share/tunaos"
	printf "TUNAOS_VARIANT='yellowfin'\n" >"$ROOT/sw/share/tunaos/identity.env"
	TUNAOS_NONFHS_SW="$ROOT/sw" XDG_DATA_DIRS="" run tunaos_share tunaos/identity.env
	[ "$status" -eq 0 ]
	[ "$output" = "${ROOT}/sw/share/tunaos/identity.env" ]

	printf "TUNAOS_VARIANT='yellowfin'\n" >"$ROOT/xdg/tunaos/identity.env"
	TUNAOS_NONFHS_SW="$ROOT/sw" XDG_DATA_DIRS="$ROOT/xdg" run tunaos_share tunaos/identity.env
	[ "$output" = "${ROOT}/xdg/tunaos/identity.env" ]
}

@test "tunaos_share names the FHS path and succeeds when nothing resolves" {
	TUNAOS_NONFHS_SW="$ROOT/none" XDG_DATA_DIRS="" run tunaos_share tunaos/absent.env
	[ "$status" -eq 0 ]
	[ "$output" = "${ROOT}/usr/share/tunaos/absent.env" ]
}

@test "the plymouth theme resolves from the system profile when /usr/share lacks the tunaos files" {
	rm -r "$ROOT/usr/share/tunaos"
	mkdir -p "$ROOT/sw/share/tunaos/branding"
	printf "TUNAOS_VARIANT='yellowfin'\n" >"$ROOT/sw/share/tunaos/identity.env"
	printf '# header\nyellowfin\t#FFC702\tyellow\tAlmaLinux Kitten\thomage\ttropical-fish\n' \
		>"$ROOT/sw/share/tunaos/branding/variant-identity.tsv"
	TUNAOS_NONFHS_SW="$ROOT/sw" XDG_DATA_DIRS="" run expected_plymouth_theme
	[ "$output" = tropical-fish ]
}
