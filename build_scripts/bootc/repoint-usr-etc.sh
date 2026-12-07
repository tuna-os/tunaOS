#!/usr/bin/env bash
# Repoint display-manager config at /etc once /usr/etc is gone.
#
# openSUSE ships vendor config under /usr/etc. A bootc image may not carry
# /usr/etc (ostree owns that path), so Containerfile.opensuse copies it into
# /etc and deletes it. Shell scripts survive that: they try /etc first and fall
# back to /usr/etc. LightDM's vendor defaults do not. Tumbleweed's
# /usr/share/lightdm/lightdm.conf.d/50-suse-defaults.conf names
#
#   session-wrapper=/usr/etc/X11/xdm/Xsession
#   session-setup-script=/usr/etc/X11/xdm/Xstartup
#
# so every LightDM login on sailfin:xfce, autologin included, ran a script that
# did not exist. The greeter still painted, because /etc/lightdm/lightdm.conf
# overrides greeter-setup-script. The live session sat at the "Live User"
# greeter with no xfce4-session process (iso-builder run 43439582829, sysrq task
# dump on serial).
#
# The xdm scripts themselves do the same. Xsession, Xstartup, Xreset and
# RunChooser set XDMDIR=/usr/$XETCDIR/xdm (that is, /usr/etc/X11/xdm), and
# Xsession runs "$XDMDIR/sys.xsession" for every session that LightDM names.
# With /usr/etc gone, bash printed "/usr//etc/X11/xdm/sys.xsession: No such
# file or directory" and the session ended at once: the sailfin:xfce live
# medium showed the "Live User" greeter with the autologin set (image-installer
# run 47052226564, usb-1-live-boot.png; image sha256:61010268d09d; tunaOS#5384).
#
# Rewrite only a path whose /etc copy exists, so a reference to something the
# move did not produce stays visibly broken rather than silently wrong.
#
# Usage: repoint-usr-etc.sh [ROOT]   (ROOT prefixes paths, for tests)
set -euo pipefail

root="${1:-}"
shopt -s nullglob
for conf in "${root}"/usr/share/lightdm/lightdm.conf.d/*.conf; do
	while IFS= read -r ref; do
		target="/etc/${ref#/usr/etc/}"
		if [[ -e "${root}${target}" ]]; then
			sed -i "s#\(=[[:space:]]*\)${ref}[[:space:]]*\$#\1${target}#" "${conf}"
			echo "repoint-usr-etc: ${conf#"${root}"}: ${ref} -> ${target}"
		else
			echo "repoint-usr-etc: WARNING ${conf#"${root}"} names ${ref}; ${target} does not exist" >&2
		fi
	done < <(grep -oE '=[[:space:]]*/usr/etc/[^[:space:]]+' "${conf}" | sed -E 's/^=[[:space:]]*//' | sort -u)
done

# XDMDIR of the xdm scripts. Only when /usr/etc/X11/xdm is gone and the /etc
# copy holds the sys.xsession that Xsession runs.
xdm="${root}/etc/X11/xdm"
if [[ ! -d "${root}/usr/etc/X11/xdm" && -f "${xdm}/sys.xsession" ]]; then
	for script in "${xdm}"/*; do
		[[ -f "${script}" && ! -L "${script}" ]] || continue
		grep -qE '^[[:space:]]*XDMDIR=/usr/\$\{?X?ETCDIR\}?/xdm[[:space:]]*$' "${script}" || continue
		sed -i -E 's#^([[:space:]]*XDMDIR=)/usr/\$\{?X?ETCDIR\}?/xdm[[:space:]]*$#\1/etc/X11/xdm#' "${script}"
		echo "repoint-usr-etc: ${script#"${root}"}: XDMDIR -> /etc/X11/xdm"
	done
fi
