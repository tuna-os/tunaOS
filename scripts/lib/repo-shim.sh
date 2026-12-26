#!/usr/bin/env bash
# Start (or join) the GHCR package shim for ISO builds.
# repo.tunaos.org is gone, so customize-live.sh installs packages through the
# shim on this host (docs/adr/0019-packages-from-ghcr.md). The shim stops once
# no PID registered in its users dir is alive, so builds share one. The users
# dir is fixed at /tmp, not under TMPDIR: callers with another TMPDIR reuse the
# running shim on port 8735 and must register in the dir it polls.
# Sets TUNA_REPO_SHIM_ADDR; callers export it into the customize wrapper.

tunaos_start_repo_shim() {
	local root="$1" port=8735 users="/tmp/ghcr-repo-shim.users"
	local log="${TMPDIR:-/tmp}/ghcr-repo-shim.$$.log" health
	health="http://127.0.0.1:${port}/healthz"
	mkdir -p "$users"
	: >"${users}/$$"
	if ! curl -fsS --max-time 2 "$health" >/dev/null 2>&1; then
		python3 "${root}/scripts/ghcr-repo-shim.py" --bind 0.0.0.0 --port "$port" \
			--pin-key "${root}/experiences/tuna/tideforge-public.gpg" --users-dir "$users" \
			>"$log" 2>&1 &
		local _
		for _ in $(seq 1 20); do
			curl -fsS --max-time 2 "$health" >/dev/null 2>&1 && break
			sleep 0.5
		done
		curl -fsS --max-time 2 "$health" >/dev/null 2>&1 || {
			cat "$log" >&2
			echo "ERROR: the GHCR package shim did not start" >&2
			return 1
		}
	fi
	TUNA_REPO_SHIM_ADDR="${TUNAOS_REPO_SHIM_HOST:-$(ip -4 route get 1.1.1.1 | awk '{for (i = 1; i < NF; i++) if ($i == "src") {print $(i + 1); exit}}')}"
	: "${TUNA_REPO_SHIM_ADDR:?no address for the GHCR package shim}"
}
