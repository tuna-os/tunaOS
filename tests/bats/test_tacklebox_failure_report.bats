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

# A surviving grandchild of tacklebox (mksquashfs, podman) inherits its output.
# The deadline signals only the direct child, so the wait must not depend on
# that grandchild closing it.
@test "failure report: returns promptly when a child of the runner outlives it" {
	local start=$SECONDS
	_run_reported '
		sleep 30 3>&- &
		echo "Error: wedged"
		return 124'
	[ "$status" -eq 124 ]
	[ $((SECONDS - start)) -lt 15 ]
	[ "$(_annotations)" = "::error::Error: wedged" ]
}

@test "failure report: a successful build does not wait for a leftover child" {
	local start=$SECONDS
	_run_reported 'sleep 30 3>&- & echo built'
	[ "$status" -eq 0 ]
	[ $((SECONDS - start)) -lt 15 ]
	[ "$output" = "$(printf 'built\nreached-after\ncaller-exit-trap')" ]
}

@test "failure report: output is streamed while the runner is still running" {
	# The runner finishes only once its own first line reaches the caller.
	run timeout 20 bash -c '
		source "$1"
		seen="$2/seen"
		tunaos_run_tacklebox() {
			echo first
			until [[ -e "$seen" ]]; do sleep 0.1; done
		}
		tunaos_run_tacklebox_reported recipe "$2" iso |
			while IFS= read -r line; do echo "$line"; : >"$seen"; done
	' _ "${REPO_ROOT}/scripts/lib/tacklebox.sh" "$BATS_TEST_TMPDIR"
	[ "$status" -eq 0 ]
	[ "$output" = "first" ]
}

@test "failure report: an annotation starts on its own line after a cut-off last line" {
	_run_reported 'printf "Error: cut off mid-line"; return 1'
	[ "$status" -eq 1 ]
	[ "$(_annotations)" = "::error::Error: cut off mid-line" ]
}

@test "failure report: without a log file the runner still runs with its status" {
	mktemp() { return 1; }
	export -f mktemp
	_run_reported 'echo "Error: no log"; return 9'
	[ "$status" -eq 9 ]
	[[ "$output" == *"Error: no log"* ]]
	[[ "$output" == *"caller-exit-trap"* ]]
}

@test "failure report: a killed script leaves no follower behind" {
	TMPDIR="$BATS_TEST_TMPDIR" bash -c '
		source "$1"
		tunaos_run_tacklebox() { sleep 10; }
		tunaos_run_tacklebox_reported recipe "$2" iso
	' _ "${REPO_ROOT}/scripts/lib/tacklebox.sh" "$BATS_TEST_TMPDIR" >/dev/null 2>&1 3>&- &
	local script=$!
	sleep 1
	pgrep -f "tail .*${BATS_TEST_TMPDIR}/tbox-log-"
	kill -KILL "$script"
	sleep 2
	run pgrep -f "tail .*${BATS_TEST_TMPDIR}/tbox-log-"
	[ "$status" -eq 1 ]
}

@test "failure report: the single-ISO build script uses it" {
	grep -q '^tunaos_run_tacklebox_reported "\$RECIPE_FILE"' \
		"${REPO_ROOT}/scripts/build-iso-tacklebox.sh"
}

# A SIGTERM that reaches the sentinel's forked child before it execs tail runs
# the caller's EXIT trap there, and tail then survives it, so the helper waits
# for ever. A runner that returns at once under CPU load hits that window.
@test "failure report: a fast runner never runs the caller's trap twice or hangs" {
	cat >"$BATS_TEST_TMPDIR/fast.sh" <<'SCRIPT'
source "$1"
tunaos_run_tacklebox() { :; }
set -euo pipefail
trap "echo caller-exit-trap" EXIT
tunaos_run_tacklebox_reported recipe "$2" iso
SCRIPT
	export LIB="${REPO_ROOT}/scripts/lib/tacklebox.sh" TMPDIR="$BATS_TEST_TMPDIR"
	run bash -c '
		seq 1 1000 | xargs -P 48 -I{} bash -c '\''
			out="$(timeout 10 bash "$TMPDIR/fast.sh" "$LIB" "$TMPDIR" 2>&1)" &&
				[[ "$out" == caller-exit-trap ]] || echo "bad run {}"
		'\'''
	[ "$status" -eq 0 ]
	[ "$output" = "" ]
}
