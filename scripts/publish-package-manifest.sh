#!/usr/bin/env bash
# Extract installed package list from the built image and push as an ORAS
# artifact: the "Publish package manifest" step of `build_push` in
# .github/workflows/reusable-build-image.yml (tunaOS#3061).
#
# Required environment:
#   IMAGE_REGISTRY  registry host for the image
#   IMAGE_NAME      image name
#   DEFAULT_TAG     tag prefix
#   SAFE_PLATFORM   platform suffix, e.g. linux-amd64
# Optional environment:
#   IMAGE_DIGEST    sha256:... digest of the pushed platform image (attached as annotation when valid)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REF="${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}-${SAFE_PLATFORM}"
OUT="packages-${IMAGE_NAME}-${DEFAULT_TAG}-${SAFE_PLATFORM}.txt"

# The image is already in local storage from the push step, so this
# runs against local layers rather than pulling anything back.
# Every TunaOS base is covered: rpm (yellowfin/bonito/skipjack/
# albacore/sailfin), dpkg (flounder/grouper), pacman (marlin),
# portage (guppy).
#
# The dpkg format is `\${Package}`, escaped: the script below runs
# under the image's `sh`, which expands `"${Package}"` to empty
# inside double quotes. Unescaped, dpkg-query printed one tab per
# package, `sort -u` left 1 line, and every apt image published
# the marker below although its DB was present (tunaOS#5643).
sudo podman run --rm --entrypoint sh "$REF" -c '
  if   command -v rpm        >/dev/null 2>&1; then rpm -qa --qf "%{NAME}\t%{VERSION}-%{RELEASE}\n"
  elif command -v dpkg-query >/dev/null 2>&1; then dpkg-query -W -f "\${Package}\t\${Version}\n"
  elif command -v pacman     >/dev/null 2>&1; then pacman -Q | tr " " "\t"
  elif command -v qlist      >/dev/null 2>&1; then qlist -ICv
  else echo "UNKNOWN-PACKAGE-MANAGER" >&2; exit 1
  fi' | LC_ALL=C sort -u >"$OUT"

# An empty manifest is worse than none: it reads as "this edition has
# no packages" and would make a parity diff show everything missing.
#
# A bootc /var wipe takes any package DB kept under /var
# (tuna-os/tunaos-packages#135). The apt bases relocate theirs to
# /usr/lib/sysimage/dpkg (Containerfile.debian, bootc/mount-system.sh)
# and link /var/lib/dpkg to it, so a marker from an apt image now
# means a broken query, not a missing DB (tunaOS#5643).
COUNT=$(wc -l <"$OUT")
if [ "$COUNT" -lt 20 ]; then
	echo "::warning::${REF} reported only ${COUNT} packages — the package database is likely absent (see tunaos-packages#135). Publishing a marker instead of an empty manifest."
	printf '# NO PACKAGE DATABASE IN IMAGE\n# %s\n# see https://github.com/tuna-os/tunaos-packages/issues/135\n' "$REF" >"$OUT"
fi

echo "${COUNT} packages recorded for ${REF}"
head -3 "$OUT"

# oras is already used elsewhere in this pipeline for toolchain
# payloads. The .packages suffix keeps it out of the image tag
# namespace while staying trivially discoverable.
command -v oras >/dev/null 2>&1 || "${ROOT}/.github/scripts/install-oras.sh" 1.2.0 amd64
# io.tunaos.image.digest names the pushed platform image these
# packages were read from, so scripts/package-parity.sh can record
# which image its verdict describes (tunaOS#3381).
annotation=()
if [[ "${IMAGE_DIGEST:-}" =~ ^sha256:[0-9a-f]{64}$ ]]; then
	annotation=(--annotation "io.tunaos.image.digest=${IMAGE_DIGEST}")
fi
oras push "${IMAGE_REGISTRY}/${IMAGE_NAME}:${DEFAULT_TAG}-${SAFE_PLATFORM}.packages" \
	--artifact-type application/vnd.tunaos.packages.v1 \
	"${annotation[@]}" \
	"${OUT}:text/plain"
