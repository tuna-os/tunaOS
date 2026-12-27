---
symptom: "gurnard:pantheon installed boot, run 43800611170: `bootc status` fails with `Inspecting filesystem /: Read-only file system`, `systemd-analyze verify` with `Failed to setup working directory: Read-only file system`, and the plain leg stops at a tty1 login prompt"
area: "boot"
legacy_row: 87
---

# gurnard:pantheon installed boot, run 43800611170: `bootc status` fails with …

**Symptom:** gurnard:pantheon installed boot, run 43800611170: `bootc status` fails with `Inspecting filesystem /: Read-only file system`, `systemd-analyze verify` with `Failed to setup working directory: Read-only file system`, and the plain leg stops at a tty1 login prompt

**Root cause:** Ubuntu 24.04 noble keeps `/tmp` on the root filesystem and a bootc root is read-only. Tools cannot create temporary files, and lightdm's X server cannot create `/tmp/.X11-unix`. Fedora, CentOS and Ubuntu 26.04 mount a tmpfs there

**Fix:** `apt-runtime-defaults.sh` writes `tmp.mount` and enables it through `local-fs.target.wants`. The runtime checks now print the mount of `/`, `/sysroot`, `/var`, `/etc` and `/tmp`, one `findmnt` call each. See `tests/regressions/test_issue_4716_noble_tmp_must_be_tmpfs.py`
