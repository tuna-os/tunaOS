---
symptom: "`tests/test_medium_exfat.py::test_two_instances_attach_the_medium_once` fails now and then under load (#5661, run 51882528423: `two-copies`, `assert 2 == 1`)"
area: "build"
legacy_row: 297
---

# `tests/test_medium_exfat.py::test_two_instances_attach_the_medium_once` fails now and …

**Symptom:** `tests/test_medium_exfat.py::test_two_instances_attach_the_medium_once` fails now and then under load (#5661, run 51882528423: `two-copies`, `assert 2 == 1`)

**Measured cause:** The harness rewrote the fake kernel command line each time it started an instance, so a running instance could read half of it. Measured with dash and `sh -x`: `id=4dda7019-b333`, and no ISO stayed attached (1 to 9 in 6000 runs). This is not the CI result: two attached ISOs did not reproduce, and their cause is not known

**Fix:** The harness writes the command line once, before any instance. `test_the_command_line_is_written_once_for_all_instances` covers it. If `2 == 1` comes back, read the whole `calls` list: two `mount` lines with no `losetup` between them mean both instances held the lock
