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
| 300 | A wolffish system has the drivers for its Wi-Fi or GPU and the device does not work; `/usr/lib/firmware` holds no `amdgpu` or `iwlwifi` files ([#5349](https://github.com/tuna-os/tunaos/issues/5349)) | The kernel recipe (tunaos-packages#1125) ships no firmware, and `Containerfile.wolfi` installed none | Install `linux-firmware*` from Chainguard `extras` in the `base` stage, before dracut, with the key pinned by sha256. A sha256 mismatch there means Chainguard changed the key: verify the new one before you change the pin. `tests/regressions/test_issue_5349_wolffish_ships_linux_firmware.py` |
