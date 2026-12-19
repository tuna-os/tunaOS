#!/usr/bin/env bats
# scripts/package-parity.sh --image measures one unpublished desktop image
# against its variant's published base: the daily --audit verdict for a
# build's -candidate, recorded by the build's Desktop contract job so the
# matrix board can bind parity to the image Promote publishes.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"

setup() {
	export XDG_CACHE_HOME="${BATS_TEST_TMPDIR}/cache"
	mkdir -p "${XDG_CACHE_HOME}/tuna-parity" "${BATS_TEST_TMPDIR}/bin"
	# A published base of 100 packages, already fetched.
	for i in $(seq 1 100); do printf 'pkg%03d\t1\n' "$i"; done \
		>"${XDG_CACHE_HOME}/tuna-parity/bonito_base.txt"
	cat >"${BATS_TEST_TMPDIR}/bin/fakepodman" <<'STUB'
#!/bin/bash
echo "$*" >>"${FAKE_LOG}"
for i in $(seq 1 "${FAKE_COUNT}"); do printf 'pkg%03d\t1\n' "$i"; done
STUB
	chmod +x "${BATS_TEST_TMPDIR}/bin/fakepodman"
	export PODMAN="${BATS_TEST_TMPDIR}/bin/fakepodman"
	export FAKE_LOG="${BATS_TEST_TMPDIR}/podman.log"
}

_measure() {
	FAKE_COUNT="$1" run "${REPO_ROOT}/scripts/package-parity.sh" --image bonito gnome registry.example/bonito:gnome-candidate
}

@test "a desktop well over its base is ok, with its delta" {
	_measure 150
	[ "$status" -eq 0 ]
	[ "${lines[-1]}" = "ok 50" ]
	grep -q "run --rm --entrypoint sh registry.example/bonito:gnome-candidate" "$FAKE_LOG"
}

@test "a desktop adding fewer than 25 packages is suspect" {
	_measure 110
	[ "$status" -eq 0 ]
	[ "${lines[-1]}" = "suspect 10" ]
}

@test "a desktop with no more packages than its base is broken" {
	_measure 90
	[ "$status" -eq 0 ]
	[ "${lines[-1]}" = "broken -10" ]
}

@test "an image whose package list cannot be read is no verdict" {
	_measure 0
	[ "$status" -ne 0 ]
	[[ "$output" != *"ok "* && "$output" != *"broken "* ]]
}

@test "a base that publishes only the no-package-database marker is no verdict" {
	printf '# NO PACKAGE DATABASE IN IMAGE\n# ghcr.io/tuna-os/bonito:base\n# see tunaos-packages#135\n' \
		>"${XDG_CACHE_HOME}/tuna-parity/bonito_base.txt"
	_measure 150
	[ "$status" -ne 0 ]
	[[ "$output" != *"ok "* && "$output" != *"broken "* ]]
	[[ "$output" == *"no package list to compare against"* ]]
}
