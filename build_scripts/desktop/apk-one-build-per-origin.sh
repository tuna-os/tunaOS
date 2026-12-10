#!/bin/sh
# Every apk package built from one origin must come from one build.
#
# wolffish installs from two repositories: Wolfi, and tunaOS's wolfi-packages,
# which overrides some Wolfi recipes (mesa 26.3.1 epoch 2, with Intel drivers).
# When Wolfi publishes a newer version of an overridden origin, apk takes the
# newest version of each package on its own. wolffish:cosmic then had mesa-egl
# and mesa-gbm 26.3.2-r0 from Wolfi beside mesa and mesa-libgallium 26.3.1-r2
# from wolfi-packages; cosmic-comp logged "Unable to find suitable EGL platform"
# and exited, and the live session never started (image-installer run
# 48550725203).
#
# Usage: apk-one-build-per-origin.sh REPOSITORY_DIR
#
# Only origins that REPOSITORY_DIR (the wolfi-packages repository) builds are
# checked: Wolfi's own pinned base mixes versions of some origins (heimdal,
# libxml2) by design. For each such origin with more than one installed
# version, this script installs every package of that origin at the version of
# the origin's own package (the package named like the origin), then fails if
# any of them still has two versions. It must run while both repositories are
# configured.
set -eu

REPO="${1:?usage: apk-one-build-per-origin.sh REPOSITORY_DIR}"
INDEX="$REPO/$(uname -m)/APKINDEX.tar.gz"
[ -f "$INDEX" ] || { echo "apk-one-build-per-origin: no index at $INDEX" >&2; exit 1; }
# The origins the repository builds, one per line.
OURS=$(tar -xzOf "$INDEX" APKINDEX | awk '/^P:/{p=substr($0,3)} /^o:/{o=substr($0,3)}
    /^$/{if (p != "") print (o != "" ? o : p); p=o=""} END{if (p != "") print (o != "" ? o : p)}' | sort -u)

APK_DB="${APK_DB:-}"
if [ -z "$APK_DB" ]; then
    for db in /usr/lib/apk/db/installed /lib/apk/db/installed; do
        if [ -f "$db" ]; then APK_DB="$db"; break; fi
    done
fi
[ -n "$APK_DB" ] && [ -f "$APK_DB" ] || { echo "apk-one-build-per-origin: no apk database" >&2; exit 1; }

# One "origin package version" line per installed package.
installed() {
    awk '/^P:/{p=substr($0,3)} /^V:/{v=substr($0,3)} /^o:/{o=substr($0,3)}
         /^$/{if (p != "") print (o != "" ? o : p), p, v; p=v=o=""}
         END{if (p != "") print (o != "" ? o : p), p, v}' "$APK_DB"
}

# Origins the repository builds that have more than one installed version.
mixed() {
    installed | awk '{seen[$1 " " $3]=1} END{for (k in seen) {split(k, a, " "); n[a[1]]++} for (o in n) if (n[o] > 1) print o}' \
        | sort | while read -r origin; do
            if printf '%s\n' "$OURS" | grep -qxF "$origin"; then echo "$origin"; fi
        done
}

origins=$(mixed)
[ -z "$origins" ] && { echo "apk-one-build-per-origin: every origin has one version"; exit 0; }

pins=""
for origin in $origins; do
    target=$(installed | awk -v o="$origin" '$1 == o && $2 == o {print $3}')
    if [ -z "$target" ]; then
        echo "apk-one-build-per-origin: origin $origin has several versions and its own package is not installed:" >&2
        installed | awk -v o="$origin" '$1 == o' >&2
        exit 1
    fi
    echo "apk-one-build-per-origin: origin $origin has several versions; aligning on $target:"
    installed | awk -v o="$origin" '$1 == o {print "  " $2 " " $3}'
    pins="$pins $(installed | awk -v o="$origin" -v t="$target" '$1 == o && $3 != t {printf "%s=%s ", $2, t}')"
done

# shellcheck disable=SC2086 # one word per package=version pin
apk add --no-cache $pins

left=$(mixed)
if [ -n "$left" ]; then
    echo "apk-one-build-per-origin: these origins still have several versions:" >&2
    for origin in $left; do installed | awk -v o="$origin" '$1 == o' >&2; done
    exit 1
fi
echo "apk-one-build-per-origin: every origin has one version"
