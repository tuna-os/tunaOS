#!/usr/bin/env bash
# Make en_US.UTF-8 the system default on the bases that ship none.
#
# The XFCE installer sends no locale until the person picks one, so the
# installed system keeps the image's default. With no /etc/locale.conf that
# was C.UTF-8 on guppy:xfce and sailfin:xfce, after an en_US.UTF-8 live
# session (tunaOS#6518, image-installer run 52766345781).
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
# Writes through a symlink: Gentoo may link this to env.d/02locale.
echo 'LANG=en_US.UTF-8' >"${ROOT}/etc/locale.conf"
