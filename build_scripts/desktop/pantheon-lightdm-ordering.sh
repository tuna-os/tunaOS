#!/usr/bin/env bash
# Order lightdm.service after accounts-daemon.service on Pantheon images.
#
# Constraint: io.elementary.greeter 8.1.2 (the Arch and elementary PPA
# version) load_users() adds a card for every user in LightDM's list without
# clearing the old cards, and runs again on each user_added signal. One late
# user_added therefore draws every account a second time.
# Measured on marlin:pantheon, image-installer run 50838111534: the greeter
# showed one "Tester" card at stage 5, and two identical cards for the one
# uid 1000 account after `bootc switch` and after the rollback (stage 7). One
# probe screenshot of the same system showed a single card, so timing matters.
#
# This is a mitigation, not the upstream fix. Starting LightDM after
# accounts-daemon makes LightDM's initial user list complete, which narrows
# the window for a late user_added. The greeter still needs to skip users that
# already have a card (elementary/greeter); #5977 stays open for that.
# TUNAOS_DM_ROOT points at a scratch root for tests.
set -euo pipefail

root="${TUNAOS_DM_ROOT:-}"
dropin_dir="${root}/usr/lib/systemd/system/lightdm.service.d"

mkdir -p "$dropin_dir"
# Rewriting the same content keeps a second run a no-op.
cat >"${dropin_dir}/50-tunaos-accounts.conf" <<'CONF'
# build_scripts/desktop/pantheon-lightdm-ordering.sh (#5977): the greeter
# draws every account again on a late user_added signal.
[Unit]
After=accounts-daemon.service
Wants=accounts-daemon.service
CONF
echo "pantheon-lightdm-ordering: lightdm.service starts after accounts-daemon.service"
