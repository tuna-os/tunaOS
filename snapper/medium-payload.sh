#!/bin/bash
# medium-payload.sh DESKTOP FISHERMAN_REPO FISHERMAN_REF OUT
#
# The installer medium's live payload for Snapper, built on Ubuntu 26.04 (the
# library set of the core26-desktop base) instead of the Fedora builder of
# installer-medium/Containerfile.live: fishermand and the desktop's frontend,
# staged under OUT by the medium's own scripts. Step 2 of the Snapper
# installer cell (#5317).
set -euo pipefail

DESKTOP="${1:?usage: medium-payload.sh DESKTOP FISHERMAN_REPO FISHERMAN_REF OUT}"
REPO="${2:?}"
REF="${3:?}"
OUT="${4:?}"
SRC=/src/installer-medium
export DEBIAN_FRONTEND=noninteractive
# The ubuntu image excludes translations from every package it installs
# (path-exclude=/usr/share/locale/*/LC_MESSAGES/*.mo). The payload needs them:
# see iso-codes below.
sed -i '\|^path-exclude=/usr/share/locale/|d' /etc/dpkg/dpkg.cfg.d/excludes 2>/dev/null || true

apt-get update -y
apt-get install -y --no-install-recommends ca-certificates git golang-go
"${SRC}/daemon/build-fishermand.sh" "${REPO}" "${REF}" "${OUT}"

case "${DESKTOP}" in
gnome)
	# Snapper keeps gnome-setup: this payload builds for Ubuntu's libraries and
	# needs the account page of pages-snapper.conf.
	export MEDIUM_GNOME_FRONTEND=gnome-setup
	# What frontends/gnome-setup/build.sh installs with dnf, in Ubuntu names.
	apt-get install -y --no-install-recommends \
		cargo rustc meson ninja-build gcc pkg-config gettext desktop-file-utils \
		python3-gi libglib2.0-dev libgtk-4-dev libadwaita-1-dev libgnome-desktop-4-dev \
		libappstream-dev itstool iso-codes gir1.2-atspi-2.0 fonts-noto-cjk
	# build.sh is the medium's own recipe; its one dnf call is the step above.
	mkdir -p /tmp/no-dnf
	printf '#!/bin/sh\necho "dnf (snapper: packages come from apt)" >&2\nexit 0\n' >/tmp/no-dnf/dnf
	chmod +x /tmp/no-dnf/dnf
	PATH="/tmp/no-dnf:${PATH}" "${SRC}/frontends/build-frontend.sh" gnome /work
	# The GNOME frontend installs pages-snapper.conf (with the user page) when
	# the staging root has /usr/share/snapper (#5661). The final image
	# seeds that directory later (snapper/rootfs, bootcify.sh), but the
	# frontend installs now into an empty staging root, so seed the marker
	# first; without it the medium carries pages.conf and the installed
	# system boots into ubuntu-desktop-init with no account.
	mkdir -p "${OUT}/usr/share/snapper"
	MEDIUM_PAYLOAD=/work "${SRC}/frontends/install-frontend.sh" gnome "${OUT}"
	;;
*)
	echo "medium-payload: no Snapper frontend for ${DESKTOP} yet" >&2
	;;
esac
# The frontend starts from a host systemd user unit, not from the session's
# autostart: the session is a strictly confined snap, and a host program it
# launched would run under the session's AppArmor profile. The unit runs
# unconfined in the user's manager, on the session's Wayland socket.
auto="${OUT}/etc/xdg/autostart/org.tunaos.installer-live.desktop"
if [[ -f "${auto}" ]]; then
	exec_line="$(sed -n 's/^Exec=//p' "${auto}")"
	install -d "${OUT}/usr/lib/systemd/user/graphical-session.target.wants" "${OUT}/usr/share/medium-live"
	cat >"${OUT}/usr/lib/systemd/user/snapper-live-installer.service" <<UNIT
[Unit]
Description=Live medium: the installer frontend (Snapper starts it outside the confined session)
ConditionKernelCommandLine=tunaos.live
PartOf=graphical-session.target
After=graphical-session.target

[Service]
Environment=LD_LIBRARY_PATH=/usr/lib/snapper-medium/lib
ExecStartPre=-/usr/libexec/snapper-live-settings
ExecStart=/bin/sh -c 'export WAYLAND_DISPLAY="\$\${WAYLAND_DISPLAY:-wayland-0}"; exec ${exec_line}'
Restart=on-failure
RestartSec=5

[Install]
WantedBy=graphical-session.target
UNIT
	# The live user's GSettings, as installer-medium/frontends/gnome/live-settings
	# sets them on other images. That hook compiles a dconf database with the
	# host dconf, which Snapper lacks, so the session kept its defaults: the
	# screen blanked after 300 s and the e2e saw "Display output is not
	# active" (run 47505236457). Here gsettings (dconf backend, in this
	# payload) writes through the running session's dconf-service instead.
	install -d "${OUT}/usr/libexec"
	cat >"${OUT}/usr/libexec/snapper-live-settings" <<'SETTINGS'
#!/bin/sh
# Snapper live session: no blank screen, no suspend, no lock (snapper/medium-payload.sh).
export GSETTINGS_BACKEND=dconf
rc=0
while read -r schema key value; do
	if gsettings set "$schema" "$key" "$value"; then
		echo "snapper-live-settings: $schema $key = $(gsettings get "$schema" "$key")"
	else
		echo "snapper-live-settings: could not set $schema $key" >&2
		rc=1
	fi
done <<'KEYS'
org.gnome.desktop.session idle-delay uint32 0
org.gnome.desktop.screensaver lock-enabled false
org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing'
org.gnome.settings-daemon.plugins.power sleep-inactive-battery-type 'nothing'
KEYS
exit "$rc"
SETTINGS
	chmod 0755 "${OUT}/usr/libexec/snapper-live-settings"
	ln -sf ../snapper-live-installer.service \
		"${OUT}/usr/lib/systemd/user/graphical-session.target.wants/snapper-live-installer.service"
	mv "${auto}" "${OUT}/usr/share/medium-live/org.tunaos.installer-live.desktop"
	cat "${OUT}/usr/lib/systemd/user/snapper-live-installer.service"
fi

# The frontend's libraries and data that the base lacks: the packages that
# own the libraries its programs load, the GTK data packages, and their
# dependency closure, copied file by file wherever the base has no such file.
# iso-codes, with its translations: gnome-desktop lists a locale only when
# /usr/share/locale has a translation catalog for its language
# (gnome_language_has_translations). The base has no /usr/share/locale, so
# every locale was dropped and the language page was empty (runs 47234898630,
# 47404169341, 47505422497). iso-codes has catalogs for about 160 languages,
# and they also translate the language names on that page.
# fonts-noto-cjk: gnome-setup runs on the host, outside the confined session, so
# it sees only the fonts in the image's own directories. The base and the payload
# had no CJK font, so the Chinese and Japanese language names drew as boxes
# (#5515). The package is large (tens of MB); the language page needs only its
# glyphs, and fontconfig finds it in /usr/share/fonts without a cache.
# python3-gi and the Atspi typelib: the installer e2e reads the frontend's
# AT-SPI tree with a guest python3 script (scripts/installer-e2e/
# atspi_dump_guest.py), and the base has neither (run 47498220668: "No module
# named 'gi'"). Their libraries go to the private directory like the rest, so
# the image names that directory for the guest python in
# /usr/share/medium-live/guest-python.env, which the harness reads.
roots="libgtk-4-common gsettings-desktop-schemas libglib2.0-bin shared-mime-info adwaita-icon-theme hicolor-icon-theme librsvg2-common libgdk-pixbuf2.0-bin iso-codes fonts-noto-cjk python3-gi gir1.2-atspi-2.0"
while IFS= read -r elf; do
	while IFS= read -r lib; do
		pkg="$(dpkg -S "$(readlink -f "${lib}")" 2>/dev/null | head -1 | cut -d: -f1)"
		[[ -z "${pkg}" ]] || roots="${roots} ${pkg}"
	done < <(ldd "${elf}" 2>/dev/null | awk '/=> \//{print $3}')
done < <(find "${OUT}" -type f -exec sh -c 'head -c4 "$1" | grep -q ELF' _ {} \; -print)
# shellcheck disable=SC2086 # a word list of package names
closure="$(apt-cache depends --recurse --no-recommends --no-suggests --no-conflicts \
	--no-breaks --no-replaces --no-enhances ${roots} 2>/dev/null | grep -E '^[a-z0-9]' | sort -u)"
T=/target
PRIVATE=/usr/lib/snapper-medium/lib
case "$(uname -m)" in
x86_64) TRIPLET=x86_64-linux-gnu ;;
aarch64) TRIPLET=aarch64-linux-gnu ;;
*)
	echo "medium-payload: unsupported architecture $(uname -m)" >&2
	exit 1
	;;
esac
for pkg in ${closure}; do
	dpkg -s "${pkg}" >/dev/null 2>&1 || continue
	added=0
	while IFS= read -r f; do
		case "${f}" in /usr/share/doc/* | /usr/share/man/* | /usr/share/lintian/* | /usr/share/info/* | /usr/include/* | *.a | */pkgconfig/*) continue ;; esac
		[[ -f "${f}" || -L "${f}" ]] || continue
		[[ -d "${f}" ]] && continue
		dst="${f}"
		case "${dst}" in /lib/* | /bin/* | /sbin/* | /lib64/*) dst="/usr${dst}" ;; esac
		# A library the base has only as a dangling link (into a content
		# snap, such as libgnome-desktop-4 and libgdk_pixbuf: run 47193329976
		# "libgnome-desktop-4.so.2 => not found") is not replaced: the
		# frontend gets its own copy in a private directory instead.
		if [[ "$(dirname "${dst}")" = "/usr/lib/${TRIPLET}" && "${dst}" == *.so* ]]; then
			[[ -e "${T}${dst}" ]] && continue
			dst="${PRIVATE}/$(basename "${dst}")"
		else
			[[ -e "${T}${dst}" || -L "${T}${dst}" || -e "${T}${f}" ]] && continue
		fi
		[[ -e "${OUT}${dst}" || -L "${OUT}${dst}" ]] && continue
		mkdir -p "${OUT}$(dirname "${dst}")"
		cp -a "${f}" "${OUT}${dst}"
		added=$((added + 1))
	done < <(dpkg -L "${pkg}")
	[[ "${added}" = 0 ]] || echo "medium payload package: ${pkg} (${added} files)"
done
install -D -m 0644 /dev/stdin "${OUT}/usr/share/medium-live/guest-python.env" <<<"LD_LIBRARY_PATH=${PRIVATE}"
du -sh "${OUT}"
find "${OUT}" -maxdepth 4 | sort | head -60
