#!/usr/bin/env bash
# Start (or join) the GHCR package shim for ISO builds.
# repo.tunaos.org is gone, so customize-live.sh installs packages through the
# shim on this host (docs/adr/0019-packages-from-ghcr.md). The shim stops once
# no PID registered in its users dir is alive, so builds share one. The users
# dir defaults to /tmp, not under TMPDIR: callers with another TMPDIR reuse the
# running shim on port 8735 and must register in the dir it polls.
# TUNAOS_REPO_SHIM_USERS overrides the dir (tests, isolated hosts).
# Sets TUNA_REPO_SHIM_ADDR; callers export it into the customize wrapper.

# Root ISO builds and unprivileged `just build` share one users dir, so it is
# created world-writable with the sticky bit, like /tmp. Refuse a symlink or a
# dir owned by a third user, and create the PID file with noclobber (O_EXCL),
# which never follows a link planted at that name.
tunaos_register_repo_shim_user() {
	local users="$1" owner uid mode allowed=0 pid_file pid_owner
	while [[ "$users" == */ && "$users" != / ]]; do
		users="${users%/}"
	done
	if [[ "$users" != /* || "$users" == / || -L "$users" ]]; then
		echo "ERROR: the shim users dir must be an absolute path and not a symlink: ${users}" >&2
		return 1
	fi
	[[ -d "$users" ]] || mkdir -m 1777 "$users" 2>/dev/null || true
	if [[ ! -d "$users" || -L "$users" ]]; then
		echo "ERROR: ${users} is not a directory owned by root or by this user" >&2
		return 1
	fi
	uid="$(id -u)"
	owner="$(stat -c %u "$users" 2>/dev/null || true)"
	mode="$(stat -c %a "$users" 2>/dev/null || true)"
	if [[ "$owner" == 0 || "$owner" == "$uid" ]]; then
		allowed=1
	elif [[ "$uid" == 0 ]]; then
		if [[ -n "${SUDO_UID:-}" && "$owner" == "$SUDO_UID" ]] || [[ "$mode" == 1777 ]]; then
			allowed=1
		fi
	fi
	if [[ "$allowed" != 1 ]]; then
		echo "ERROR: ${users} is not a directory owned by root or by this user" >&2
		return 1
	fi
	# A dir an older build made with mode 0755 must admit the other user too.
	if [[ "$mode" != 1777 && ("$owner" == "$uid" || "$uid" == 0) ]]; then
		chmod 1777 "$users"
	fi
	pid_file="${users}/$$"
	rm -f -- "$pid_file" 2>/dev/null || true
	if ! (
		set -o noclobber
		: >"$pid_file"
	) 2>/dev/null; then
		pid_owner="$(stat -c %u "$pid_file" 2>/dev/null || true)"
		if [[ -L "$pid_file" || ! -f "$pid_file" || ("$pid_owner" != 0 && "$pid_owner" != "$uid") ]]; then
			echo "ERROR: cannot register PID $$ in ${users}" >&2
			return 1
		fi
	fi
	_TUNAOS_REPO_SHIM_PID_FILE="$pid_file"
}

tunaos_unregister_repo_shim_user() {
	[[ -n "${_TUNAOS_REPO_SHIM_PID_FILE:-}" ]] || return 0
	rm -f -- "$_TUNAOS_REPO_SHIM_PID_FILE" 2>/dev/null || true
}

tunaos_start_repo_shim() {
	local root="$1" port=8735 users="${TUNAOS_REPO_SHIM_USERS:-/tmp/ghcr-repo-shim.users}"
	local log="${TMPDIR:-/tmp}/ghcr-repo-shim.$$.log" health
	health="http://127.0.0.1:${port}/healthz"
	tunaos_register_repo_shim_user "$users" || return 1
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
