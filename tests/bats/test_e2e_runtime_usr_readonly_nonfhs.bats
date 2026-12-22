#!/usr/bin/env bats
# NixOS composefs images carry /usr/lib only: /usr/bin does not exist there, so
# `test ! -w /usr/bin` passes vacuously whether or not /usr is writable. The
# "/usr is read-only" check must probe a path every base has (#5242).

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
SCRIPT="${REPO_ROOT}/build_scripts/checks/e2e-runtime-checks.sh"

@test "the /usr read-only check probes /usr, not a directory a non-FHS base lacks" {
	# Run the shipped line: stub check() to print the command it would run.
	block="$(grep -A1 '^check "/usr is read-only"' "$SCRIPT")"
	[ -n "$block" ]
	run bash -c 'check() { shift; printf "%s\n" "$*"; }; eval "$1"' _ "$block"
	[ "$status" -eq 0 ]
	[ "$output" = "test ! -w /usr" ]
}
