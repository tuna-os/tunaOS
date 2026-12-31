#!/usr/bin/env bash
# Run build_scripts/checks/verify-desktop-experience.sh inside the candidate
# image. Two steps in .github/workflows/reusable-build-image.yml call it
# (tunaOS#3061): "Desktop contract (PR gate)" in `build_push`, on the local
# image, and "Verify desktop experience" in `verify_desktop`, on the candidate.
#
# Required environment:
#   TEST_IMAGE     candidate image reference to run the contract in
#   FLAVOR         flavor, mapped to a desktop via [flavor_metadata]
#   IMAGE_VARIANT  variant id; derives the IS_* flags the contract reads
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Flavor -> desktop from [flavor_metadata], shared with scripts/boot-gate.sh.
source "${ROOT}/scripts/lib/flavor-desktop.sh"
DESKTOP="$(tunaos_desktop_flavor "$FLAVOR")"

is_hb=false
[[ "${IMAGE_VARIANT}" == hummingbird* ]] && is_hb=true
# IS_ELN matters here for the same reason IS_HUMMINGBIRD does: the
# contract reads it to decide whether a finding is a packaging
# mistake or a measured property of the upstream compose.
#
# At build time install-desktop.sh sources lib.sh, which derives
# IS_ELN from BASE_IMAGE, so the script's ELN branch fires and wahoo
# builds. This job runs the SAME script standalone in a container and
# passed only IS_HUMMINGBIRD, so IS_ELN defaulted to false, the
# branch could not fire, and the script exited 1 on a gap it is
# written to name and allow:
#
#   ffmpeg cannot decode h264 — a free/crippled libavcodec is installed
#
# That is wahoo's documented ELN codec gap (README calls the variant
# "no codecs"; tests/bats/test_eln_codec_gap.bats pins the exemption
# as ELN-only and loud). It cost wahoo its gnome, cosmic and kde
# cells: Desktop contract failed, so Promote was skipped, so `builds`
# read not-green for three images that built and pushed (run
# 34609709028). Nothing was wrong with the images.
#
# Derived from the variant id the same way is_hb is, rather than
# re-deriving from BASE_IMAGE, so the two stay one line apart and
# neither can drift from the other.
is_eln=false
[[ "${IMAGE_VARIANT}" == wahoo* ]] && is_eln=true
is_ubuntu=false
[[ "${IMAGE_VARIANT}" == grouper* || "${IMAGE_VARIANT}" == stingray* || "${IMAGE_VARIANT}" == gurnard* ]] && is_ubuntu=true

sudo podman run --rm \
	-v "${ROOT}/build_scripts/checks/verify-desktop-experience.sh:/vde.sh:z" \
	-e IS_HUMMINGBIRD="$is_hb" \
	-e IS_ELN="$is_eln" \
	-e IS_UBUNTU="$is_ubuntu" \
	--entrypoint /bin/bash "${TEST_IMAGE}" /vde.sh "${DESKTOP}"
