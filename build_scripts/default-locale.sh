#!/usr/bin/env bash
# Make en_US.UTF-8 the system default on guppy (Gentoo) and sailfin (openSUSE).
#
# The XFCE installer sends no locale until the person picks one, so the
# installed system keeps the image's default (tunaOS#6518, image-installer run
# 52766345781: C.UTF-8 after an en_US.UTF-8 live session). sailfin had no
# /etc/locale.conf. guppy had LANG=C.UTF-8 in it, copied by env-update into the
# files logins read.
#
# localedef, not locale-gen: it adds one locale to the archive, while
# locale-gen rebuilds the archive from /etc/locale.gen.
set -euo pipefail

ROOT="${ROOT:-}"

# No `grep -q`: under pipefail it can SIGPIPE `locale -a`.
has_locale() { locale -a | grep -iE '^en_US\.utf-?8$' >/dev/null; }

has_locale || localedef -i en_US -f UTF-8 en_US.UTF-8
has_locale || {
	echo "ERROR: locale -a does not list en_US.UTF-8, the image's default locale" >&2
	exit 1
}
echo 'LANG=en_US.UTF-8' >"${ROOT}/etc/locale.conf"

# Gentoo only. /etc/env.d/02locale links to ../locale.conf, and env-update has
# copied its LANG into profile.env (read by /etc/profile and pam_env),
# environment.d and csh.env. Those copies would override locale.conf, including
# a language the installer writes later, so drop them and the link. Edited in
# place: env-update needs portage's profile under /var/db, which has moved by
# this stage.
if [[ -f "${ROOT}/etc/profile.env" ]]; then
	rm -f "${ROOT}/etc/env.d/02locale"
	for f in "${ROOT}"/etc/{profile.env,csh.env,environment.d/10-gentoo-env.conf}; do
		[[ -f "$f" ]] || continue
		sed -i -E '/^(export |setenv )?LANG[= ]/d' "$f"
		if grep -w LANG "$f" >/dev/null; then
			echo "ERROR: $f still sets LANG and would override /etc/locale.conf" >&2
			exit 1
		fi
	done
	# /etc/profile (LightDM's Xsession sources it) reads no locale.conf.
	mkdir -p "${ROOT}/etc/profile.d"
	cat >"${ROOT}/etc/profile.d/tunaos-locale.sh" <<'EOF'
if [ -z "${LANG:-}" ] && [ -r /etc/locale.conf ]; then
	set -a
	. /etc/locale.conf
	set +a
fi
EOF
fi
