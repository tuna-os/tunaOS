#!/usr/bin/env bash
# Our installer on Rune for this desktop. Usage: build.sh OUTDIR
set -euo pipefail
exec "$(dirname "${BASH_SOURCE[0]}")/../rune/build.sh" pantheon "${1:?usage: build.sh OUTDIR}"
