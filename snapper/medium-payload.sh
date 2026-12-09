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
	# What frontends/gnome/build.sh installs with dnf, in Ubuntu names.
	apt-get install -y --no-install-recommends \
		cargo rustc meson ninja-build gcc pkg-config gettext desktop-file-utils \
		python3-gi libglib2.0-dev libgtk-4-dev libadwaita-1-dev libgnome-desktop-4-dev \
		libappstream-dev itstool iso-codes gir1.2-atspi-2.0
	# build.sh is the medium's own recipe; its one dnf call is the step above.
	mkdir -p /tmp/no-dnf
	printf '#!/bin/sh\necho "dnf (snapper: packages come from apt)" >&2\nexit 0\n' >/tmp/no-dnf/dnf
	chmod +x /tmp/no-dnf/dnf
	PATH="/tmp/no-dnf:${PATH}" "${SRC}/frontends/build-frontend.sh" gnome /work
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
# python3-gi and the Atspi typelib: the installer e2e reads the frontend's
# AT-SPI tree with a guest python3 script (scripts/installer-e2e/
# atspi_dump_guest.py), and the base has neither (run 47498220668: "No module
# named 'gi'"). Their libraries go to the private directory like the rest, so
# the image names that directory for the guest python in
# /usr/share/medium-live/guest-python.env, which the harness reads.
roots="libgtk-4-common gsettings-desktop-schemas libglib2.0-bin shared-mime-info adwaita-icon-theme hicolor-icon-theme librsvg2-common libgdk-pixbuf2.0-bin iso-codes python3-gi gir1.2-atspi-2.0"
# The TPM2 libraries of fishermand's systemd-repart (tunaOS#5593). The
# medium's pinned repart dlopen()s libtss2-esys, -rc, -mu and
# -tcti-device.so.0 for Encrypt=key-file+tpm2, and the core26-desktop base
# has none of them. repart stopped before it wrote the table; its last line
# was "Informing kernel about changed partitions...", which its error path
# prints after the reason (runs 47576303362, 48206376855, 48214067693).
# They go to the private directory like the rest; the fishermand drop-in
# below names it.
TSS2="libtss2-esys-3.0.2-0t64 libtss2-rc0t64 libtss2-mu-4.0.1-0t64 libtss2-tcti-device0t64"
# shellcheck disable=SC2086 # a word list of package names
apt-get install -y --no-install-recommends ${TSS2}
roots="${roots} ${TSS2}"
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
		if [[ "$(dirname "${dst}")" = /usr/lib/x86_64-linux-gnu && "${dst}" == *.so* ]]; then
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
# fishermand and the programs it runs (systemd-repart, systemd-cryptenroll)
# find the TPM2 libraries in the private directory. medium-fishermand puts the
# sysext's own library directory before this one.
for lib in libtss2-esys.so.0 libtss2-rc.so.0 libtss2-mu.so.0 libtss2-tcti-device.so.0; do
	[[ -e "${OUT}${PRIVATE}/${lib}" || -e "${T}/usr/lib/x86_64-linux-gnu/${lib}" ]] || {
		echo "medium-payload: ${lib} is in neither the payload nor the base" >&2
		exit 1
	}
done
install -D -m 0644 /dev/stdin "${OUT}/usr/lib/systemd/system/fishermand.service.d/snapper-libraries.conf" <<UNIT
# Snapper: the TPM2 libraries of systemd-repart (snapper/medium-payload.sh, tunaOS#5593).
[Service]
Environment=LD_LIBRARY_PATH=${PRIVATE}
UNIT
du -sh "${OUT}"
find "${OUT}" -maxdepth 4 | sort | head -60
