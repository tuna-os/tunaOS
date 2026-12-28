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
| 305 | `albacore:gnome` clean boot: `restorecon -nv /etc/foomatic/hashes.d/hashes.new` reports a change (`etc_runtime_t`, policy `etc_t`), seen in escape-hatch run 51157438457 and in `not ok - /etc/foomatic/hashes.d/hashes.new matches SELinux policy` of the canary boot gate ([#6062](https://github.com/tuna-os/tunaOS/issues/6062), run 52016986216, `pr-boot-verify-albacore-gnome-linux-amd64` `serial.log`) | Measured in that serial log: the file was present, `-rw-r--r--. 1 root root system_u:object_r:etc_runtime_t:s0 0 Dec 26 22:33 /etc/foomatic/hashes.d/hashes.new` (empty), owner `cups-filters-2.0.0-11.el10.x86_64`; `restorecon -nv` said `Would relabel /etc/foomatic/hashes.d/hashes.new from system_u:object_r:etc_runtime_t:s0 to system_u:object_r:etc_t:s0`. The image already held the tmpfiles `z` line of the first fix, and the file was still wrong. The only foomatic unit in the journal is `foomaticrip-upgrade.service` ("Allowing already installed printers for foomatic-rip"): `Starting` at 14.246 s, `Deactivated successfully` at 14.346 s, which is after the early boot `systemd-tmpfiles` pass, so a tmpfiles line cannot run after its write. That this unit is the writer is inferred from the unit name, the owner package and the timing; the unit file and its `ExecStart` were not read. The foomatic scriptlet lines list only `/bin/rm -f /var/cache/foomatic/*`, so no RPM scriptlet writes it. Why the file gets `etc_runtime_t` (a type transition for a file created in `etc_t` by the boot-time service) is not measured. | `system_files/usr/lib/systemd/system/foomaticrip-upgrade.service.d/10-tunaos-relabel.conf` adds `ExecStartPost=-/usr/bin/systemd-tmpfiles --create /usr/lib/tmpfiles.d/tunaos-foomatic-hashes.conf`, which applies the `z` line after the unit has written the file. Test: `tests/regressions/test_issue_6062_foomatic_hashes_new_is_relabelled.py` (`test_the_unit_that_writes_hashes_new_relabels_it_after_writing` failed before the drop-in existed). `e2e-runtime-checks.sh` still prints the `# foomatic hashes.new` lines and fails the check when `restorecon -nv` reports anything; a booted albacore:gnome must show `ok - /etc/foomatic/hashes.d/hashes.new matches SELinux policy` (measured on the drop-in in run 52193084543, build-albacore.yml dispatch on 2bfd63ef2, `boot-gate-albacore-gnome` Gate `serial.log`: `ok - /etc/foomatic/hashes.d/hashes.new matches SELinux policy`, `TUNAOS_INSTALL_CHECKS_RESULT pass=17 fail=0 desktop=gnome`, zero `not ok` lines in the log; `# foomatic hashes.new: -rw-r--r--. 1 root root system_u:object_r:etc_t:s0 0 Dec 28 00:42 /etc/foomatic/hashes.d/hashes.new`, owner `cups-filters-2.0.0-11.el10.x86_64`, `foomaticrip-upgrade.service` `Starting` 11.381 s / `Deactivated successfully` 11.655 s). Branding half of #6062: the same boot printed `TUNAOS_BRANDING_OK variant=albacore desktop=gnome checks=17 skipped=1 advisory=`, and `TUNAOS_BRANDING_REPORT` has `"result":"ok","failed":[]` (the one skip is `desktop.gnome.user`: no human account yet); the boot had `# failed systemd units: 0`. So the failed `tunaos-branding-contract.service` of escape-hatch run 51157438457 does not reproduce on a direct boot of the image, and its `failed=` ids are still unread; read them from that run's serial log before changing a check. The drop-in boot (run 52193084543) repeats this: `TUNAOS_BRANDING_OK variant=albacore desktop=gnome checks=17 skipped=1 advisory=`, `TUNAOS_BRANDING_REPORT` `"result":"ok","failed":[]`, `# failed systemd units: 0`, no `TUNAOS_BRANDING_FAIL` line. |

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
