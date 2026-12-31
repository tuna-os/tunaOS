#!/usr/bin/env bash
# Copy each adoption snapshot that exists only as a workflow artifact into DEST.
#
# Usage: collect-adoption-snapshots.sh DEST
#
# The November (run 41321570389) and December (run 46822998727) 2026 runs
# passed, but nothing moved their artifacts into the repository, and an artifact
# expires after 90 days. This reads every successful scheduled run, not only the
# current one, so a month whose pull request did not merge comes back the next
# time. A file that DEST already has is never changed.
set -euo pipefail

DEST="${1:?usage: collect-adoption-snapshots.sh DEST}"
REPO="${GITHUB_REPOSITORY:?GITHUB_REPOSITORY is not set}"
WORK="$(mktemp -d)"
trap 'rm -rf -- "${WORK}"' EXIT

runs="$(gh api "repos/${REPO}/actions/workflows/adoption-metrics.yml/runs?event=schedule&status=success&per_page=12" \
	--jq '.workflow_runs[].id')"

# The current run has no conclusion yet, so the query above does not list it.
mkdir -p "${DEST}"
for run in ${GITHUB_RUN_ID:-} ${runs}; do
	name="adoption-snapshot-${run}"
	found="$(gh api "repos/${REPO}/actions/runs/${run}/artifacts?name=${name}" \
		--jq '[.artifacts[] | select(.expired == false)] | length')"
	[[ "${found}" != 0 ]] || continue
	gh run download "${run}" --repo "${REPO}" --name "${name}" --dir "${WORK}/${run}"
	for file in "${WORK}/${run}"/*; do
		base="${file##*/}"
		[[ "${base}" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}\.(md|json)$ ]] || continue
		[[ -e "${DEST}/${base}" ]] && continue
		cp -- "${file}" "${DEST}/${base}"
		echo "added ${base} from run ${run}"
	done
done
