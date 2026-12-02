#!/usr/bin/env bash
# Fail when tunaOS moves an installer pin that Icefish copies: the
# fisherman_ref (flake input `installer`), the gnome-setup PIN and patches
# (vendor/gnome-setup and the flake input `gnome-setup`). Reads tunaOS main
# over the GitHub API; needs curl and jq.
set -euo pipefail
api=https://api.github.com/repos/tuna-os/tunaOS/contents
auth=()
# Unauthenticated, the API allows 60 requests an hour; CI sets GITHUB_TOKEN.
[ -n "${GITHUB_TOKEN:-}" ] && auth=(-H "Authorization: Bearer $GITHUB_TOKEN")
raw() { curl -fsSL "${auth[@]}" -H 'Accept: application/vnd.github.raw' "$api/$1"; }
fail=0

want_ref=$(raw tunaos.toml | sed -nE 's/^fisherman_ref = "([0-9a-f]{40})"/\1/p')
have_ref=$(sed -nE 's|.*github:tuna-os/installer/([0-9a-f]{40}).*|\1|p' flake.nix)
[ "$want_ref" = "$have_ref" ] || { echo "fisherman_ref: tunaOS $want_ref, Icefish $have_ref"; fail=1; }

want_pin=$(raw installer-medium/frontends/gnome-setup/PIN | sed -nE 's/^GNOME_SETUP_PIN=([0-9a-f]{40})/\1/p')
have_pin=$(sed -nE 's/^GNOME_SETUP_PIN=([0-9a-f]{40})/\1/p' vendor/gnome-setup/PIN)
flake_pin=$(sed -nE 's|.*Teams/STF/setup.git\?rev=([0-9a-f]{40}).*|\1|p' flake.nix)
[ "$want_pin" = "$have_pin" ] && [ "$have_pin" = "$flake_pin" ] ||
	{ echo "gnome-setup PIN: tunaOS $want_pin, vendor $have_pin, flake $flake_pin"; fail=1; }

names=$(curl -fsSL "${auth[@]}" "$api/installer-medium/frontends/gnome-setup/patches" | jq -r '.[].name' | sort)
[ "$names" = "$(cd vendor/gnome-setup/patches && ls | sort)" ] || { echo "gnome-setup patch list differs from tunaOS"; fail=1; }
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
for n in $names; do
	# A real file: cmp compares the sizes of regular files first, and a
	# process-substitution pipe reads as empty before curl writes to it.
	raw "installer-medium/frontends/gnome-setup/patches/$n" >"$tmp"
	cmp -s "$tmp" "vendor/gnome-setup/patches/$n" ||
		{ echo "gnome-setup patch differs: $n"; fail=1; }
done
[ "$fail" = 0 ] && echo "installer pins match tunaOS main"
exit "$fail"
