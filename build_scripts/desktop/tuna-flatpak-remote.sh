#!/usr/bin/env bash
# tuna-flatpak-remote.sh — register the Flatpak remotes in the image.
#
# Sourced by install-desktop.sh via a manifest's post_install list. Only the
# remotes land in OS images; the installer frontends themselves are baked
# into live ISOs at ISO-build time (live-iso/common/src/customize-live.sh via
# tacklebox live_customize) — installed systems don't ship an OS installer.
#
# Remotes: flathub, flatpark when pinned, and a project's own tuna-os remote
# when [flatpak_preinstall] remote_url is set (TunaOS sets none). Flathub closes a real gap. Flathub used to be baked
# only by 26-packages-post.sh, which the marlin (Containerfile.arch), guppy
# (Containerfile.gentoo) and sailfin (Containerfile.opensuse) builds never
# run — so those installed systems had only the tuna-os remote, no Flathub,
# and everything Flathub-sourced (Bazaar via flatpak-preinstall.sh, anything
# a user tries to install) silently had no source. This script runs through
# install-desktop.sh's post_install on EVERY base (the apt path falls
# through to the shared tail since tunaOS#959), which makes it the one place
# that covers all variants. Idempotent next to 26-packages-post.sh: on bases
# that run both, the file is already present and the install is skipped.

set -euo pipefail

# The project's own remote: [flatpak_preinstall] remote_url in tunaos.toml,
# through the identity adapter. Read in a subshell, because this file is
# sourced into install-desktop.sh and must not leak the adapter's variables.
# Empty means the project runs no Flatpak remote, and none is registered.
tuna_identity_env="$(dirname "${BASH_SOURCE[0]}")/../lib/identity.env"
if [[ ! -r "${tuna_identity_env}" ]]; then
	echo "ERROR: ${tuna_identity_env} is missing or unreadable; run scripts/config.py generate-identity" >&2
	return 1
fi
tuna_remote_url="$(bash -c 'source "$1" && printf %s "${TUNAOS_FLATPAK_REMOTE_URL}"' _ "${tuna_identity_env}")"
# FlatPark (tunaOS#4115): [flatpak_remotes.flatpark] url + pinned key fingerprint.
tuna_flatpark_url="$(bash -c 'source "$1" && printf %s "${TUNAOS_FLATPARK_REMOTE_URL:-}"' _ "${tuna_identity_env}")"
tuna_flatpark_fpr="$(bash -c 'source "$1" && printf %s "${TUNAOS_FLATPARK_GPG_FINGERPRINT:-}"' _ "${tuna_identity_env}")"

mkdir -p /etc/flatpak/remotes.d
if [[ -n "${tuna_remote_url}" ]]; then
	curl --retry 3 --fail -sSL \
		-o /etc/flatpak/remotes.d/tuna-os.flatpakrepo \
		"${tuna_remote_url}"
	chmod 0644 /etc/flatpak/remotes.d/tuna-os.flatpakrepo
else
	# A layer built on an image that still carries the drop-in (an overlay
	# on an older desktop image) must not keep it: verify-flatpak-remotes.sh
	# below fails on a remote outside the configured set.
	rm -f /etc/flatpak/remotes.d/tuna-os.flatpakrepo
	echo "No [flatpak_preinstall] remote_url in tunaos.toml; not registering the tuna-os remote"
fi

# Flathub: skip when 26-packages-post.sh already baked it (rpm and apt bases);
# install the committed copy on the bases that never run that script.
if ! grep -qx 'Url=https://dl.flathub.org/repo/' /etc/flatpak/remotes.d/flathub.flatpakrepo 2>/dev/null; then
	"$(dirname "${BASH_SOURCE[0]}")/../lib/fetch-flathub-repo.sh" /etc/flatpak/remotes.d/flathub.flatpakrepo
fi

# FlatPark: fetched fresh, then rewritten to carry only the key tunaos.toml
# pins. The build fails when the descriptor no longer embeds that key.
if [[ -n "${tuna_flatpark_url}" ]]; then
	curl --retry 3 --fail -sSL \
		-o /etc/flatpak/remotes.d/flatpark.flatpakrepo \
		"${tuna_flatpark_url}"
	"$(dirname "${BASH_SOURCE[0]}")/../lib/flatpakrepo-pin.sh" \
		/etc/flatpak/remotes.d/flatpark.flatpakrepo "${tuna_flatpark_fpr}"
	chmod 0644 /etc/flatpak/remotes.d/flatpark.flatpakrepo
else
	echo "No [flatpak_remotes.flatpark] in tunaos.toml; not registering the flatpark remote"
fi

# The image now has every remote it will ship. Fail the build if it has any
# other, or the unit that adds Fedora's at boot is enabled (tunaOS#4859).
# Every desktop manifest and configure-desktop-runtime.sh run this hook, so
# the desktop stage of every image runs the check.
"$(dirname "${BASH_SOURCE[0]}")/../checks/verify-flatpak-remotes.sh"

# A desktop package (spice-vdagent) can recreate /var/run as a directory after
# the base stage fixed it (tunaOS#5005). This hook runs in every desktop stage.
"$(dirname "${BASH_SOURCE[0]}")/../checks/fix-var-run.sh"
