#!/usr/bin/env bash
# Re-assert the TunaOS Plasma look-and-feel AFTER the desktop packages land.
#
# system_files ships kdeglobals with LookAndFeelPackage=org.tunaos.desktop, but
# it is copied in during the base stage, and Fedora's kde-settings RPM owns the
# same path — so installing Plasma overwrote our file and bonito:kde shipped
# LookAndFeelPackage=org.fedoraproject.fedora.desktop (#1008). Setting it after
# the install is the only ordering that survives.
#
# This lives in its own script because there are TWO desktop install paths and
# the fix is only correct if both run it. install-desktop.sh handles the dnf,
# zypper, pacman and portage bases (bonito among them);
# configure-desktop-runtime.sh handles Ubuntu/Debian. Putting the logic in one
# of them left the other unbranded, which is exactly how the bonito:kde LUKS
# E2E kept failing on this branch with the fix nominally applied.
#
# Both config locations are written, deliberately. On Fedora/EL, kde-settings
# puts its profile dir AHEAD of /etc/xdg in XDG_CONFIG_DIRS, so writing only
# /etc/xdg would satisfy verify-branding-kde.sh (which greps /etc/xdg first)
# while Plasma still loaded Fedora's theme — passing the check without fixing
# the image, which is worse than failing it.
#
# USAGE
#   kde-set-look-and-feel.sh              # the real image paths
#   kde-set-look-and-feel.sh <file>...    # explicit files (tests)

set -euo pipefail

# Overridable for tests only; builds never set it.
LNF_WANT="${TUNAOS_KDE_LOOK_AND_FEEL:-org.tunaos.desktop}"

kde_set_lnf() {
	local file="$1" want="${LNF_WANT}"
	mkdir -p "$(dirname "$file")"
	if [[ ! -f "$file" ]]; then
		printf '[KDE]\nLookAndFeelPackage=%s\n' "$want" >"$file"
		return
	fi
	# Replace the key in [KDE] if present, else add it to that section, else
	# append the section — without disturbing anything else in the file (these
	# carry fonts, colour scheme and widget style too).
	awk -v want="$want" '
		/^\[/ { if (insec && !set) { print "LookAndFeelPackage=" want; set=1 } insec = ($0 == "[KDE]") }
		/^[ \t]*LookAndFeelPackage[ \t]*=/ { if (insec) { print "LookAndFeelPackage=" want; set=1; next } }
		{ print }
		END { if (!set) { if (!insec) print "[KDE]"; print "LookAndFeelPackage=" want } }
	' "$file" >"${file}.tunaos.tmp" && mv "${file}.tunaos.tmp" "$file"
}

if [[ $# -gt 0 ]]; then
	files=("$@")
else
	files=(/etc/xdg/kdeglobals)
	if [[ -d /usr/share/kde-settings/kde-profile/default/xdg ]]; then
		files+=(/usr/share/kde-settings/kde-profile/default/xdg/kdeglobals)
	fi
fi

for _f in "${files[@]}"; do
	kde_set_lnf "$_f"
done

# The variant's accent (build_scripts/lib/variant-identity.tsv): Breeze tints
# selections, focus rings and the panel highlight with AccentColor, so each
# variant carries its base distro's colour. Same section-aware rewrite as the
# look-and-feel key; skipped on an image with no identity file.
identity="${TUNAOS_IDENTITY:-/usr/share/tunaos/identity.env}"
accent_rgb=""
if [[ -f "$identity" ]]; then
	accent_rgb="$(sed -n 's/^TUNAOS_ACCENT_RGB=//p' "$identity" | tr -d "'\"")"
fi
if [[ -n "$accent_rgb" ]]; then
	for _f in "${files[@]}"; do
		awk -v want="$accent_rgb" '
			/^\[/ { if (insec && !set) { print "AccentColor=" want; set=1 } insec = ($0 == "[General]") }
			/^[ \t]*AccentColor[ \t]*=/ { if (insec) { print "AccentColor=" want; set=1; next } }
			{ print }
			END { if (!set) { if (!insec) print "[General]"; print "AccentColor=" want } }
		' "$_f" >"${_f}.tunaos.tmp" && mv "${_f}.tunaos.tmp" "$_f"
	done
fi

# The About page (Info Center) is one of the two places the project is named
# at all; the variant is the brand everywhere else. Plasma shows Variant= under
# the OS name, so it reads "Marlin / part of TunaOS", with the variant's mark
# and the project website, both from tunaos.toml via lib/identity.env.
# Written after the install: Fedora's kde-settings ships its own copy with a
# Fedora logo and website.
# Only on a real build (no file arguments) or when a test names the path.
if [[ $# -eq 0 || -n "${TUNAOS_KCM_ABOUT:-}" ]]; then
	DEFAULT_IDENTITY_ENV="$(dirname "${BASH_SOURCE[0]}")/../lib/identity.env"
	if [[ -n "${TUNAOS_IDENTITY_ENV:-}" && "${TUNAOS_IDENTITY_TEST_OVERRIDE:-}" != 1 ]]; then
		echo "ERROR: TUNAOS_IDENTITY_ENV is test-only; build identity must use ${DEFAULT_IDENTITY_ENV}" >&2
		exit 1
	fi
	identity_env="${TUNAOS_IDENTITY_ENV:-${DEFAULT_IDENTITY_ENV}}"
	if [[ ! -f "$identity_env" || ! -r "$identity_env" ]]; then
		echo "ERROR: identity adapter is missing or unreadable: ${identity_env}" >&2
		exit 1
	fi
	# shellcheck source=../lib/identity.env
	source "$identity_env"
	about="${TUNAOS_KCM_ABOUT:-/etc/xdg/kcm-about-distrorc}"
	mkdir -p "$(dirname "$about")"
	# ShowBuild puts BUILD_ID (the image's commit) next to the version, so the
	# About page names the exact build. KInfoCenter reads the key in
	# kcms/about-distro/src/main.cpp; it is off by default.
	cat >"$about" <<ABOUT
[General]
LogoPath=/usr/share/pixmaps/tunaos.svg
Website=${TUNAOS_HOME_URL}
Variant=part of ${TUNAOS_PROJECT_NAME}
ShowBuild=true
ABOUT
fi

# The login screen: SDDM, or PlasmaLogin, its Plasma 6.6 successor (EL10;
# same layout under /usr/share/plasmalogin and /etc/plasmalogin.conf.d, see
# tests/bats/test_kde_display_manager.bats). Left alone it shows the distro's
# pick (Fedora's 01-breeze-fedora with a Fedora logo, or the stock theme where
# none is set), so select Breeze and point it at the variant: its wallpaper,
# its lettermark as the logo, its accent as the fallback colour.
# theme.conf.user is the greeter's own override file beside the theme, so the
# package's theme.conf stays untouched. zz- sorts after the distro's drop-in.
if [[ $# -eq 0 || -n "${TUNAOS_DM_ROOT:-}" ]]; then
	accent_hex=""
	if [[ -f "$identity" ]]; then
		accent_hex="$(sed -n 's/^TUNAOS_ACCENT=//p' "$identity" | tr -d "'\"")"
	fi
	for dm in sddm plasmalogin; do
		theme_dir="${TUNAOS_DM_ROOT:-}/usr/share/${dm}/themes/breeze"
		[[ -d "$theme_dir" ]] || continue
		conf_d="${TUNAOS_DM_ROOT:-}/etc/${dm}.conf.d"
		mkdir -p "$conf_d"
		printf '[Theme]\nCurrent=breeze\n' >"${conf_d}/zz-tunaos-theme.conf"
		{
			echo "[General]"
			echo "type=image"
			echo "background=/usr/share/backgrounds/tunaos/tunaos-default.jpg"
			echo "showlogo=shown"
			echo "logo=/usr/share/pixmaps/tunaos-lettermark.svg"
			if [[ -n "$accent_hex" ]]; then
				echo "color=${accent_hex}"
			fi
		} >"${theme_dir}/theme.conf.user"
	done
fi
