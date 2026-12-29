#!/usr/bin/env bash
# Nix post-build-hook for build-icefish.yml: copy newly built store paths
# into the runner's file:// binary cache with zstd compression so subsequent
# CI runs can substitute them. Cache failures never fail the build.
set -uo pipefail

if [[ -z "${OUT_PATHS:-}" ]]; then
	exit 0
fi

# nix-daemon invokes post-build-hook with a minimal PATH that omits Nix.
for nix_bin in \
	/nix/var/nix/profiles/default/bin \
	"${HOME:-/root}/.nix-profile/bin" \
	/nix/var/nix/profiles/per-user/root/profile/bin; do
	if [[ -d "$nix_bin" && ":$PATH:" != *":$nix_bin:"* ]]; then
		PATH="$PATH:$nix_bin"
	fi
done
export PATH

if ! command -v nix >/dev/null 2>&1; then
	echo "nix-cache-hook: nix not found on PATH; skipping cache copy" >&2
	exit 0
fi

cache_dir="${NIX_CACHE_DIR:-}"
if [[ -z "$cache_dir" && -n "${RUNNER_TEMP:-}" ]]; then
	cache_dir="${RUNNER_TEMP}/nix-cache"
fi
if [[ -z "$cache_dir" ]]; then
	# nix-daemon clears RUNNER_TEMP from the hook environment; fall back to
	# the file:// substituter configured in nix.conf.
	for conf in ${NIX_CONF_FILES:-/etc/nix/nix.conf /etc/nix/nix.custom.conf}; do
		[[ -r "$conf" ]] || continue
		sub_uri=$(
			grep -E '^[[:space:]]*(extra-)?substituters[[:space:]]*=' "$conf" 2>/dev/null |
				grep -oE 'file://[^[:space:]?]+' 2>/dev/null |
				tail -n 1 || true
		)
		if [[ -n "$sub_uri" ]]; then
			cache_dir="${sub_uri#file://}"
		fi
	done
fi

if [[ -z "$cache_dir" || ! -d "$cache_dir" ]]; then
	exit 0
fi

is_skipped_artifact() {
	local path="$1"
	local name="${path##*/}"
	# Match whole suffixes and known output names, not substrings: imagemagick
	# and every systemd unit-*.target must stay cacheable.
	case "$name" in
	# flake.nix imageOf (<brand>-<name>-oci) and nixos-bootc's bootcImage.
	*-oci | *-nixos-bootc-image-*)
		return 0
		;;
	*.tar | *.tar.* | *.tarball | *.tgz | *.tbz2 | *.txz | *.tzst | *.iso | *.qcow2 | *.raw | *.img)
		return 0
		;;
	esac
	return 1
}

has_oversized_file() {
	local path="$1"
	local max_bytes=$((128 * 1024 * 1024))
	if [[ -f "$path" ]]; then
		local size
		size=$(stat -Lc%s "$path" 2>/dev/null || echo 0)
		((size > max_bytes)) && return 0
		return 1
	fi
	if [[ -d "$path" ]]; then
		local hit
		hit=$(find "$path" -type f -size +"${max_bytes}"c -print -quit 2>/dev/null || true)
		[[ -n "$hit" ]] && return 0
	fi
	return 1
}

copy_paths=()
read -ra out_arr <<<"$OUT_PATHS"
for out_path in "${out_arr[@]}"; do
	[[ -e "$out_path" ]] || continue
	if is_skipped_artifact "$out_path" || has_oversized_file "$out_path"; then
		continue
	fi
	copy_paths+=("$out_path")
done

if ((${#copy_paths[@]} == 0)); then
	exit 0
fi

if ! nix copy --no-recursive --to "file://${cache_dir}?compression=zstd" "${copy_paths[@]}" >&2; then
	echo "nix-cache-hook: warning: nix copy failed; ignoring cache error" >&2
fi

chmod -R a+rX "$cache_dir" 2>/dev/null || echo "nix-cache-hook: warning: chmod failed on $cache_dir" >&2
exit 0
