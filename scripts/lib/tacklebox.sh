#!/usr/bin/env bash
# Tacklebox acquisition and execution helpers.
#
# This library is sourced by common.sh as a compatibility facade. It must not
# change shell options or the caller's working directory.

# Resolve tacklebox (the published container image by default, or a pinned
# source build when TACKLEBOX_FROM_SOURCE=1) and build the ISO described by
# <recipe_file>. Shared by build-iso-tacklebox.sh (single flavor) and
# build-iso-group.sh (grouped dedup). Must run as root — tacklebox needs
# loopback + sgdisk + mkfs.
#
# Usage: tunaos_run_tacklebox <recipe_file> <out_dir> <iso_out> [build-arg...]
#
# Extra arguments go to `tacklebox build` after the fixed ones, e.g.
# `--x13s-live <manifest>`. A path among them must be under <out_dir>, the
# only host directory the container path mounts besides the recipe.
tunaos_run_tacklebox() {
	local recipe_file="${1:?recipe_file required}"
	local out_dir="${2:?out_dir required}"
	local iso_out="${3:?iso_out required}"
	shift 3
	# Tacklebox currently reports a live-customize phase only as
	# "running N script(s)". If a nested operation stalls, the surrounding
	# 90-minute Actions job used to end as a bare cancellation with neither an
	# actionable error nor its later diagnostic steps (#1772). Bound the whole
	# invocation below that job limit so the failure says what happened and the
	# workflow still has time to upload its evidence. Workflows with a reviewed
	# longer budget may override this, but an unbounded value is never accepted.
	local timeout_seconds="${TUNAOS_TACKLEBOX_TIMEOUT_SECONDS:-4800}"
	[[ "$timeout_seconds" =~ ^[1-9][0-9]*$ ]] || {
		echo "ERROR: TUNAOS_TACKLEBOX_TIMEOUT_SECONDS must be a positive integer" >&2
		return 2
	}

	# Without --verbose tacklebox's runner.DefaultRun discards the squash
	# script's stdout, so `selinux-pseudo failed`, `mksquashfs -pf rejected`
	# and `selinux pseudo file:` never reach the log and the reason a live root
	# is unlabelled cannot be read (failure-catalog row 277, run 51741469765).
	# `tacklebox build --verbose` exists at the pins d5324fb and 2f57899. On by
	# default in GitHub Actions, off elsewhere; 0 or 1 only. Only an unset
	# knob takes the default; an empty value is rejected.
	local verbose_default=0
	[[ "${GITHUB_ACTIONS:-}" == "true" ]] && verbose_default=1
	local tacklebox_verbose="${TUNAOS_TACKLEBOX_VERBOSE-$verbose_default}"
	[[ "$tacklebox_verbose" =~ ^[01]$ ]] || {
		echo "ERROR: TUNAOS_TACKLEBOX_VERBOSE must be 0 or 1 (got '${tacklebox_verbose}')" >&2
		return 2
	}

	local tacklebox_image="${TACKLEBOX_IMAGE:-ghcr.io/tuna-os/tacklebox:latest}"
	local from_source="${TACKLEBOX_FROM_SOURCE:-0}"

	# Tacklebox defaults its post-customize `podman commit` to 600 seconds.
	# skipjack:xfce and marlin:gnome/kde CI builds ended that commit at exactly
	# 600.0s, with native overlay storage too (tunaOS#1893), so give it 30
	# minutes; the outer deadline above still catches a real wedge. Validate
	# here because tacklebox silently falls back to 600 on a value it cannot
	# parse. Keep it local so the caller's environment is unchanged after the
	# function returns, and export it so both the host binary and the container
	# forwarding below receive the same value.
	local TBOX_CUSTOMIZE_COMMIT_TIMEOUT="${TBOX_CUSTOMIZE_COMMIT_TIMEOUT:-1800}"
	[[ "$TBOX_CUSTOMIZE_COMMIT_TIMEOUT" =~ ^(0|[1-9][0-9]*)$ ]] || {
		echo "ERROR: TBOX_CUSTOMIZE_COMMIT_TIMEOUT must be a non-negative integer" \
			"(got '${TBOX_CUSTOMIZE_COMMIT_TIMEOUT}'); 0 disables the inner deadline" >&2
		return 2
	}
	export TBOX_CUSTOMIZE_COMMIT_TIMEOUT

	# The live baseline runs `flatpak preinstall` for the image's declared apps.
	# FlatPark apps such as org.tunaos.compass carry extra data, so flatpak runs
	# their apply_extra step under bwrap, and the customize container cannot
	# start it: "bwrap: Failed to make / slave: Permission denied". The step
	# then stops the whole ISO build. Skip it by default; the installed system
	# still preinstalls the declared apps on its own. A caller can set
	# TBOX_FLATPAK_PREINSTALL=1 to try the step again. Local, like the timeout
	# above, so the caller's environment is unchanged.
	local TBOX_FLATPAK_PREINSTALL="${TBOX_FLATPAK_PREINSTALL:-0}"
	export TBOX_FLATPAK_PREINSTALL

	# Make the two execution paths agree about the environment.
	#
	# The host-binary path (TACKLEBOX_FROM_SOURCE=1) runs tacklebox as an
	# ordinary child process, so it inherits every exported TBOX_* knob. The
	# container path does not: `podman run <image>` starts from the image's own
	# environment and drops the caller's. weekly-desktop-screenshots.yml lost a
	# debugging cycle to exactly that with TBOX_CUSTOMIZE_NETWORK=host. Forward
	# the exported TBOX_* names explicitly so a knob set for a build takes effect
	# however tacklebox runs (tunaOS#2034).
	#
	# The filter matches the prefix and nothing else. tunaOS does not need to
	# know which knobs tacklebox understands, so a knob added there reaches it
	# with no change on this side. That includes the commit deadline above,
	# added upstream in tuna-os/tacklebox#300 for tunaOS#2034.
	#
	# Not --env-host: that hands the container the runner's entire
	# environment, GITHUB_TOKEN and registry credentials included.
	local -a tbox_env=() tbox_names=()
	local _tbox_name
	for _tbox_name in $(compgen -e); do
		[[ "$_tbox_name" == TBOX_* ]] || continue
		tbox_env+=(--env "${_tbox_name}=${!_tbox_name}")
		tbox_names+=("${_tbox_name}=${!_tbox_name}")
	done

	local -a tb
	if [[ "$from_source" == "1" ]]; then
		# Pin the source SHA so CI doesn't silently track a moving HEAD.
		local sha cache bin
		# Read the pin relative to this file, not the working directory, and
		# keep no literal fallback: it goes stale behind the pin (tunaOS#6242).
		sha="${TACKLEBOX_SHA:-$(grep '^\s*tacklebox:' "$(dirname "${BASH_SOURCE[0]}")/../../image-versions.yaml" | sed 's/.*"\(.*\)".*/\1/' || true)}"
		[[ -n "$sha" ]] || {
			echo "ERROR: no tacklebox pin in image-versions.yaml and TACKLEBOX_SHA is unset" >&2
			return 1
		}
		cache="${TACKLEBOX_CACHE:-/var/cache/tunaos/tacklebox}"
		bin="${cache}/tacklebox"

		if [[ ! -x "$bin" ]] || [[ "$("$bin" version 2>/dev/null || echo)" != *"$sha"* ]]; then
			echo "==> Building tacklebox @ ${sha}..." >&2
			mkdir -p "$cache"
			(
				cd "$cache" || exit 1
				# GitHub answers an anonymous clone with a transient 403 or 5xx
				# now and then. Skipjack's cosmic ISO died on one in run
				# 47559152674 while the other ISOs of the same run cloned fine,
				# so retry before failing the ISO.
				local _attempt
				for _attempt in 1 2 3; do
					# A checkout with no valid HEAD (a clone cut off part way,
					# here or in an earlier build) is emptied whole: git clone
					# refuses a non-empty directory, and the cache also holds
					# the last built binary.
					if [[ -d .git ]] && ! git rev-parse --verify --quiet HEAD >/dev/null; then
						find . -mindepth 1 -delete
					fi
					if [[ ! -d .git ]]; then
						find . -mindepth 1 -delete
						git clone --quiet https://github.com/tuna-os/tacklebox.git . && break
					else
						git fetch --quiet origin && break
					fi
					if [[ "$_attempt" -eq 3 ]]; then
						echo "ERROR: could not fetch tuna-os/tacklebox after 3 attempts" >&2
						exit 1
					fi
					echo "==> tacklebox fetch failed (attempt ${_attempt}/3); retrying in $((_attempt * 20))s" >&2
					sleep $((_attempt * 20))
				done
				git -c advice.detachedHead=false checkout --quiet "$sha"
				local go_bin=""
				for g in /home/linuxbrew/.linuxbrew/bin/go /usr/bin/go go; do
					if command -v "$g" &>/dev/null; then
						go_bin="$g"
						break
					fi
				done
				if [[ -z "$go_bin" ]]; then
					echo "ERROR: go not found; install go 1.22+ to build tacklebox" >&2
					exit 1
				fi
				"$go_bin" build -o tacklebox ./cmd/tacklebox
			)
		fi
		[[ -x "$bin" ]] || {
			echo "ERROR: tacklebox binary missing after build" >&2
			return 1
		}
		tb=("$bin")
	else
		echo "==> Using tacklebox image: ${tacklebox_image}" >&2
		podman pull "$tacklebox_image" >/dev/null
		tb=(podman run --rm --privileged
			--security-opt label=disable
			-v /var/lib/containers:/var/lib/containers
			-v /dev:/dev
			-v "$(realpath "$out_dir"):$(realpath "$out_dir")"
			-v "$(realpath "$recipe_file"):$(realpath "$recipe_file"):ro"
			"${tbox_env[@]}"
			"$tacklebox_image")
	fi

	# Say which knobs are in play on either path: on the host path the
	# inheritance is invisible, and a knob that was never set is the first thing
	# to check when a build behaves as though it were unset. Values are logged,
	# so the TBOX_ prefix must never carry a secret.
	if ((${#tbox_names[@]})); then
		echo "==> Tacklebox environment: ${tbox_names[*]}" >&2
	fi

	local -a build_cmd=("${tb[@]}" build "$(realpath "$recipe_file")"
	--iso "$(realpath "$iso_out")"
	--output-base "$(realpath "$out_dir")"
	--yes)
	[[ "$tacklebox_verbose" == "1" ]] && build_cmd+=(--verbose)
	build_cmd+=("$@")

	echo "==> Running tacklebox with a ${timeout_seconds}s deadline" >&2
	if timeout --foreground --kill-after=120 "$timeout_seconds" "${build_cmd[@]}"; then
		return 0
	else
		local rc=$?
		if [[ "$rc" -eq 124 || "$rc" -eq 137 ]]; then
			echo "::error::tacklebox exceeded its ${timeout_seconds}s deadline; " \
				"see tunaOS#1772 and the workflow diagnostics below" >&2
			podman ps -a 2>&1 || true
		fi
		return "$rc"
	fi
}

# tunaos_run_tacklebox, plus a short failure report (tunaOS#6175). The
# offline-payload verify error is one long line with skopeo's reason at its
# END, and the job log excerpt cut it off (run 51732171348). Same arguments
# and exit status; a successful build prints nothing extra.
tunaos_run_tacklebox_reported() {
	local out_dir="${2:?out_dir required}"
	local log rc errexit=0 self="$BASHPID" sentinel stream
	# Without a log there is nothing to report from.
	if ! log="$(mktemp "${TMPDIR:-/tmp}/tbox-log-XXXXXX")"; then
		tunaos_run_tacklebox "$@"
		return
	fi
	# Not `runner | tee`: tee waits for every holder of the pipe, and a child
	# that outlives tacklebox or its deadline (mksquashfs, podman) then hangs
	# the job. The runner writes to the log and tail follows it until the
	# sentinel is gone, which is when the runner returns or this shell dies.
	# ($self: $BASHPID on a background command line is the child's own.)
	tail -f /dev/null -s 0.2 --pid="$self" &
	sentinel=$!
	tail -n +1 -f -s 0.2 --pid="$sentinel" "$log" &
	stream=$!
	[[ $- == *e* ]] && errexit=1
	# Not `runner || rc=$?`: that switches errexit off inside the runner. The
	# runner stays in the foreground: a background job ignores SIGINT.
	set +e
	(
		((errexit)) && set -e
		tunaos_run_tacklebox "$@"
	) >>"$log" 2>&1
	rc=$?
	# Reap the sentinel first: tail --pid counts a zombie as alive.
	# SIGKILL: a fast runner gets here before the child has exec'd tail, and a
	# SIGTERM then runs the caller's EXIT trap in it and does not stop it.
	kill -KILL "$sentinel"
	wait "$sentinel" 2>/dev/null
	wait "$stream"
	((errexit)) && set -e
	if ((rc != 0)); then
		# A workflow command is only read at the start of a line.
		[[ -z "$(tail -c 1 "$log")" ]] || echo
		# A broken report must not replace the build's exit status.
		_tunaos_report_tacklebox_failure "$log" "$out_dir" || true
	fi
	rm -f "$log"
	return "$rc"
}

# Print the end of the last `Error:` block (or the last lines when there is
# none) as at most 8 annotations of at most 300 characters, then disk space.
_tunaos_report_tacklebox_failure() {
	local log="$1" out_dir="$2" start line
	start="$(grep -an '^Error:' "$log" | tail -n 1 | cut -d: -f1)"
	{
		if [[ -n "$start" ]]; then
			tail -n "+${start}" "$log"
		else
			tail -n 5 "$log"
		fi
	} | tr '\r' '\n' | grep -av '^[[:space:]]*$' | LC_ALL=C fold -b -w 300 | tail -n 8 |
		while IFS= read -r line || [[ -n "$line" ]]; do
			# The runner decodes %XX in a workflow command.
			printf '::error::%s\n' "${line//%/%25}"
		done
	df -h "$out_dir" /tmp || true
}
