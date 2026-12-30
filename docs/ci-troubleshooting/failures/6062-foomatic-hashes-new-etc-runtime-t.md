---
symptom: "`restorecon -nv /etc/foomatic/hashes.d/hashes.new` reports a change on a clean `albacore:gnome` boot: `etc_runtime_t`, policy `etc_t` (`not ok - /etc/foomatic/hashes.d/hashes.new matches SELinux policy`)"
area: "boot"
---

# albacore:gnome hashes.new has etc_runtime_t, policy says etc_t

**Symptom:** `restorecon -nv /etc/foomatic/hashes.d/hashes.new` reports a change on a clean `albacore:gnome` boot: `etc_runtime_t`, policy `etc_t` (`not ok - /etc/foomatic/hashes.d/hashes.new matches SELinux policy`). Seen in escape-hatch run 51157438457 and in the canary boot gate ([#6062](https://github.com/tuna-os/tunaOS/issues/6062), run 52016986216, `pr-boot-verify-albacore-gnome-linux-amd64` `serial.log`).

**Measured cause:** In that serial log the file was present, `-rw-r--r--. 1 root root system_u:object_r:etc_runtime_t:s0 0 Dec 26 22:33 /etc/foomatic/hashes.d/hashes.new` (empty), owner `cups-filters-2.0.0-11.el10.x86_64`. `restorecon -nv` said `Would relabel /etc/foomatic/hashes.d/hashes.new from system_u:object_r:etc_runtime_t:s0 to system_u:object_r:etc_t:s0`. The image already held the tmpfiles `z` line of the first fix, and the file was still wrong. The only foomatic unit in the journal is `foomaticrip-upgrade.service` ("Allowing already installed printers for foomatic-rip"): `Starting` at 14.246 s, `Deactivated successfully` at 14.346 s. That is after the early boot `systemd-tmpfiles` pass, so a tmpfiles line cannot run after its write. That this unit is the writer is inferred from the unit name, the owner package and the timing; the unit file and its `ExecStart` were not read. The foomatic scriptlet lines list only `/bin/rm -f /var/cache/foomatic/*`, so no RPM scriptlet writes it. Why the file gets `etc_runtime_t` (a type transition for a file created in `etc_t` by the boot-time service) is not measured.

**Fix:** `system_files/usr/lib/systemd/system/foomaticrip-upgrade.service.d/10-tunaos-relabel.conf` adds `ExecStartPost=-/usr/bin/systemd-tmpfiles --create /usr/lib/tmpfiles.d/tunaos-foomatic-hashes.conf`, which applies the `z` line after the unit has written the file. Test: `tests/regressions/test_issue_6062_foomatic_hashes_new_is_relabelled.py` (`test_the_unit_that_writes_hashes_new_relabels_it_after_writing` failed before the drop-in existed). `e2e-runtime-checks.sh` prints the `# foomatic hashes.new` lines and fails the check when `restorecon -nv` reports anything.

Measured on the drop-in in run 52193084543 (`build-albacore.yml` dispatch on 2bfd63ef2, `boot-gate-albacore-gnome` Gate `serial.log`):

- `ok - /etc/foomatic/hashes.d/hashes.new matches SELinux policy`, `TUNAOS_INSTALL_CHECKS_RESULT pass=17 fail=0 desktop=gnome`, no `not ok` line in the log.
- `# foomatic hashes.new: -rw-r--r--. 1 root root system_u:object_r:etc_t:s0 0 Dec 28 00:42 /etc/foomatic/hashes.d/hashes.new`, owner `cups-filters-2.0.0-11.el10.x86_64`.
- `foomaticrip-upgrade.service` `Starting` at 11.381 s, `Deactivated successfully` at 11.655 s.

**Branding half of #6062, not fixed here:** the same boot printed `TUNAOS_BRANDING_OK variant=albacore desktop=gnome checks=17 skipped=1 advisory=`. `TUNAOS_BRANDING_REPORT` has `"result":"ok","failed":[]`, `branding-verdict.txt` says `status=ok failed=-`, and the boot had `# failed systemd units: 0` and no `TUNAOS_BRANDING_FAIL` line. The failed `tunaos-branding-contract.service` of escape-hatch run 51157438457 does not reproduce on a direct boot of the image. Its `failed=` ids are still unread; read them from that run's serial log before changing a check.
