#!/usr/bin/env bats
# docs/LUKS-TPM.md's variant support matrix. One variant, guppy (Gentoo), can
# never get TPM2 auto-unlock because its initramfs never carries the tpm2-tss
# dracut module, regardless of enrollment (tunaOS#714). sailfin (openSUSE) and
# marlin (Arch) used to be on that list too; since tunaOS#5175 they install the
# TPM2 userspace and request the module (marlin:tuna run 46211392105 asked for
# the disk passphrase after install: no libtss2 and no
# libcryptsetup-token-systemd-tpm2.so in the initramfs). These are static facts:
# they follow from the Containerfile's dracut lines / package list, not from
# booting anything.
#
# This test is the tripwire that keeps the doc honest. If a future change takes
# the TPM2 userspace away from sailfin or marlin, or gives guppy one, the
# matching test below breaks — which is the point: docs/LUKS-TPM.md's row for
# that variant is stale and needs updating alongside whatever changed the
# Containerfile.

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

# ── Gentoo (guppy): unconditional omit, well-documented already ───────────

@test "Containerfile.gentoo still declares the unconditional tpm2-tss/pcsc omit" {
  # Mirrors test_dracut_tpm2_userspace.bats's own assertions on this exact
  # Containerfile; restated here so this file is a complete, standalone
  # record of every ❌ row's reasoning in one place.
  local f="${REPO_ROOT}/Containerfile.gentoo"
  local code
  code="$(strip_comments <"$f")"
  grep -qE 'omit_dracutmodules\+=" *tpm2-tss +pcsc *"' <<<"$code" || {
    echo "FAIL: Containerfile.gentoo no longer declares the drop-in omit" >&2
    echo "      docs/LUKS-TPM.md's guppy row cites." >&2
    return 1
  }
  ! grep -qE '(^|[[:space:]])app-crypt/tpm2-tools([[:space:]]|\\|$)' <<<"$code" || {
    echo "FAIL: Containerfile.gentoo now emerges app-crypt/tpm2-tools —" >&2
    echo "      guppy may have a working TPM2 userspace now. Update" >&2
    echo "      docs/LUKS-TPM.md's guppy row before touching this test." >&2
    return 1
  }
}

# ── The doc itself: guppy says ❌, sailfin and marlin do not ───────────────

@test "docs/LUKS-TPM.md marks guppy as not possible today" {
  local row
  row="$(grep -E "^\| guppy \|" "$DOC" || true)"
  [[ -n "$row" ]] || {
    echo "FAIL: docs/LUKS-TPM.md has no matrix row for 'guppy'." >&2
    return 1
  }
  grep -qF '❌' <<<"$row" || {
    echo "FAIL: docs/LUKS-TPM.md's 'guppy' row doesn't say ❌ — row: ${row}" >&2
    return 1
  }
}

@test "docs/LUKS-TPM.md no longer calls sailfin and marlin not possible" {
  local variant row fail=0
  for variant in sailfin marlin; do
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

@test "docs/LUKS-TPM.md does not call guppy 'pending E2E'" {
  # The failure mode this guards: someone runs the tpm_autounlock sweep,
  # sees it skip guppy (by design — see generate-matrix's NO_TPM_USERSPACE
  # list), and "helpfully" resets its row back to '_pending E2E_' because no
  # result ever showed up for it.
  local row
  row="$(grep -E "^\| guppy \|" "$DOC" || true)"
  [[ -n "$row" ]] || return 0
  ! grep -qF '_pending E2E_' <<<"$row" || {
    echo "FAIL: docs/LUKS-TPM.md's 'guppy' row says '_pending E2E_' — no" >&2
    echo "      E2E run will ever populate it (generate-matrix skips it)." >&2
    return 1
  }
}

# ── The workflow: the skip-list has to match the doc's ❌ rows ─────────────

@test "luks-e2e.yml's tpm_autounlock skip-list is exactly guppy" {
  local wf="${REPO_ROOT}/.github/workflows/luks-e2e.yml"
  grep -qE 'NO_TPM_USERSPACE="guppy"' "$wf" || {
    echo "FAIL: .github/workflows/luks-e2e.yml's NO_TPM_USERSPACE list has" >&2
    echo "      changed. It must track docs/LUKS-TPM.md's ❌ rows exactly:" >&2
    echo "      adding a variant there without a matching ❌ row spends a" >&2
    echo "      real QEMU boot the doc doesn't explain, and removing one" >&2
    echo "      re-tests a variant this file just asserted can't pass." >&2
    return 1
  }
}
