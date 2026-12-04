#!/usr/bin/env bash
# Audit that every NVIDIA edition is actually downloadable.
#
# WHAT THIS USED TO CHECK, AND WHY IT NEVER PASSED
#
# The first version looked for a GitHub Release per flavor, tagged
# "<flavor>-<date>", carrying at least one asset. It was red on all 15 runs it
# ever had, because this repository does not publish ISOs that way:
#
#   * routine reusable-build-artifacts.yml callers publish to R2. The
#     emergency publish-isos.yml workflow owns a separate release job, so a
#     successful nightly nvidia ISO job only uploads to R2.
#   * The releases that do exist are per DESKTOP, not per flavor
#     (gnome-20260916, kde-20260916, ...), so no tag ever started with
#     "gnome-nvidia-".
#   * Every one of those releases carries 0 assets.
#
# A gate that cannot pass reports nothing. This one also asked about a flavor
# that does not exist: its hardcoded list named `gnome50-nvidia`, which is in
# no variant in .github/build-config.yml.
#
# WHAT IT CHECKS NOW
#
# The real channel. reusable-build-artifacts.yml publishes each ISO to
#
#   R2:<bucket>/live-isos/<variant>-<flavor>-latest.iso
#
# for linux/amd64, which is the documented download path users wget
# (docs/TESTING.md). This asserts that object exists for every NVIDIA cell the
# matrix says it builds.
#
# The flavor list is DERIVED from .github/build-config.yml rather than
# hardcoded, because the hardcoded one had already drifted away from reality
# and nobody noticed for 15 runs.
set -euo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
config="${TUNAOS_BUILD_CONFIG:-${repo_root}/.github/build-config.yml}"

command -v yq >/dev/null || {
	echo "FAIL: yq is required to read ${config}" >&2
	exit 1
}

# Credentials absent means this is a fork or a local run, not a fault to
# report. The upload step and prune-r2.yml both take the same line.
if [[ -z "${RCLONE_CONFIG_R2_ACCESS_KEY_ID:-}" || -z "${R2_BUCKET:-}" ]]; then
	echo "::notice::R2 credentials not configured; skipping the NVIDIA download audit."
	exit 0
fi

command -v rclone >/dev/null || {
	echo "FAIL: rclone is required to list R2" >&2
	exit 1
}

source "${repo_root}/scripts/lib/build-config.sh"
config="$(tunaos_build_config)"

# Every (variant, flavor) the matrix says ships an NVIDIA ISO.
mapfile -t cells < <(
	yq -o=json '.' "$config" |
		jq -r '.variants[]
        | .id as $v
        | .flavors[]
        | select(.build_image == true and .build_iso == true)
        | select(.id | test("nvidia"))
        | "\($v) \(.id)"'
)

if ((${#cells[@]} == 0)); then
	echo "FAIL: no NVIDIA ISO cells found in ${config}" >&2
	echo "Either the matrix stopped building them, or this query is wrong." >&2
	exit 1
fi

# Cut-over cells are served by the browser builder (iso.tunaos.org) and no
# longer upload to R2 (docs/r2-exit.md), so a missing live-isos object is the
# expected state for them. Drop them; keep auditing the cells that still
# publish to R2. The `-latest.iso` object is the linux/amd64 one.
config_json="$(mktemp)"
trap 'rm -f "$config_json"' EXIT
yq -o=json '.' "$config" >"$config_json"
mapfile -t cells < <(
	for cell in "${cells[@]}"; do
		read -r variant flavor <<<"$cell"
		jq -cn --arg v "$variant" --arg f "$flavor" \
			'{include: [{variant: $v, flavor: $f, platform: "linux/amd64"}]}' |
			python3 "${repo_root}/scripts/iso-delivery-policy.py" \
				--config-json "$config_json" annotate-target-matrix |
			jq -r --arg c "$cell" '.include[0] | select(.r2_cutover != true) | $c'
	done
)

if ((${#cells[@]} == 0)); then
	echo "::notice::every NVIDIA ISO cell is cut over to the browser builder; nothing left to audit in R2."
	exit 0
fi

# One listing, then look the names up locally. Per-object rclone calls would
# be one round trip per cell for no extra information.
listing="$(rclone lsf --files-only "R2:${R2_BUCKET}/live-isos/")"

fail=0
for cell in "${cells[@]}"; do
	read -r variant flavor <<<"$cell"
	want="${variant}-${flavor}-latest.iso"
	if grep -qxF "$want" <<<"$listing"; then
		echo "ok: ${want}"
	else
		echo "MISSING ${variant}:${flavor}: live-isos/${want} is not in R2" >&2
		fail=1
	fi
done

if ((fail)); then
	echo "NVIDIA DOWNLOAD AUDIT FAILED: an advertised NVIDIA edition has no ISO to download" >&2
	exit 1
fi

echo "NVIDIA DOWNLOAD AUDIT PASSED (${#cells[@]} cells)"
