#!/usr/bin/env bats
# A failed ISO build repeats the END of tacklebox's error as annotations
# (tunaOS#6175): the log excerpt of run 51732171348 cut the line off before
# skopeo's own reason.

setup() {
	REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
}

# Run the helper under `set -euo pipefail` with the runner stubbed by $1.
_run_reported() {
	run bash -c '
		set -euo pipefail
		source "$1"
		eval "tunaos_run_tacklebox() { $2
		}"
		trap "echo caller-exit-trap" EXIT
		tunaos_run_tacklebox_reported "$3/recipe.json" "$3" "$3/test.iso"
		echo reached-after
	' _ "${REPO_ROOT}/scripts/lib/tacklebox.sh" "$1" "$BATS_TEST_TMPDIR"
}

_annotations() {
	grep '^::error::' <<<"$output"
}

@test "failure report: the tail of a very long single-line error is printed, status kept" {
	_run_reported '
		echo "[offline-store] verifying layers"
		printf "Error: verify offline payload: sh -c skopeo copy %s SKOPEO-REASON 100%%\n" "$(printf "x%.0s" {1..6000})" >&2
		return 7'
	[ "$status" -eq 7 ]
	[[ "$output" != *"reached-after"* ]]
	[[ "$output" == *"caller-exit-trap"* ]]
	[ "$(_annotations | wc -l)" -le 8 ]
	while IFS= read -r line; do
		line="${line#::error::}"
		line="${line//%25/%}"
		[ "${#line}" -le 300 ]
	done < <(_annotations)
	[[ "$(_annotations | tail -n 1)" == *"SKOPEO-REASON 100%25" ]]
	[[ "$output" == *"Filesystem"* ]]
}

@test "failure report: starts at the last Error: line and keeps the lines after it" {
	_run_reported '
		echo "Error: an earlier retried problem"
		echo "Error: final"
		echo "the reason"
		return 1'
	[ "$status" -eq 1 ]
	[ "$(_annotations)" = "$(printf "::error::Error: final\n::error::the reason")" ]
}

@test "failure report: without an Error: line the last lines are printed" {
	_run_reported '
		for i in $(seq 1 20); do echo "step $i"; done
		return 3'
	[ "$status" -eq 3 ]
	[ "$(_annotations | wc -l)" -le 8 ]
	[[ "$(_annotations | tail -n 1)" == "::error::step 20" ]]
}

@test "failure report: errexit still stops the runner at its first failed command" {
	_run_reported '
		false
		echo "ran past the failure"'
	[ "$status" -eq 1 ]
	[[ "$output" != *"ran past the failure"* ]]
}

@test "failure report: a successful build prints nothing extra" {
	_run_reported 'echo "Error: recovered"; echo built'
	[ "$status" -eq 0 ]
	[ "$output" = "$(printf 'Error: recovered\nbuilt\nreached-after\ncaller-exit-trap')" ]
}

@test "failure report: the single-ISO build script uses it" {
	grep -q '^tunaos_run_tacklebox_reported "\$RECIPE_FILE"' \
		"${REPO_ROOT}/scripts/build-iso-tacklebox.sh"
}
