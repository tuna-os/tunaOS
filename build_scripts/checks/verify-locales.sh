#!/usr/bin/env bash
# Fail a desktop build whose libc offers no languages.
#
# usage: verify-locales.sh [fail|warn]
#
# cosmic-initial-setup builds its "Select a language" list from `locale -a` and
# drops C and POSIX, so a base with only C, C.utf8 and POSIX shows an empty list
# with Next disabled (tunaOS#4517: skipjack:cosmic, iso-builder run
# 43167831576). GNOME Initial Setup and the installer read the same list.
# 200 is a floor below every measured langpack set (Wolfi compiles 347).
# Names are normalised before counting: some packages ship locales as
# `xx_YY.UTF-8` directories, which `locale -a` prints unchanged.
#
# fail (default) exits 1 on a short list; it is for apk (Wolfi, 347 measured)
# and the glibc-all-langpacks OSes (el10, fedora, rawhide, eln). warn only
# prints a WARNING to stderr; apt, zypper and pacman are report-only until a
# build log measures their count. verify-desktop-experience.sh picks the mode.
set -euo pipefail

mode="${1:-fail}"
case "$mode" in
fail | warn) ;;
*)
	echo "ERROR: unknown mode '${mode}'; usage: verify-locales.sh [fail|warn]" >&2
	exit 2
	;;
esac

listed="$(locale -a 2>/dev/null | tr '[:upper:]' '[:lower:]' | sed -E 's/\.utf-?8$/.utf8/' || true)"
# awk always exits 0, so a zero count cannot abort under set -e/pipefail.
count="$(awk '/\.utf8$/ { n++ } END { print n + 0 }' <<<"$listed")"
echo "locales: ${count} UTF-8 locales listed by locale -a"

missing=""
for locale in en_US.utf8 de_DE.utf8 fr_FR.utf8 es_ES.utf8 ja_JP.utf8 zh_CN.utf8 ar_EG.utf8 hi_IN.utf8; do
	# A here-string, not a pipe: grep -q exits at the first match, and under
	# pipefail the writer's SIGPIPE would report a present locale as missing.
	grep -qxF "${locale,,}" <<<"$listed" || missing+=" ${locale}"
done

if ((count < 200)) || [[ -n "$missing" ]]; then
	if [[ "$mode" == warn ]]; then
		echo "WARNING: locale -a lists ${count} UTF-8 locales (need >= 200); missing:${missing:- none}" >&2
		exit 0
	fi
	echo "ERROR: locale -a lists ${count} UTF-8 locales (need >= 200); missing:${missing:- none}" >&2
	echo "       The installer's language page and initial setup list only these." >&2
	exit 1
fi
