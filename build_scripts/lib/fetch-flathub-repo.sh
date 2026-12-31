#!/usr/bin/bash
# Install Flathub's .flatpakrepo descriptor to $1 from the committed copy next
# to this script, with no download. A redirect loop at dl.flathub.org failed the
# 2026-12-04 builds (marlin run 47260493206, #5496). The file has not changed
# since 2018-01-12; tests/bats/test_fetch_flathub_repo.bats pins its sha256.
set -euo pipefail

dest="${1:?usage: fetch-flathub-repo.sh <destination>}"
install -m0644 "$(dirname "${BASH_SOURCE[0]}")/flathub.flatpakrepo" "${dest}"
