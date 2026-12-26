#!/usr/bin/env bash
# Read the runtime branding verdict corral-boot-gate.sh wrote and publish it.
# Extracted from the verify_boot job of reusable-build-image.yml (#3061).
set -euo pipefail

verdict="$(head -n1 verify-out/branding-verdict.txt 2>/dev/null || true)"
if [[ ! "$verdict" =~ ^status=(ok|fail|absent)\ failed=[A-Za-z0-9.,_-]+$ ]]; then
  verdict="status=absent failed=-"
fi
echo "verdict=${verdict}" >>"$GITHUB_OUTPUT"
{
  echo "### Runtime branding — ${verdict}"
  if [[ -f verify-out/branding-report.json ]]; then
    echo '```json'
    cat verify-out/branding-report.json
    echo '```'
  fi
} >>"$GITHUB_STEP_SUMMARY"
