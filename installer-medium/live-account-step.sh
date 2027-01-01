#!/bin/sh
# Give the installer recipe of the image a `user` step where no first boot
# makes the account (tunaOS#6510). Containerfile.live runs this on the cell
# base.
#
# Our installers on Rune show the account page only for a recipe with a `user`
# step (System::asks in tuna-os/installer, shared/wizard/src/system.rs). KDE,
# COSMIC, Niri and XFCE have no first-boot setup: without the step, the
# installed system has nobody to sign in as. build_scripts/90-image-info.sh
# writes the step for the images of this repository. This covers a published
# image that predates it and an image of a sibling repository. A recipe with no
# `steps` asks for everything, and an image with no recipe has none to change.
# ACCOUNT_ROOT is for the test suite; a build leaves it unset.
set -eu

root="${ACCOUNT_ROOT:-}"
recipe="${root}/etc/bootc-installer/recipe.json"
desktop="$(cat "${root}/usr/lib/medium-live/desktop")"

case "${desktop}" in
kde | cosmic | niri | xfce) ;;
gnome | tuna | pantheon)
	echo "live-account-step: the first boot of ${desktop} makes the account"
	exit 0
	;;
*)
	echo "live-account-step: error: unknown desktop '${desktop}'" >&2
	exit 1
	;;
esac
if [ ! -f "${recipe}" ]; then
	echo "live-account-step: the image has no recipe: the installer asks for everything"
	exit 0
fi
python3 - "${recipe}" <<'PY'
import json
import sys

path = sys.argv[1]
with open(path, encoding="utf-8") as f:
    recipe = json.load(f)
steps = recipe.get("steps")
if steps is None or any(step.get("template") == "user" for step in steps.values()):
    print("live-account-step: the recipe asks for the account")
else:
    steps["user"] = {"template": "user"}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(recipe, f, indent=2)
        f.write("\n")
    print("live-account-step: added the account step to the recipe")
PY
