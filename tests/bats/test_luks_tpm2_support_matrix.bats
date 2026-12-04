#!/usr/bin/env bats
# docs/LUKS-TPM.md's variant support matrix. sailfin (openSUSE), marlin (Arch)
# and guppy (Gentoo) used to build an initramfs without the tpm2-tss dracut
# module, so a TPM-enrolled LUKS root asked for the passphrase: marlin:tuna run
# 46211392105 (tunaOS#5175), guppy:xfce run 47232649155 (tunaOS#5414). Each now
# installs the TPM2 userspace and requests the module. These are static facts:
# they follow from the Containerfile's dracut lines / package list, not from
# booting anything.
#
# This test is the tripwire that keeps the doc honest. If a future change takes
# the TPM2 userspace away from one of them, the matching test below breaks.
# docs/LUKS-TPM.md's row for that variant is then stale and needs updating
# alongside whatever changed the Containerfile.

REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
DOC="${REPO_ROOT}/docs/LUKS-TPM.md"

strip_comments() { grep -v '^[[:space:]]*#' || true; }

# ── openSUSE (sailfin): the module is requested, pcsc alone is omitted ─────

@test "Containerfile.opensuse requests tpm2-tss and omits only pcsc" {
  local f="${REPO_ROOT}/Containerfile.opensuse"
  local code
  code="$(strip_comments <"$f")"
  grep -qE 'add_dracutmodules\+=" [^"]*tpm2-tss' <<<"$code" || {
    echo "FAIL: Containerfile.opensuse no longer requests the tpm2-tss dracut" >&2
    echo "      module. dracut's check() returns 255 (only when requested), so" >&2
    echo "      the initramfs would have no token plugin and a TPM-enrolled" >&2
    echo "      root would ask for the passphrase (tunaOS#5175)." >&2
    return 1
  }
  ! grep -qE 'omit[_a-z]*[+=" ]+[^"]*tpm2-tss' <<<"$code" || {
    echo "FAIL: Containerfile.opensuse omits tpm2-tss again." >&2
    return 1
  }
}

@test "sailfin installs the TPM2 userspace the module needs" {
  local f="${REPO_ROOT}/Containerfile.opensuse"
  local code
  code="$(strip_comments <"$f")"
  # tpm2.0-tools is openSUSE's package name for the tpm2 and tpm2_pcrread
  # binaries; dracut's tpm2-tss check() is require_binaries tpm2.
  grep -qE '(^|[[:space:]])tpm2\.0-tools([[:space:]]|\\|$)' <<<"$code" || {
    echo "FAIL: Containerfile.opensuse installs no tpm2.0-tools, so the" >&2
    echo "      tpm2-tss module cannot be installed into the initramfs." >&2
    return 1
  }
}

# ── Arch (marlin): tpm2-tools plus the shared probe ───────────────────────

@test "Containerfile.arch installs tpm2-tools" {
  local f="${REPO_ROOT}/Containerfile.arch"
  local code
  code="$(strip_comments <"$f")"
  grep -qE '(^|[[:space:]])tpm2-tools([[:space:]]|\\|$)' <<<"$code" || {
    echo "FAIL: Containerfile.arch installs no tpm2-tools. dracut-config.sh's" >&2
    echo "      'command -v tpm2_pcrread' probe then omits tpm2-tss and the" >&2
    echo "      initramfs cannot unlock a TPM-enrolled root (tunaOS#5175)." >&2
    return 1
  }
}

@test "Containerfile.arch routes its dracut config through the shared probe" {
  # marlin's verdict depends on dracut-config.sh's probe being the thing
  # that decides tpm2-tss inclusion for this base — if Arch stops delegating
  # (e.g. reverts to a hardcoded omit like Gentoo, or starts adding the
  # module unconditionally), the reasoning in the doc's marlin row no longer
  # describes what the Containerfile actually does.
  local f="${REPO_ROOT}/Containerfile.arch"
  grep -qE 'bootc/dracut-config\.sh' "$f" || {
    echo "FAIL: Containerfile.arch no longer calls dracut-config.sh — the" >&2
    echo "      probe docs/LUKS-TPM.md's marlin row relies on doesn't run." >&2
    return 1
  }
}

@test "sailfin and marlin builds fail when the initramfs has no tpm2 token plugin" {
  local f
  for f in Containerfile.arch Containerfile.opensuse; do
    strip_comments <"${REPO_ROOT}/${f}" | grep -q 'verify-initramfs-tpm2\.sh' || {
      echo "FAIL: ${f} no longer runs verify-initramfs-tpm2.sh after dracut." >&2
      return 1
    }
  done
}

# ── Gentoo (guppy): tpm2-tools plus the shared probe (tunaOS#5414) ─────────

@test "Containerfile.gentoo emerges app-crypt/tpm2-tools" {
  local code
  code="$(strip_comments <"${REPO_ROOT}/Containerfile.gentoo")"
  grep -qE '(^|[[:space:]])app-crypt/tpm2-tools([[:space:]]|\\|$)' <<<"$code" || {
    echo "FAIL: Containerfile.gentoo emerges no app-crypt/tpm2-tools. dracut's" >&2
    echo "      tpm2-tss check() is require_binaries tpm2, so the initramfs" >&2
    echo "      cannot unlock a TPM-enrolled root (tunaOS#5414)." >&2
    return 1
  }
}

@test "Containerfile.gentoo omits pcsc but never tpm2-tss" {
  local code
  code="$(strip_comments <"${REPO_ROOT}/Containerfile.gentoo")"
  ! grep -qE 'omit[_a-z]*[+=" ]+[^"]*tpm2-tss' <<<"$code" || {
    echo "FAIL: Containerfile.gentoo omits tpm2-tss again (tunaOS#5414)." >&2
    return 1
  }
  grep -qE 'bootc/dracut-config\.sh' <<<"$code"
  strip_comments <"${REPO_ROOT}/Containerfile.gentoo" | grep -q 'verify-initramfs-tpm2\.sh'
}

# ── The doc itself: no variant is marked not possible ──────────────────────

@test "docs/LUKS-TPM.md no longer calls sailfin, marlin and guppy not possible" {
  local variant row fail=0
  for variant in sailfin marlin guppy; do
    row="$(grep -E "^\| ${variant} \|" "$DOC" || true)"
    if [[ -z "$row" ]]; then
      echo "FAIL: docs/LUKS-TPM.md has no matrix row for '${variant}'." >&2
      fail=1
      continue
    fi
    if grep -qF '❌' <<<"$row"; then
      echo "FAIL: docs/LUKS-TPM.md's '${variant}' row still says ❌ although" >&2
      echo "      its Containerfile requests the tpm2-tss module — row: ${row}" >&2
      fail=1
    fi
  done
  [ "$fail" -eq 0 ]
}

# ── The workflow: the skip-list has to match the doc's ❌ rows ─────────────

@test "luks-e2e.yml's tpm_autounlock skip-list is empty" {
  local wf="${REPO_ROOT}/.github/workflows/luks-e2e.yml"
  grep -qE 'NO_TPM_USERSPACE=""' "$wf" || {
    echo "FAIL: .github/workflows/luks-e2e.yml's NO_TPM_USERSPACE list is not" >&2
    echo "      empty. It must track docs/LUKS-TPM.md's ❌ rows exactly, and" >&2
    echo "      there are none: every base requests tpm2-tss (tunaOS#5414)." >&2
    return 1
  }
}
