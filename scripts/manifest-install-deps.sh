#!/bin/sh
# Install the Manifest job's tooling: the "Install dependencies" step of the
# `manifest` job in .github/workflows/reusable-build-image.yml. Moved out of the
# workflow unchanged in behaviour (tunaOS#3061, plan item 3) so that
# tests/bats/test_manifest_scripts.bats and the pytest files that cover the
# Manifest job run the code CI runs.
#
# POSIX sh on purpose: the job runs in cgr.dev/chainguard/wolfi-base, which has
# no bash until this script installs it.
#
# Optional environment (tests redirect the system paths it rewrites):
#   SH_LINK         the /bin/sh symlink to repoint at bash  (default /bin/sh)
#   BASH_BIN        what SH_LINK points at                  (default /bin/bash)
#   CONTAINERS_DIR  where policy.json is written            (default /etc/containers)
set -e

# Retry the install, because apk.cgr.dev sometimes refuses a single
# package download. apk-tools 2.14 reports an HTTP 401/403 as
# EACCES, so the log says "Permission denied", but no file
# permission is involved:
#
#   (56/69) Installing libgpg-error (1.61-r3)
#   ERROR: libgpg-error-1.61-r3: Permission denied
#   2 errors; 257 MiB in 88 packages     (exit 2)
#
# Each refused package fails 50-90 ms after its "Installing" line,
# before any download. The packages differ on every run: bonito-rawhide
# base 36046888245 (linux-pam, libgpg-error), flounder-sid kde
# 36083457907 (5 packages), yellowfin gnome-hwe 35957716969. When
# this hits `base`, the whole variant is lost. A second `apk add`
# fetches only the packages that the first one did not install
# (tuna-os/tunaOS#2693).
# tests/regressions/test_issue_2693_manifest_apk_install_retries_a_refused_download.py
# runs this script against a stub apk.
apk_install() {
  attempt=1
  until apk update && apk add "$@"; do
    if [ "$attempt" -ge 4 ]; then
      echo "::error::apk add failed $attempt times; giving up."
      return 1
    fi
    echo "::warning::apk add failed (attempt $attempt of 4); retrying in $((attempt * 5))s."
    sleep $((attempt * 5))
    attempt=$((attempt + 1))
  done
}
# Install necessary packages for building and pushing the image
apk_install jq git podman uutils bash conmon crun netavark fuse-overlayfs libstdc++ yq python3 skopeo
# Point /bin/sh at bash WITHOUT `ln -sf`.
#
# This step installs uutils, which replaces coreutils in PATH, so the
# very next command runs uutils' ln. uutils 0.12.0-r0 rewrote the -f
# path to "replace links atomically instead of unlinking first"
# (uutils/coreutils#14623, released in 0.12.0), and `ln -sf` then
# started failing here with
#
#   ln: failed to create symbolic link '/bin/sh': Not a directory
#
# The image is pinned by digest but `apk add` is not, so the bump
# landed mid-run and split one run cleanly by clock: in Build Bonito
# 35202293222 every Manifest job started up to 09:54 passed and every
# one from 09:58 failed, and Build Gurnard 35205505527 hit the same
# error at 10:11. Nothing in this repository changed.
#
# `rm` then a plain `ln -s` never enters the rewritten -f path, and
# behaves the same under GNU, busybox and uutils. Deliberately not
# pinned to uutils 0.11.0-r1: a pin here would need someone to notice
# and lift it once upstream fixes the regression.
rm -f "${SH_LINK:-/bin/sh}"
ln -s "${BASH_BIN:-/bin/bash}" "${SH_LINK:-/bin/sh}"
mkdir -p "${CONTAINERS_DIR:-/etc/containers}"
echo '{"default":[{"type":"insecureAcceptAnything"}]}' | jq . > "${CONTAINERS_DIR:-/etc/containers}/policy.json"
