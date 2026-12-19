#!/usr/bin/env bats
# The SELinux policy-store copy-up in the nvidia overlay (tunaOS#1562).
#
# `semodule --install` died mid-build on 6+ nvidia cells on 2026-08-14 with:
#
#   semanage_commit_sandbox: Error while renaming .../tmp to .../active.
#     (Directory not empty).
#
# preceded, in an earlier RPM scriptlet, by:
#
#   semanage_rename: WARNING: rename(...active, ...previous) failed:
#     Invalid cross-device link, fall back to non-atomic semanage_copy_dir_flags()
#
# Those two messages are one mechanism, and the second explains the first.
# libsemanage commits by renaming active -> previous, then tmp -> active. On
# overlayfs, renaming a directory that lives in a LOWER layer fails EXDEV, so
# libsemanage falls back to COPYING active -> previous — which leaves active/
# in place. The next rename then lands on a populated directory and gets
# ENOTEMPTY. Whether a given flavor hits it depends only on whether that layer
# was rebuilt or served from --cache-from, which is why it read as random.
#
# The fix copies the store into the top layer first. These tests prove the
# mechanism rather than restating it, by running the overlay for real: the
# failure is reproduced, then the ACTUAL block from 20-nvidia.sh is extracted
# and run against the same fixture. So an edit that keeps the lines but breaks
# their order (dropping the `rm -rf` before the `mv`, say) fails here — a grep
# for the lines could not tell the difference.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
INSTALL_SH="${REPO_ROOT}/build_scripts/overlay/overrides/nvidia/20-nvidia.sh"

# Needs unprivileged user+mount namespaces and overlayfs-over-tmpfs. Available
# on GitHub-hosted ubuntu runners; skipped rather than failed anywhere it is
# not, so a constrained runner reports "skipped", not a fake regression.
# redirect_dir=off is load-bearing, not tidiness. With redirect_dir=ON — which
# some kernels default to for privileged mounts — overlayfs CAN rename a
# lower-layer directory, the EXDEV never happens, and the bug does not
# reproduce at all. CI proved that the hard way: the first version of this file
# ran as root via sudo, got a redirect_dir=on mount, and failed asserting an
# EXDEV that legitimately did not occur there. buildah's rootful overlay is the
# environment the failure was observed in, so the fixture pins the option that
# reproduces it rather than assuming every overlay behaves alike.
#
# Can this runner build the overlay fixture at all? GitHub-hosted runners turned
# out NOT to allow unprivileged overlayfs-over-tmpfs — the first version of this
# file skipped all five tests there, which is a suite that costs CI time and
# proves nothing. They do have passwordless sudo, so try that too before giving
# up. Probes the WHOLE capability, not just unshare: a runner with one and not
# the other would fail on a mount error rather than skipping.
OVERLAY_RUNNER=""
OVERLAY_OPTS=""

# Two axes have to line up, and neither is available on every runner:
#
#   * A way to mount overlayfs at all — unprivileged user+mount namespaces, or
#     passwordless sudo. GitHub-hosted runners refuse the former.
#   * A mount where a lower-layer directory rename actually fails. With
#     redirect_dir=ON, which kernels default to for PRIVILEGED mounts,
#     overlayfs renames it happily and the bug does not exist. But
#     redirect_dir=off is REJECTED for unprivileged mounts, where the default
#     already gives the failing behaviour.
#
# So: privileged wants the explicit option, unprivileged cannot have it. An
# unprivileged mount also needs `userxattr`: without it the overlay cannot
# store its metadata in trusted.* xattrs, and copy-up and whiteouts fail with
# EIO instead of exercising the fix (measured on the tuna-os cluster, kernel
# 7.3, unshare -Ur). Try all three, then CONFIRM the fixture really reproduces EXDEV before trusting it —
# an environment that cannot reproduce the bug cannot say anything about the
# fix, and should skip rather than assert.
probe_overlay() {
  local runner opts
  for runner in "sudo -n unshare --mount" "unshare -Ur --mount"; do
    for opts in "redirect_dir=off," "userxattr," ""; do
      if $runner bash -c "
            mount -t tmpfs tmpfs /mnt &&
            mkdir -p /mnt/l /mnt/u /mnt/w /mnt/m &&
            mount -t overlay overlay -o ${opts}lowerdir=/mnt/l,upperdir=/mnt/u,workdir=/mnt/w /mnt/m
          " >/dev/null 2>&1; then
        OVERLAY_RUNNER="$runner"; OVERLAY_OPTS="$opts"
        # Does a lower-layer directory rename actually fail here?
        if [[ "$(in_overlay 'python3 -c "
import os,sys
try:
    os.rename(\"$S/active\", \"$S/previous\"); print(\"renamed\")
except OSError: print(\"failed\")
"')" == *failed* ]]; then
          return 0
        fi
        OVERLAY_RUNNER=""; OVERLAY_OPTS=""
      fi
    done
  done
  return 1
}

require_overlay() {
  probe_overlay || skip "no overlayfs mount here reproduces a failing lower-layer directory rename"
}

# Runs a script inside a namespace with an overlay mounted at /mnt/merged,
# lower layer pre-populated with a policy store — i.e. the state a cached
# build layer leaves behind.
in_overlay() {
  local body="$1"
  ${OVERLAY_RUNNER} bash -s <<EOF 2>&1
set -u
mount -t tmpfs tmpfs /mnt || exit 1
mkdir -p /mnt/lower/selinux/targeted/active/modules /mnt/upper /mnt/work /mnt/merged
echo kern > /mnt/lower/selinux/targeted/active/policy.kern
mount -t overlay overlay -o ${OVERLAY_OPTS}lowerdir=/mnt/lower,upperdir=/mnt/upper,workdir=/mnt/work /mnt/merged || exit 1
S=/mnt/merged/selinux/targeted
${body}
EOF
}

# libsemanage's commit order, with its documented fallback. Prints one line per
# rename so a failure names which one broke.
COMMIT_SANDBOX='
mkdir -p "$S/tmp/modules"; echo new > "$S/tmp/policy.kern"
python3 - "$S" <<'"'"'PY'"'"'
import os, sys, errno
S = sys.argv[1]
def rename(a, b):
    try:
        os.rename(f"{S}/{a}", f"{S}/{b}"); print(f"rename({a}->{b}): OK"); return True
    except OSError as e:
        print(f"rename({a}->{b}): {errno.errorcode[e.errno]}"); return False
if not rename("active", "previous"):
    print("fallback: non-atomic copy, active/ stays put")
rename("tmp", "active")
PY
'

# The real block, path-substituted onto the fixture. Extracted rather than
# retyped so the test cannot drift from the script it is defending — the same
# reason test_registry_ref.bats sed-patches the real _registry.sh.
copyup_block() {
  awk '/Force copy-up of \/etc\/selinux\/targeted/{f=1}
       f{print}
       f && /^\tfi$/{exit}' "$INSTALL_SH" \
    | sed 's#/etc/selinux/targeted#"$S"#g'
}

@test "the extracted copy-up block is not empty (the script still has one)" {
  run copyup_block
  [ "$status" -eq 0 ]
  [[ "$output" == *"cp -a"* ]]
  [[ "$output" == *'mv "$S".copyup "$S"'* ]]
}

@test "without the copy-up, libsemanage's commit reproduces the build failure" {
  require_overlay
  run in_overlay "$COMMIT_SANDBOX"
  [ "$status" -eq 0 ]
  # Exactly the two messages from the build log, in order: the EXDEV that sends
  # libsemanage down the copy path, then the ENOTEMPTY that kills semodule.
  [[ "$output" == *"rename(active->previous): EXDEV"* ]]
  [[ "$output" == *"rename(tmp->active): ENOTEMPTY"* ]]
}

@test "with the copy-up from 20-nvidia.sh, both renames succeed" {
  require_overlay
  run in_overlay "$(copyup_block)
${COMMIT_SANDBOX}"
  [ "$status" -eq 0 ]
  [[ "$output" == *"rename(active->previous): OK"* ]]
  [[ "$output" == *"rename(tmp->active): OK"* ]]
  [[ "$output" != *"ENOTEMPTY"* ]]
  [[ "$output" != *"EXDEV"* ]]
}

@test "the copy-up preserves the store rather than emptying it" {
  require_overlay
  # A copy-up that lost the policy would turn a loud build failure into a
  # broken image, which is worse. Assert the payload survives the round trip.
  #
  # Guarded on the block being non-empty: with no copy-up in the script this
  # body degrades to a bare `cat`, which passes without proving anything.
  local block
  block="$(copyup_block)"
  [ -n "$block" ]
  run in_overlay "$block
cat \"\$S/active/policy.kern\"
ls \"\$S/active\""
  [ "$status" -eq 0 ]
  [[ "$output" == *"kern"* ]]
  [[ "$output" == *"modules"* ]]
}

@test "the copy-up runs before semodule, not after" {
  # Ordering is the entire fix: after the semodule call it would be a no-op.
  run awk '/Force copy-up of/{print NR; exit}' "$INSTALL_SH"
  local copyup_line="$output"
  run awk '/semodule --verbose --install/{print NR; exit}' "$INSTALL_SH"
  local semodule_line="$output"
  [ -n "$copyup_line" ]
  [ -n "$semodule_line" ]
  [ "$copyup_line" -lt "$semodule_line" ]
}
