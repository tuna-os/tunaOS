#!/usr/bin/env bats
# On a non-FHS base (NixOS) the contract items live under
# /run/current-system/sw, not /usr. A class found there is not "missing".
# (--list-contract prints only the missing list when any class is missing.)

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
SCRIPT="${REPO_ROOT}/build_scripts/checks/verify-base-contract.sh"

@test "a tool under the system profile satisfies its class" {
	root="${BATS_TEST_TMPDIR}/root"
	mkdir -p "${root}/run/current-system/sw/bin"
	touch "${root}/run/current-system/sw/bin/bootc"
	TUNAOS_CONTRACT_ROOT="$root" run bash "$SCRIPT" --list-contract
	[[ "$output" == *"contract-items-missing"* ]]
	[[ "$output" != *"update-tool"* ]]
}

@test "an empty root still reports update-tool missing" {
	root="${BATS_TEST_TMPDIR}/root"
	mkdir -p "$root"
	TUNAOS_CONTRACT_ROOT="$root" run bash "$SCRIPT" --list-contract
	[[ "$output" == *"update-tool"* ]]
}
