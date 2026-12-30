---
symptom: "boot gate: the xfce session did not start in 30 min"
area: "boot"
---

# #5608: the strictly confined Xfce session never starts

## Symptom

`gate (xfce)` of `build-snapper.yml` (run 52356491836, artifact
`snapper-xfce-evidence`) with `confinement: strict` on
`xfce-desktop-session`:

```
::error::boot gate: the xfce session did not start in 30 min
[libseat] [libseat/backend/logind.c:604] Could not check if session was active: Permission denied
[libseat] [libseat/libseat.c:58] Backend 'logind' failed to open seat: Permission denied
[backend/backend.c:399] Failed to start a DRM session
[../src/server.c:467] unable to create backend
```

The session wrapper had started labwc (`xfce-desktop-session: starting labwc +
xfce4-session`), so `xfce4-panel`, the process the gate waits for, never ran.
The gnome, cosmic, niri, pantheon and tuna gates passed in the same run. GNOME
uses the upstream `strict` recipe; the other four are `devmode`.

## Cause

Measured in that artifact: `connections.txt` has `login-session-control` and
`hardware-observe` for `xfce-desktop-session` and no `login-session-observe`.
libseat's logind backend calls `sd_session_is_active`, which reads
`/run/systemd/sessions/<id>`. In snapd, `login-session-observe` grants
`/run/systemd/sessions/ r` and `login-session-control` does not. The report
holds no `snap.xfce-desktop-session` line among its six denial lines, so the
artifact shows the error and the missing connection, not an audit line for it.

**The plug was not enough.** Run 52425515838 (`connections.txt` has the
`login-session-observe` line) no longer logs `Could not check if session was
active`, and still ends with:

```
[libseat] [libseat/libseat.c:58] Backend 'logind' failed to open seat: Permission denied
[backend/session/session.c:83] Unable to create seat: Permission denied
[backend/backend.c:399] Failed to start a DRM session
```

The report's `apparmor session denials` section is empty, and `serial.log` has
no `DENIED` line that names the Xfce snap. The cause of this error is not known.

libseat 0.9 `logind_open_seat()` returns without a log line when
`sd_session_get_seat` or `sd_bus_default_system` fails; its other failures log a
message, and none is in the journal. So one of those two calls is the likely
source. `run-session.sh` now reads the session file and calls logind over the
system bus before labwc: look for `xfce-desktop-session: cannot` in
`serial.log` of the next run.

Not measured: whether labwc is then denied `/dev/shm/wlroots-XXXXXX` (wlroots
`util/shm.c`). No run got that far, so no snapd rule for it is carried. Add one
only with the denial line.

The gate also had no check for denials: a green gate proved only that the
panel ran, and a denial that the session survived went unnoticed.

## Every gate exits 1 after the session is up

**Symptom.** Run 52670972520: the gnome, cosmic, niri, pantheon and tuna
`Boot gate` steps failed with no `::error::` line. The gnome evidence has
`SNAPPER-SESSION-UP` in `serial.log`. Reproduced here in a fresh process:
`snapper/ci.sh: line N: LOCAL_SNAPS: unbound variable`.

**Cause.** `build-snapper.yml` runs each `ci.sh` subcommand in its own process,
under `set -euo pipefail`. The denial check in `boot()` read `LOCAL_SNAPS`, and
`boot()` never called `desktop_specs`, which sets it.

**Fix.** The check is `session_denials_gate()`, which calls `desktop_specs`
itself. Its test starts `ci.sh` in a new process.

## Xfce in run 52670972520

The session did not come up: `serial.log` has no `SNAPPER-SESSION-UP`, and the
report lists no labwc or Xfce process. The script logged `starting labwc +
xfce4-session`. No `cannot` line and no libseat line is in the evidence, but
the report of that run had only the first 60 lines of the session output (it has
200 now) and they ended
less than a second after the start. So the evidence does not name a refusal,
and the recipe is `devmode` again. `strict` is still to do.

## Fix

- `login-session-observe` plug on the session app, connected for Xfce by
  `seed_overlay()` in `snapper/ci.sh` (the other four recipes do not declare it).
- `snapper-report` prints every `apparmor="DENIED"` line of the session snap's
  profiles in `--- apparmor session denials`; `boot()` fails on any line, or on a
  report without the section, and saves the lines as `session-denials.txt`.
- The filter is `snapper/rootfs/usr/libexec/snapper-session-denials` and the
  gate check is `snapper/check-session-denials`. Both match only the session
  snap's own `profile=` or `label=`, never `peer_label=`.
- Tests: `tests/regressions/test_issue_5608_xfce_session_snap_is_strict.py`.

## What a devmode session would be denied

The boot gate saves `session-allowed.txt` in the `snapper-<desktop>-evidence`
artifact, also when the session did not start, if `serial.log` has a complete
report. It lists the `apparmor="ALLOWED"` lines of the session snap's profiles
and the seccomp lines of those profiles (`subj=`), without duplicates. The
report section is `--- apparmor session allowed`. It has at most 150 lines of
each kind (file, D-Bus, seccomp). A `snapper-cut:` line gives the total of a kind
that was cut. The list does not fail the gate. The kernel can drop audit lines
under load, so the list can be incomplete.
