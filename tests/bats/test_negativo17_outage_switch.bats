#!/usr/bin/env bats
# SIMULATE_NEGATIVO17_OUTAGE adds the --add-host argument (and --no-cache) only
# when it is 1 (tunaOS#6060). The block is extracted from the script, so an
# edit to it is what these tests run.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
SCRIPT="${REPO_ROOT}/scripts/build-image-inner.sh"

build_args_with() {
	local block
	block="$(awk '/^if \[\[ "\$\{SIMULATE_NEGATIVO17_OUTAGE/{f=1} f{print} f&&/^fi$/{exit}' "$SCRIPT")"
	[ -n "$block" ]
	env "$@" bash -c "BUILD_ARGS=(--build-arg X=1); ${block}; printf '%s\n' \"\${BUILD_ARGS[@]}\""
}

@test "unset: build arguments are unchanged" {
	run build_args_with -u SIMULATE_NEGATIVO17_OUTAGE
	[ "$status" -eq 0 ]
	[ "$output" = $'--build-arg\nX=1' ]
}

@test "0: build arguments are unchanged" {
	run build_args_with SIMULATE_NEGATIVO17_OUTAGE=0
	[ "$status" -eq 0 ]
	[ "$output" = $'--build-arg\nX=1' ]
}

@test "1: negativo17.org points at loopback and the layer cache is off" {
	run build_args_with SIMULATE_NEGATIVO17_OUTAGE=1
	[ "$status" -eq 0 ]
	[[ "$output" == *$'--add-host\nnegativo17.org:127.0.0.1'* ]]
	[[ "$output" == *"--no-cache"* ]]
}
