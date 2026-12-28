# Failure Catalog

Back to the [index](README.md).

Each failure is one file in [`failures/`](failures/). This page used to hold all
of them in one table, which most fixes edited at the same place, so two open PRs
that each added a row conflicted (#5968). A file for each failure does not.

## Find a failure

Search the text of every failure:

```bash
grep -rn "<symptom>" docs/ci-troubleshooting/
```

List them. The index is printed from the files each time and is never committed:

```bash
python3 scripts/failure-catalog.py index              # every failure
python3 scripts/failure-catalog.py index --area boot  # one area
```

## Old row numbers

Older text says "row 246" or "rows 33-40". Those numbers still work. A file
that was a numbered row keeps its number as `legacy_row` and starts with
`row-<number>-`:
| 309 | `yellowfin` self-hosted `tuna-ci-bihar` builds with `CI_DNF_CACHEDIR` set cannot reuse a `/var`-mounted DNF cache, risk wiping the shared cache on `dnf clean all`, or risk shipping `/run/ci-dnf-cache` in the rechunked image ([#5878](https://github.com/tuna-os/tunaOS/issues/5878)) | Three constraints in the build pipeline: (1) `bootc` cleans `/var` and `build_scripts/99-cleanup.sh` runs `pkg_clean` (`dnf clean all`) and `find /var/cache -mindepth 1 -delete`, so a cache under `/var` cannot persist across runs and `dnf clean all` would clear a redirected `cachedir`; (2) `sudo` in `.github/workflows/reusable-build-image.yml` strips `CI_DNF_CACHEDIR` unless listed in `--preserve-env`; (3) a bind mount at `/run/ci-dnf-cache` during `buildah build` must be excluded from the rechunked OCI archive by `chunkah`. **Unproven in CI:** no real `yellowfin` build on `tuna-ci-bihar` with `CI_DNF_CACHEDIR` has run yet, so cache population/reuse and whether `buildah` leaves an empty `/run/ci-dnf-cache` on `SKIP_RECHUNK=1` builds are not measured. | `.github/workflows/reusable-build-image.yml` preserves `CI_DNF_CACHEDIR` across `sudo --preserve-env`. For `VARIANT=yellowfin` when `CI_DNF_CACHEDIR` is set, `scripts/build-image-inner.sh` rejects relative paths and `/` or `/var` paths, mounts `${CI_DNF_CACHEDIR}:/run/ci-dnf-cache` on the primary build only, and passes `CHUNKAH_EXTRA_PRUNE="--prune /run/ci-dnf-cache"` to `chunkah` on both rpmdb and non-rpmdb branches. `build_scripts/lib.sh` prepends `build_scripts/ci-dnf-bin` to `PATH` when `/run/ci-dnf-cache` exists, and `build_scripts/ci-dnf-bin/dnf` injects `--setopt=cachedir=... --setopt=keepcache=1` while passing `dnf clean all` and `dnf clean packages` (even after a separate-value option such as `--enablerepo foo`), `--version`, `-h`, and `--help` through to the real `dnf`. Tested with tool stubs in `tests/test_yellowfin_bihar_dnf_cache.py`. |

```bash
python3 scripts/failure-catalog.py row 246
ls docs/ci-troubleshooting/failures/row-246-*
```

Rows 1 to 308 are frozen. A new failure takes no number.

## Add a failure

Add a file `failures/<issue-or-date>-<slug>.md`, for example
`failures/5968-failure-catalog-conflicts.md` or
`failures/2026-12-22-sddm-no-seat.md`. Do not edit this page, the index or any
other failure file. Use this shape:

```markdown
---
symptom: "the text someone would search for, as the log prints it"
area: "installer"
fix_commit: "abc1234"
---

# Short title

**Symptom:** the same text, with the run id.

**Measured cause:** what the log or command output showed.

**Fix:** what changed, and the test that covers it.
```

`symptom` and `area` are required. `symptom` must appear in the file, so that
`grep` finds it. `area` is one word: `build`, `boot`, `installer`, `desktop`,
`nvidia`, `mesa`, `signing`, `fork`, `workflow` or `general`. `fix_commit` is
optional and names the commit that fixed it. Files made from the old table have
no `fix_commit`.

`python3 scripts/failure-catalog.py check` validates every file. It also
refuses a committed index.

## Sections of the earlier catalogue

The numbered sections of the earlier catalogue are `failures/section-<NN>-*.md`.
Failures with no number, from the top of the old table and the sections before
number 1, are `failures/legacy-*.md`.
