#!/usr/bin/env bash
# package-parity.sh — diff the installed package sets of two TunaOS editions.
#
#   scripts/package-parity.sh yellowfin:gnome albacore:gnome
#   scripts/package-parity.sh marlin:base marlin:kde
#   scripts/package-parity.sh --audit gnome        # every variant, one desktop
#
# Answers "is this edition missing packages, or is it just built differently?"
# — which image size cannot. A size audit of all 37 editions
# (tuna-os/tunaos-packages#133) flagged 24 as suspect and was wrong about the
# EL-family XFCE rows: those ship a lean XFCE *Wayland* stack (xfwl4 +
# greetd), legitimately much smaller than Fedora's X11 XFCE. The same audit
# was right about marlin:kde — 338 packages against its base's 480, and zero
# KDE packages. Only a package list separates those two cases.
#
# Reads the .packages OCI artifact published beside each image by
# reusable-build-image.yml. Falls back to querying the image directly when an
# edition predates that (or the publish step was skipped), which costs a pull.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/build-config.sh
source "${SCRIPT_DIR}/lib/build-config.sh"
# shellcheck source=lib/publish-destination.sh
source "${SCRIPT_DIR}/lib/publish-destination.sh"
# shellcheck source=lib/platform-digest.sh
source "${SCRIPT_DIR}/lib/platform-digest.sh"
BUILD_CONFIG="$(tunaos_build_config)"

# TUNA_REGISTRY overrides; otherwise the destination this repository publishes
# to ([build.publish] in tunaos.toml, else ghcr.io/<owner>).
read -r _registry _namespace < <(tunaos_publish_destination "$BUILD_CONFIG")
REGISTRY="${TUNA_REGISTRY:-${_registry}/${_namespace}}"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/tuna-parity"
mkdir -p "$CACHE"

die() {
	echo "package-parity: $*" >&2
	exit 1
}

# NAME<TAB>VERSION of every package in image <img>, sorted, read by running
# the image. PODMAN overrides the runtime ("sudo podman" for an image pulled
# into root's store, as the build's Desktop contract job does).
query_image() {
	local img="$1" podman
	read -r -a podman <<<"${PODMAN:-podman}"
	command -v "${podman[-1]}" >/dev/null || die "podman needed to query $img"
	"${podman[@]}" run --rm --entrypoint sh "$img" -c '
			if [ -s /usr/share/tunaos/packages.json ] && grep -q "\"name\"" /usr/share/tunaos/packages.json; then
				if command -v jq >/dev/null 2>&1; then
					jq -r ".packages[] | [.name, (.version // \"\")] | @tsv" /usr/share/tunaos/packages.json
				elif command -v python3 >/dev/null 2>&1; then
					python3 -c "import json; [print(\"\t\".join((p[\"name\"], p.get(\"version\") or \"\"))) for p in json.load(open(\"/usr/share/tunaos/packages.json\")).get(\"packages\", [])]"
				fi
			elif command -v rpm        >/dev/null 2>&1; then rpm -qa --qf "%{NAME}\t%{VERSION}-%{RELEASE}\n"
			elif command -v dpkg-query >/dev/null 2>&1; then dpkg-query -W -f "\${Package}\t\${Version}\n"
			elif command -v pacman     >/dev/null 2>&1; then pacman -Q | tr " " "\t"
			elif command -v qlist      >/dev/null 2>&1; then qlist -ICv
			elif [ -s /lib/apk/db/installed ]; then
				awk -F: "/^P:/{n=\$2} /^V:/{print n \"\\t\" \$2}" /lib/apk/db/installed
			fi' 2>/dev/null | LC_ALL=C sort -u
}

# <name>:<tag> that <variant> <flavor> publishes under, by the rule every
# other consumer uses (scripts/published-image-ref.sh).
published_name() {
	local full
	full=$("${SCRIPT_DIR}/published-image-ref.sh" "$1" "$2") || return 1
	printf '%s\n' "${full##*/}"
}

# NAME<TAB>VERSION, sorted. Artifact first; image query only if we must.
# Beside the list, <list>.digest records "amd64=sha256:..." of the image the
# list describes, when that is known: the package artifact's
# io.tunaos.image.digest annotation (pinned by the artifact digest, so the
# annotation and the list come from one artifact), or the local image the
# fallback query ran. The parity baseline carries it as tested_digest so
# docs/MATRIX-STATUS.md can bind the verdict to the promoted image
# (tunaOS#3381).
fetch() {
	# Two statements on purpose: in `local a="$1" b="...${a}..."` bash expands
	# every word BEFORE the builtin assigns, so under `set -u` the second
	# assignment reads an unbound variable and kills the script.
	local ref="$1" img
	local out="$CACHE/${ref//[:\/]/_}.txt"
	local digest_file="${out%.txt}.digest"
	if [[ -s "$out" && -z "${TUNA_PARITY_REFRESH:-}" ]]; then
		echo "$out"
		return
	fi
	rm -f "$digest_file"
	if [[ "$ref" == */* ]]; then
		# A full image reference (an upstream anchor like
		# ghcr.io/ublue-os/bluefin:lts). No .packages artifact convention to
		# try — query the image itself.
		img="$ref"
	else
		# A variant id is not always its published name: flounder-sid ships as
		# flounder:<flavor>-sid. Reading flounder-sid:<flavor> measured a
		# repository last pushed 2026-07-13, with no artifact (tunaOS#5840).
		local published
		published=$(published_name "${ref%%:*}" "${ref##*:}") || die "cannot resolve the published name of $ref"
		local repo="${published%%:*}" tag="${published##*:}"
		local artifact="${REGISTRY}/${repo}:${tag}-linux-amd64.packages"
		local pinned="$artifact" artifact_digest image_digest
		img="${REGISTRY}/${repo}:${tag}"
		if command -v oras >/dev/null; then
			artifact_digest=$(oras manifest fetch --descriptor "$artifact" 2>/dev/null |
				jq -r '.digest // empty' 2>/dev/null || true)
			if [[ "$artifact_digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
				pinned="${REGISTRY}/${repo}@${artifact_digest}"
			fi
			if oras pull "$pinned" -o "$CACHE/pull" >/dev/null 2>&1; then
				mv "$CACHE"/pull/packages-*.txt "$out" 2>/dev/null || true
				if [[ "$pinned" == *@* ]]; then
					image_digest=$(oras manifest fetch "$pinned" 2>/dev/null |
						jq -r '.annotations["io.tunaos.image.digest"] // empty' 2>/dev/null || true)
					if [[ "$image_digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
						printf 'amd64=%s\n' "$image_digest" >"$digest_file"
					fi
				fi
				# An artifact without the annotation (pushed before the build
				# recorded it, or with an empty IMAGE_DIGEST) left parity
				# digest-unknown, which the matrix does not count
				# (wolffish:kde, tunaOS#5817). The build pushes the platform
				# image at <tag>-linux-amd64 beside its .packages artifact, so
				# the registry names the image the list was published with.
				if [[ ! -s "$digest_file" ]]; then
					image_digest=$(oras manifest fetch --descriptor "${REGISTRY}/${repo}:${tag}-linux-amd64" 2>/dev/null |
						jq -r '.digest // empty' 2>/dev/null || true)
					if [[ "$image_digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
						printf 'amd64=%s\n' "$image_digest" >"$digest_file"
					fi
				fi
			fi
		fi
	fi
	# A marker-only artifact (apt images published one before #5643's fix, and
	# the flounder-sid cells still carry it) names no package: measuring it
	# leaves the cell "unmeasured" forever. Query the image instead, and keep
	# the marker only when the image answers nothing either.
	local marker=""
	if [[ -s "$out" && "$ref" != */* ]] && ! grep -qv '^#' "$out"; then
		marker="$CACHE/${ref//[:\/]/_}.marker"
		mv "$out" "$marker"
		rm -f "$digest_file"
	fi
	if [[ ! -s "$out" ]]; then
		echo "  (no published manifest for $ref — querying the image)" >&2
		query_image "$img" >"$out"
		if [[ -s "$out" ]] && image_digest=$(platform_manifest_digest "$img" linux/amd64 2>/dev/null); then
			printf 'amd64=%s\n' "$image_digest" >"$digest_file"
		fi
	fi
	if [[ -n "$marker" ]]; then
		if [[ -s "$out" ]] && grep -qv '^#' "$out"; then
			rm -f "$marker"
		else
			mv "$marker" "$out"
			rm -f "$digest_file"
		fi
	fi
	[[ -s "$out" ]] || die "could not obtain a package list for $ref"
	echo "$out"
}

# Package names in list <file>. Comment lines are skipped: an image with no
# package database publishes a "# NO PACKAGE DATABASE IN IMAGE" marker in
# place of its list (reusable-build-image.yml), which names no package.
# A marker-only list names nothing: grep then exits 1, which pipefail and
# set -e turned into a silent exit of the whole --audit at gurnard:base
# (Package Parity runs 47930091284 and 48157818291, tunaOS#5573).
names() { { grep -v '^#' "$1" || true; } | cut -f1 | LC_ALL=C sort -u; }

# The audit's verdict for a desktop that adds <delta> packages over its base.
parity_verdict() {
	local delta="$1"
	if ((delta <= 0)); then
		echo "BROKEN: no more packages than base"
	elif ((delta < 25)); then
		echo "suspect: only $delta added"
	else
		echo "ok"
	fi
}

# One desktop image that is not published yet, against its variant's
# published base: the --audit verdict for a build's -candidate, so the
# Desktop contract job can record parity for the exact image Promote then
# publishes (docs/MATRIX-STATUS.md binds parity to the promoted digest, and
# the daily audit reads the bare tags, which a nightly rebuild has usually
# moved by the time the board is generated). Prints "<ok|broken|suspect>
# <delta>"; exits 1 when either package list cannot be read.
if [[ "${1:-}" == "--image" ]]; then
	v="${2:?usage: --image <variant> <desktop> <image-ref>}"
	de="${3:?usage: --image <variant> <desktop> <image-ref>}"
	img="${4:?usage: --image <variant> <desktop> <image-ref>}"
	b=$(fetch "$v:base") || exit 1
	# A marker-only base (no package database) is no baseline: comparing
	# against it would call any candidate "ok".
	[[ -n "$(names "$b")" ]] || die "$v:base publishes no package list to compare against"
	d="$CACHE/candidate-${v}-${de}.txt"
	query_image "$img" >"$d"
	[[ -n "$(names "$d")" ]] || die "could not read a package list from $img"
	delta=$(($(names "$d" | wc -l) - $(names "$b" | wc -l)))
	verdict="$(parity_verdict "$delta")"
	echo "  ${v}:${de} $(names "$d" | wc -l) packages over base's $(names "$b" | wc -l): ${verdict}" >&2
	case "$verdict" in
	ok) echo "ok ${delta}" ;;
	BROKEN*) echo "broken ${delta}" ;;
	*) echo "suspect ${delta}" ;;
	esac
	exit 0
fi

# One desktop across every variant: the shape that exposes a build applying
# no desktop at all, which is what marlin's kde/cosmic/niri/xfce do.
if [[ "${1:-}" == "--audit" ]]; then
	de="${2:?usage: --audit <desktop>}"
	# The variant roster comes from .github/build-config.yml (resolved through
	# lib/build-config.sh, so TUNAOS_BUILD_CONFIG can relocate it) when
	# available, so the audit cannot silently omit a variant the factory
	# declares (bonito-rawhide, flounder-sid and gurnard were missing from the
	# old hardcoded list — exactly the absence-of-evidence hole this repo keeps
	# refusing to dig). The literal list below is only the no-yq fallback.
	# Kept in step with .github/build-config.yml by
	# tests/test_package_parity_is_scheduled.py, which fails when the two
	# disagree: the last time this list was hand-maintained it silently
	# dropped five declared variants (wahoo, hummingbird, bonito-rawhide,
	# gurnard, flounder-sid) and the audit reported on nine of fourteen
	# while looking complete.
	variants=(yellowfin albacore skipjack wahoo bonito hummingbird sailfin guppy bonito-rawhide grouper stingray wolffish marlin flounder flounder-sid)
	if command -v yq >/dev/null && [[ -f "$BUILD_CONFIG" ]]; then
		mapfile -t variants < <(yq -r '.variants[].id' "$BUILD_CONFIG")
	fi
	# PARITY_JSON: append one JSON object per audited cell — the machine
	# output the scheduled workflow collates for the scoreboard (W6).
	emit_json() {
		[[ -n "${PARITY_JSON:-}" ]] || return 0
		jq -nc --arg cell "$1" --arg verdict "$2" --argjson delta "$3" \
			--arg tested_digest "${4:-}" \
			'{cell:$cell,verdict:$verdict,delta:$delta,tested_digest:$tested_digest}' >>"$PARITY_JSON"
	}
	printf '%-12s %8s %8s %9s   %s\n' variant base "$de" delta verdict
	printf -- '-%.0s' {1..72}
	echo
	for v in "${variants[@]}"; do
		b=$(fetch "$v:base" 2>/dev/null) || {
			printf '%-12s   (no base)\n' "$v"
			emit_json "$v:$de" "unmeasured: no base manifest" 0
			continue
		}
		d=$(fetch "$v:$de" 2>/dev/null) || {
			emit_json "$v:$de" "unmeasured: no $de manifest" 0
			continue
		}
		nb=$(names "$b" | wc -l)
		nd=$(names "$d" | wc -l)
		# A marker-only list (tunaos-packages#135) is no measurement: a zero
		# base would call any desktop ok, a zero desktop would call it BROKEN.
		if ((nb == 0 || nd == 0)); then
			side=$([[ $nb -eq 0 ]] && echo base || echo "$de")
			printf '%-12s   (%s publishes no package list)\n' "$v" "$side"
			emit_json "$v:$de" "unmeasured: $side publishes no package list" 0
			continue
		fi
		delta=$((nd - nb))
		verdict="$(parity_verdict "$delta")"
		printf '%-12s %8d %8d %+9d   %s\n' "$v" "$nb" "$nd" "$delta" "$verdict"
		# The verdict is about the desktop image; its digest is what it tested.
		emit_json "$v:$de" "$verdict" "$delta" "$(cat "${d%.txt}.digest" 2>/dev/null || true)"
	done
	exit 0
fi

# Second W6 cadence: diff each mapped cell against its UPSTREAM reference
# (Bluefin/Aurora). The map lives in green-criteria.yml under the parity
# criterion — a reviewed declaration, like the boots scope, because only some
# variants have an upstream built from the same package universe. This mode
# MEASURES; it does not judge: the criterion stays advisory until the noise
# floor these numbers establish turns into per-variant thresholds.
if [[ "${1:-}" == "--upstream-audit" ]]; then
	criteria="${CRITERIA:-.github/green-criteria.yml}"
	command -v yq >/dev/null || die "--upstream-audit needs yq"
	[[ -f "$criteria" ]] || die "no criteria file at $criteria"
	mapfile -t pairs < <(yq -r '.criteria[] | select(.id == "parity")
		| .upstream_references // {} | to_entries[] | .key as $de
		| .value | to_entries[] | [$de, .key, .value] | @tsv' "$criteria")
	((${#pairs[@]} > 0)) || die "no upstream_references declared under the parity criterion"
	emit_upstream_json() {
		[[ -n "${PARITY_JSON:-}" ]] || return 0
		jq -nc --arg cell "$1" --arg upstream "$2" --arg verdict "$3" \
			--argjson missing "$4" --argjson extra "$5" \
			'{kind:"upstream",cell:$cell,upstream:$upstream,verdict:$verdict,missing:$missing,extra:$extra}' >>"$PARITY_JSON"
	}
	# Prefetch each unique upstream once and free the image immediately: three
	# variants share bluefin:lts, and a hosted runner cannot hold every
	# multi-GB reference image on disk at once. The package list stays cached.
	mapfile -t uprefs < <(printf '%s\n' "${pairs[@]}" | cut -f3 | LC_ALL=C sort -u)
	for upref in "${uprefs[@]}"; do
		# Subshell: die() inside fetch exits, and a missing upstream must
		# downgrade that cell to unmeasured, not kill the whole sweep.
		(fetch "$upref" >/dev/null) || echo "  (could not fetch upstream $upref)" >&2
		podman rmi -f "$upref" >/dev/null 2>&1 || true
	done
	printf '%-18s %-34s %6s %8s %8s %7s   %s\n' cell upstream ours theirs missing extra verdict
	printf -- '-%.0s' {1..100}
	echo
	for pair in "${pairs[@]}"; do
		IFS=$'\t' read -r de variant upref <<<"$pair"
		cell="$variant:$de"
		ours=$(fetch "$cell" 2>/dev/null) || {
			printf '%-18s %-34s   (no cell manifest)\n' "$cell" "$upref"
			emit_upstream_json "$cell" "$upref" "unmeasured: no cell manifest" 0 0
			continue
		}
		theirs=$(fetch "$upref" 2>/dev/null) || {
			printf '%-18s %-34s   (upstream unfetchable)\n' "$cell" "$upref"
			emit_upstream_json "$cell" "$upref" "unmeasured: upstream unfetchable" 0 0
			continue
		}
		n_ours=$(names "$ours" | wc -l)
		n_theirs=$(names "$theirs" | wc -l)
		missing=$(comm -13 <(names "$ours") <(names "$theirs") | wc -l)
		extra=$(comm -23 <(names "$ours") <(names "$theirs") | wc -l)
		printf '%-18s %-34s %6d %8d %8d %7d   %s\n' \
			"$cell" "$upref" "$n_ours" "$n_theirs" "$missing" "$extra" "measured"
		emit_upstream_json "$cell" "$upref" "measured" "$missing" "$extra"
	done
	exit 0
fi

A="${1:?usage: package-parity.sh <edition-a> <edition-b>}"
B="${2:?usage: package-parity.sh <edition-a> <edition-b>}"

fa=$(fetch "$A")
fb=$(fetch "$B")
na=$(names "$fa")
nb=$(names "$fb")

echo "=== $A: $(echo "$na" | wc -l) packages | $B: $(echo "$nb" | wc -l) packages"
echo
echo "--- only in $A ---"
comm -23 <(echo "$na") <(echo "$nb") | head -60
echo
echo "--- only in $B ---"
comm -13 <(echo "$na") <(echo "$nb") | head -60
echo
# Version skew matters for parity too, but is noise next to a missing set —
# summarise rather than dump.
common=$(comm -12 <(echo "$na") <(echo "$nb") | wc -l)
echo "--- $common packages in common ---"
