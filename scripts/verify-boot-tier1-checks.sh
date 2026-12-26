#!/usr/bin/env bash
# Advisory tier-1 functional summary for the verify_boot job.
# Extracted from reusable-build-image.yml (#3061).
# Needs IMAGE_VARIANT and FLAVOR in the environment.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Flavor -> desktop from [flavor_metadata], shared with scripts/boot-gate.sh.
# shellcheck source=scripts/lib/flavor-desktop.sh
source "${root}/scripts/lib/flavor-desktop.sh"
DESKTOP="$(tunaos_desktop_flavor "$FLAVOR")"
echo "### 🧪 Tier-1 Functional Checks (advisory) — ${IMAGE_VARIANT}:${FLAVOR} (${DESKTOP})" >>"$GITHUB_STEP_SUMMARY"
if grep -q "TUNAOS_DESKTOP_CONTRACT_OK" verify-out/serial.log 2>/dev/null; then
  echo "Desktop experience contract: PASS" >>"$GITHUB_STEP_SUMMARY"
else
  echo "Desktop experience contract: UNVERIFIED / FAIL" >>"$GITHUB_STEP_SUMMARY"
fi
