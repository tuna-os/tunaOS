#!/usr/bin/env bash
# Rebind the live and hardware overlays of every cell promote-stable.yml wrote.
#
# RFC 018: the bare :<flavor> tag is the :stable ring and only promote-stable.yml
# moves it. Promote in reusable-build-image.yml writes it only for a cell that
# has none, so an existing cell's overlays are no longer rebound there. This
# runs after `promote-stable.py apply` and reads its --results file.
#
# A cell is rebound only when its row has written=true (status PROMOTED or
# ROLLED BACK). SKIPPED and FAILED rows wrote no complete stable set and are
# left alone. A dry run writes no plan, so apply never runs and no file exists.
#
# For each written cell it runs scripts/dispatch-live-overlay.sh and
# scripts/dispatch-hardware-overlays.sh with PROMOTED=true and the bare-tag
# index digest apply verified. One cell's failure does not stop the next;
# the exit status is 1 when any dispatch failed.
#
# Usage: rebind-promoted-overlays.sh <results.json>
# Environment: EVENT_NAME, REPOSITORY, REF, GH_TOKEN (actions: write); GH optional.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

results="${1:?usage: rebind-promoted-overlays.sh <results.json>}"
: "${EVENT_NAME:?}" "${REPOSITORY:?}" "${REF:?}"
[[ -f "$results" ]] || { echo "rebind: no ${results}; nothing was written"; exit 0; }

failed=0
while IFS=$'\t' read -r cell variant flavor image tag digest; do
	echo "::group::rebind overlays of ${cell}"
	if [[ -z "$variant" || -z "$flavor" || -z "$image" || -z "$tag" ]]; then
		echo "::error::${cell}: the results row lacks variant/flavor/image/tag; its overlays stay on the previous base" >&2
		failed=1
		echo "::endgroup::"
		continue
	fi
	for script in dispatch-live-overlay.sh dispatch-hardware-overlays.sh; do
		PROMOTED=true BASE_INDEX_DIGEST="$digest" VARIANT="$variant" FLAVOR="$flavor" \
			IMAGE_NAME="$image" IMAGE_TAG="$tag" \
			bash "scripts/${script}" || failed=1
	done
	echo "::endgroup::"
done < <(jq -r '.cells[] | select(.written == true)
	| [.cell, .variant, .flavor, .image, .tag, .digest] | @tsv' "$results")
exit "$failed"
