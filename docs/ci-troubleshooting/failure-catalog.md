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

Rows 1 to 306 are frozen. A new failure takes no number.

## Add a failure

Add a file `failures/<issue-or-date>-<slug>.md`, for example
`failures/5968-failure-catalog-conflicts.md` or
`failures/2026-12-22-sddm-no-seat.md`. Do not edit this page, the index or any
other failure file. Use this shape:
| 307 | EL10 GNOME images (`yellowfin:gnome`, `albacore:gnome`) report `selinux-policy-targeted` 43.1, but the compiled policy lacks types such as `systemd_homed_t`, `powerprofiles_t` and `kmscon_t`. No build step failed ([#6079](https://github.com/tuna-os/tunaOS/issues/6079)) | The EL10 bases are composed with `store-root=/etc/selinux` in `/etc/selinux/semanage.conf`, so libsemanage compiles from `/etc/selinux/targeted/active/modules/100`. The RPM writes its modules to `/var/lib/selinux/targeted/active/modules/100`, and `semodule -B` kept compiling the base's older copy. Published images of 2026-12-19 (x86_64): 218 of 851 module files matched the package on `yellowfin:gnome` (217 on `albacore:gnome`), 507 (508) differed, 126 were missing (63 modules), and `mysql` was in use but not in the package. | `build_scripts/selinux-policy-store.sh` replaces `modules/100` with the package's modules when `store-root` is `/etc/selinux`, deletes the `/var/lib/selinux` copy and runs `semodule -n -B`. `build_scripts/checks/verify-selinux-policy-store.sh` fails the build when a file `rpm -q --dump selinux-policy-targeted` lists is missing or differs in size or digest, or when a file in use is not in the package. Both run before `selinux-home-labels.sh` at the end of `install-desktop.sh` and in `Containerfile.overlay`. Held by `tests/regressions/test_issue_6079_el10_policy_modules_match_the_installed_package.py`. Not yet run on a built image: the first CI build of an EL10 GNOME cell is the evidence, and an enforcing boot and login on each EL10 variant is still needed because 63 modules become active. |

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
