#!/usr/bin/env bash
# Verify the keyless cosign signature of each published sibling image, from
# the registry, with no credentials (tuna-os/tunaOS#5125).
#
# Usage: scripts/verify-sibling-signature.sh [--list] [<sibling-id>...]
#   No id: every sibling that has an `image` and a `workflow` in tunaos.toml.
#   --list: print "<id> <image:tag> <identity-regexp>" and exit (no network).
#
# The certificate must name the workflow file of the record, in the sibling
# repository, on any ref. The issuer is GitHub Actions. An empty
# DOCKER_CONFIG makes the pull anonymous: a private package fails here.
# Exit 0 only when every checked sibling verifies. Record the run id of the
# CI run (or the date of a local run) in installer-medium/docs/retire-path.md.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
issuer="https://token.actions.githubusercontent.com"

list_only=0
ids=()
for arg in "$@"; do
	case "$arg" in
	--list) list_only=1 ;;
	-h | --help)
		sed -n '2,13p' "${BASH_SOURCE[0]}"
		exit 0
		;;
	*) ids+=("$arg") ;;
	esac
done

# id, image:tag, identity regexp: one line per published sibling or disk image.
records="$(
	python3 -I - "$root" "${ids[@]}" <<'PY'
import os, pathlib, re, sys, tomllib

root = pathlib.Path(sys.argv[1])
with open(root / "tunaos.toml", "rb") as f:
    data = tomllib.load(f)
want = set(sys.argv[2:])
seen = set()

for s in data.get("sibling_images", []):
    if want and s["id"] not in want:
        continue
    seen.add(s["id"])
    if not (s.get("image") and s.get("workflow")):
        print(f"skip {s['id']} unpublished", file=sys.stderr)
        continue
    # An in-tree sibling (`path`, no `repo`) is built by a workflow of this
    # repository, so the certificate names this repository.
    repo = s.get("repo") or os.environ.get("GITHUB_REPOSITORY") or "tuna-os/tunaOS"
    ident = "^https://github.com/%s/\\.github/workflows/%s@.*$" % (
        re.escape(repo), re.escape(s["workflow"]))
    # One tag per desktop (Icefish) has no installer_tag: check the tag of
    # the first desktop.
    tag = s["desktops"][0].lower() if s.get("tag_per_desktop") else s.get("installer_tag", "latest")
    print(s["id"], f"{s['image']}:{tag}", ident)

for d in data.get("disk_images", []):
    did = d["id"]
    tags = [desktop.lower() for desktop in d.get("desktops", [])]
    tag_ids = [f"{did}:{t}" for t in tags]
    matched_tags = [t for t, tid in zip(tags, tag_ids) if not want or did in want or tid in want]
    if not matched_tags:
        continue
    if did in want:
        seen.add(did)
    for tid in tag_ids:
        if tid in want:
            seen.add(tid)
    publish_wf = f"{did}-publish.yml"
    if not (root / ".github" / "workflows" / publish_wf).is_file():
        print(f"skip {did} unpublished", file=sys.stderr)
        continue
    repo = os.environ.get("GITHUB_REPOSITORY") or "tuna-os/tunaOS"
    owner = repo.split("/")[0].lower()
    ident = "^https://github.com/%s/\\.github/workflows/%s@.*$" % (
        re.escape(repo), re.escape(publish_wf))
    for t in matched_tags:
        print(f"{did}:{t}", f"ghcr.io/{owner}/{did}:{t}", ident)

missing = want - seen
if missing:
    sys.exit("unknown sibling id: " + ", ".join(sorted(missing)))
PY
)"

if [[ -z "$records" ]]; then
	echo "no published sibling to verify" >&2
	exit 1
fi
if [[ $list_only -eq 1 ]]; then
	echo "$records"
	exit 0
fi

command -v cosign >/dev/null || {
	echo "cosign is not installed" >&2
	exit 2
}

anon="$(mktemp -d)"
trap 'rm -rf "$anon"' EXIT
export DOCKER_CONFIG="$anon" # no credentials: an anonymous pull

fail=0
while read -r id ref identity; do
	if out="$(cosign verify "$ref" \
		--certificate-identity-regexp "$identity" \
		--certificate-oidc-issuer "$issuer" 2>"$anon/err")"; then
		digest="$(python3 -I -c 'import json,sys; print(json.load(sys.stdin)[0]["critical"]["image"]["docker-manifest-digest"])' <<<"$out")"
		echo "OK   $id $ref@$digest"
	else
		echo "FAIL $id $ref: $(tail -n 3 "$anon/err" | tr '\n' ' ')" >&2
		fail=1
	fi
done <<<"$records"
exit $fail
