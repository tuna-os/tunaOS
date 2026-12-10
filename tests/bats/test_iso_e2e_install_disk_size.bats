#!/usr/bin/env bats
# The E2E install disk must clear fisherman's 50 GiB minimum.
#
# fisherman rejects smaller targets with `disk_too_small`; the 32G disk made
# every Post-Build LUKS E2E cell fail at "fisherman install failed" (run
# 47283222302, issue #5475).

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
SCRIPT="${REPO_ROOT}/scripts/iso-e2e.sh"

@test "install disk defaults to at least 50 GiB" {
	size="$(grep -oE 'INSTALL_DISK_SIZE:-[0-9]+G' "$SCRIPT" | head -1 | grep -oE '[0-9]+')"
	[ -n "$size" ]
	[ "$size" -ge 50 ]
}

@test "install disk is not created at a hardcoded 32G" {
	! grep -E 'qemu-img create .*"\$INSTALL_DISK" 32G' "$SCRIPT"
}
