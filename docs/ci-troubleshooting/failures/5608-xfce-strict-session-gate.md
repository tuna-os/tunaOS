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
report section is `--- apparmor session allowed`. It has at most 400 file lines,
and 150 D-Bus and 150 seccomp lines. A `snapper-cut:` line gives the total of a
kind that was cut. The list does not fail the gate. The kernel can drop audit lines
under load, so the list can be incomplete.

## Grouped record of run 52779447825

Artifact `snapper-xfce-evidence`, `devmode` session, `gate (xfce)` passed.
`session-allowed.txt` has one cut: `snapper-cut: file: 384 lines, first 150
shown`. The list is sorted, so the lines after `file_perm` for
`/sys/kernel/security/apparmor/features/mount/` are missing, among them every
`open`, `mknod` and `unlink` line. The D-Bus and seccomp lines are not cut.

### Plugs of existing interfaces (granted)

| Recorded lines | Plug and connection |
| --- | --- |
| `Accounts.FindUserByName`, `Properties.Set` on `User1000` | `accountsservice`, to `accountsservice:accountsservice` |
| `/proc/*/mounts`, `/proc/*/mountinfo`, `/etc/fstab`, `/run/mount/utab` | `mount-observe` |
| `login1.Manager.Can{PowerOff,Reboot,Suspend,Hibernate,HybridSleep}`, labwc `bind` of `@*/bus/labwc/system` | `shutdown` |

### Bus names (granted)

A `dbus` slot on the session bus for each `dbus_bind` line:
`org.freedesktop.FileManager1`, `org.freedesktop.Notifications`,
`org.gtk.Settings`, `org.kde.StatusNotifierWatcher`, and `org.xfce.`
`FileManager`, `Notifyd`, `Panel`, `SessionManager`, `SettingsDaemon`,
`Thunar`, `Xfconf`, `xfdesktop`.

### No interface gives it (`snapper/snapd/0005-session-snap-xfce-record.patch`)

| Recorded lines | Rule |
| --- | --- |
| `/dev/shm/wlroots-*`: labwc `chmod` and `mmap` (wr), its clients `mmap` (r) | wayland permanent slot, `owner`, `rw` |
| `dbus-daemon`, `/sys/kernel/security/apparmor/.access` (r, w) | wayland permanent slot, `rw` |
| `login1` `org.freedesktop.DBus.Peer.Ping` | `shutdown` |

### Still denied under `strict`

The gate fails on any denial, so each of these needs an answer before the flip.

- `snap run` inside the session. `dbus-daemon` logged the caller
  `/snap/bin/ubuntu-desktop-session.xdg-user-dirs-gtk` with the Xfce label.
  The lines of the `ubuntu-desktop-` command fit it: `/run/snapd.socket`, exec
  of `snap-seccomp` and `systemctl`, `StartTransientUnit`, the AppArmor feature
  files, `/snap/snapd/` and `/snap/ubuntu-desktop-session/` files.
- `xfce4-session` reads `/etc/xdg/autostart/`. Only the `desktop` slot grants
  it. The session reading the host entries is the likely source of the
  `snap run` above: not measured.
- `systemctl` run by `labwc` and `sh`, `ssh-agent` run by `xfce4-session`, and
  the lines of their `//null-` profiles.
- `/etc/writable/vconsole.conf`, read by `sed` in `run-session.sh`. Without it
  the keyboard layout is `us`.
- `/sys/fs/cgroup/user.slice/**/cpu.max`. `systemd-user-control` grants it and
  `/run/snapd.socket`, and much more, so it is not plugged.
- `/dev/udmabuf`, recorded as a descriptor that `systemctl` inherited.
  `opengl` does not grant it.
- seccomp: `setpriority` (141) and `sched_setaffinity` (203) by `labwc`,
  `pidfd_send_signal` (424) by `snap`, `lsm_get_self_attr` (459) by
  `dbus-daemon`.

Not proven: no `strict` session has run with these grants.

## Record of run 52883354798 (after the grants)

Artifact `snapper-xfce-evidence` of `gate (xfce)`, `devmode` session.
`session-denials.txt` is empty, which says nothing about `strict`: `devmode`
denies nothing. `session-allowed.txt` still has one cut:
`snapper-cut: file: 301 lines, first 150 shown`. The list is sorted and ends
inside the `file_perm` lines, so the other 151 file lines are not known. The
file cap is now 400, above the 384 and 301 lines of the two records. The next
gate is the first that can show the whole list.

The D-Bus list is one line (`StartTransientUnit`), and the record has no line
for the bus names, `Accounts` or login1 `Ping`. The seccomp list is the same
four calls as above.

**Host autostart.** `xfce4-session` read `/etc/xdg/`, `/etc/xdg/autostart/` and
two entries, `user-dirs-update-gtk.desktop` and `xdg-user-dirs.desktop`,
although the recipe sets `XDG_CONFIG_DIRS: $SNAP/etc/xdg`. The recipe now has a
layout that binds `$SNAP/etc/xdg` to `/etc/xdg`, so the session sees only the
entries of its own packages. `run-session.sh` already runs
`xdg-user-dirs-update`. The GTK dialog that renames the user directories after a
language change no longer runs in this session. The installer's live entry is
not affected: `snapper/medium-payload.sh` moves it out of `/etc/xdg/autostart`.

Not measured: no run has this layout. The `snap run` lines (`ubuntu-desktop-`,
`snap-seccomp`, `/run/snapd.socket`, `StartTransientUnit`, the AppArmor feature
files) should be gone from the next record if the host entry is their source.

### Still open after this record

| Recorded lines | Why it stays open |
| --- | --- |
| `systemctl` by `labwc` and `sh`, `ssh-agent` by `xfce4-session` | A grant is an exec rule or `systemd-user-control`, both broad. |
| `/etc/writable/vconsole.conf` by `sed` | The file is owned by root, so an owner-scoped rule does not match it. |
| `cpu.max` under `/sys/fs/cgroup/user.slice/` | Only `systemd-user-control` grants it. |
| `/dev/udmabuf` inherited by `systemctl` | `opengl` does not grant it. |
| seccomp 141, 203, 459 | `labwc` and `dbus-daemon`. Not examined. The boot gate reads AppArmor lines only. |
| seccomp 424 by `snap` | Comes with `snap run`; see above. |

Strict Xfce is unproven.

## Record of run 52963358121 (whole list)

Artifact `snapper-xfce-evidence` of `gate (xfce)`, head c2671ca22, `devmode`
session. It is the first record with the `/etc/xdg` layout and the 400-line file
cap. `session-allowed.txt` has 162 lines and no `snapper-cut:` line.
`session-denials.txt` is empty, which says nothing about `strict`.

- The `snap run` lines are gone: no `/snap/bin`, `/run/snapd.socket`,
  `snap-seccomp`, `StartTransientUnit` or seccomp 424.
- The host `/etc/xdg` reads are gone: no line names `/etc/xdg`.
- No D-Bus line, and no `/dev/shm/wlroots-*` or AppArmor `.access` line.

**How the lines were judged.** The gate loads snapd with patches 0001-0005 and
the connections of `connections.txt`. In complain mode, AppArmor logs `ALLOWED`
for an access that no loaded rule grants, so each line of the session profile
needs an answer. A line of a `//null-` profile comes from a program that ran
after such an `exec`. It goes away with the `exec` and is not judged alone. A
`deny` rule is silent in the log, and the kernel can drop lines.

### Lines and answers

The callers were read in the sources of `xfce4-session` 4.20.4 and `labwc`
0.9.3, and in the Ubuntu packages that the snap stages.

| Recorded lines | Source | Answer |
| --- | --- | --- |
| `ssh-agent` run by `xfce4-session`, `~/.ssh/agent/`, its `//null-` lines | `xfsm_startup_init`: xfconf key `/startup/ssh-agent/enabled`, true by default | The recipe sets the key to false. The Xfce session has no SSH agent of its own. |
| `systemctl` run by `labwc` | The activation-environment update of `labwc` | `LABWC_UPDATE_ACTIVATION_ENV=0`. `--startup` runs `dbus-update-activation-environment` for the private bus. |
| `systemctl` run by `sh`, its `//null-` lines, inherited `/dev/udmabuf` | `Exec=` of `/etc/xdg/autostart/xfce4-notifyd.desktop` | The recipe starts `xfce4-notifyd` directly. |
| `/home/gate/.ICEauthority` (`mknod`, `open`) | ICE in `xfce4-session` | `ICEAUTHORITY` in the runtime directory of the snap. |
| `/etc/writable/vconsole.conf` by `sed` | `run-session.sh` reads `/etc/default/keyboard` | Read-only rule, `snapper/snapd/0006-session-snap-xfce-reads.patch`. |
| `cpu.max` under `/sys/fs/cgroup/user.slice/` by `blocking-2` | A thread pool sizing itself (inferred from the thread name) | Read-only rule in the same patch. |

### Still open

| Recorded lines | Why it stays open | Effect under `strict` |
| --- | --- | --- |
| `open` (wr) of `/dev/udmabuf` by `labwc` | It is a write grant, and no interface of this snapd has it. | Not measured. |
| seccomp 141 (`setpriority`) and 203 (`sched_setaffinity`) by `labwc` | An AppArmor rule does not answer seccomp. | Not measured. The boot gate does not read seccomp lines. |
| seccomp 459 (`lsm_get_self_attr`) by `dbus-daemon` | As above. | Not measured. |

Not measured: no run has these changes, and no `strict` session has run with
them. The next record must confirm that the answered lines are gone, and shows
any line that the removed programs hid. Strict Xfce is unproven.

## A recipe test passes locally and fails in Unit Tests

**Symptom:** `AssertionError: sh: 2: Syntax error: Bad function name` from
`test_notifyd_starts_without_systemctl` and
`test_xfce4_session_starts_no_ssh_agent`.

**Cause:** the tests stubbed `glib-compile-schemas` as a shell function and ran
it with `sh`. On the Ubuntu runner `sh` is dash, which rejects a hyphen in a
function name. Where `sh` is bash, the same tests pass.

**Fix:** run the recipe's `override-prime` with `bash`, as snapcraft does.

## Record of run 53002465231 (after the sources were removed)

Artifact `snapper-xfce-evidence` of `gate (xfce)`, head c1821771c, `devmode`
session; the gate passed. `session-denials.txt` is empty, which says nothing
about `strict`. `session-allowed.txt` is whole (no `snapper-cut:` line) and has
four lines.

**The answered lines are gone:** no `ssh-agent`, `systemctl`, `//null-`,
`.ICEauthority`, `vconsole.conf` or `cpu.max` line. The removed programs had
hidden no other line.

| Recorded line | Answer |
| --- | --- |
| `open` (wr) of `/dev/udmabuf` by `labwc` | AppArmor rule and udev tag, `snapper/snapd/0007-session-snap-udmabuf.patch`. |
| seccomp 141 (`setpriority`) and 203 (`sched_setaffinity`) by `labwc` | Not an AppArmor line. Not answered. |
| seccomp 459 (`lsm_get_self_attr`) by `dbus-daemon` | As above. |

**Who opens `/dev/udmabuf`.** Mesa 26.0.8 llvmpipe
(`src/gallium/drivers/llvmpipe/lp_screen.c`) opens it when it creates its
screen, without `O_CLOEXEC`, which fits the descriptor that `systemctl`
inherited in run 52779447825. No Mesa setting stops the open. wlroots 0.19
opens it in its own udmabuf allocator only without a DRM device
(`render/allocator/allocator.c`). `WLR_RENDERER=pixman` would keep Mesa out of
`labwc`, and would also turn off GPU rendering on hardware that has it, so it
is not used.

**Device cgroup.** The `wayland` slot tags devices for the session
(`UDevPermanentSlot`), so a `strict` session has a device cgroup. The AppArmor
rule alone would leave the open refused; the patch also tags `udmabuf`.

The recipe was set to `strict` with these answers; see the next section for the
result.

## Strict run 53019784619 did not start

**Symptom.** `gate (xfce)` (job 164170009961, commit 3bd01978d) with
`confinement: strict`, patches 0001-0007 and the grants above. The snap built,
the image built and the install passed. The step `Boot gate (the session must
start)` used its full 30 minutes:

```
boot gate: the xfce session did not start in 30 min
Process completed with exit code 1.
```

The gnome, kde, cosmic, niri, tuna and pantheon gates passed in the same run.

**Cause.** Measured in `serial.log` of the artifact of that run: seccomp
refused `lsm_get_self_attr` (459) to the private `dbus-daemon`, and the daemon
ended.

```
SECCOMP ... comm="dbus-daemon" syscall=459 code=0x50000
dbus-daemon[43262]: Failed to start message bus: Error getting AppArmor context of bus: Operation not permitted
dbus-run-session: dbus-daemon exited with code 1
...
dbus-update-activation-environment: error: unable to connect to D-Bus: Failed to connect to socket /tmp/dbus-eQvW6y67g9: No such file or directory
```

`labwc` and `xfce4-session` still started, with no session bus. `xfce4-panel`,
the process the gate waits for, is not in the process list. That the missing bus
is why the panel did not start is inferred: no line of the panel or of `xfconfd`
is in the evidence.

libapparmor reads the label with this call and falls back to `/proc` on
`ENOSYS` only (the `libseccomp` part of snapd's `build-aux/snap/snapcraft.yaml`
says so). The filter returns `EPERM`.

Also measured in that artifact:

- The `apparmor session denials` section is complete (the report has its end
  line) and empty. No `DENIED` line names the Xfce profile or its
  `snap-update-ns` profile. There is no device cgroup refusal.
- No libseat error and no `cannot` line of `run-session.sh`. The seat error of
  run 52425515838 did not come back.
- `connections.txt` has the six Xfce connections, and the `snapper-connect`
  journal has no `FAILED` line for the Xfce snap.
- `labwc` was refused 141 (`setpriority`) and 203 (`sched_setaffinity`) and ran
  on, so they are not granted.
- The `gate session output` section is cut at 200 lines, most of them a repeated
  `ls` error. `serial.log` has 13 reports with the same first lines.

**Fix.** `snapper/snapd/0008-session-snap-dbus-label.patch` adds
`lsm_get_self_attr` to the seccomp rules of the `wayland` permanent slot, and
the recipe is `strict` again. It is inferred that the `snap-seccomp` of the
image knows the name of the call.

Strict Xfce is unproven until `gate (xfce)` passes with `strict`. The session
can meet a further refusal now that the bus can start.

## Strict run 53082766604 passed

`gate (xfce)` (job 164379681911, head 1af2cf1e7, merged as #6663) passed with
`confinement: strict`. Measured in `snapper-xfce-evidence` of that run:

- `facts.txt` has `session denials: none`, and `session-denials.txt` is empty.
- `lifecycle.log` ends with `lifecycle passed: N -> switch -> N+1 -> rollback
  -> N`, and `live.log` with `live passed`.
- `session.png`, `final.png` and `live-session.png` show the panel, the desktop
  icons and the dock, with no wallpaper.
- `labwc` was refused seccomp 141 and 203 and ran on.

Proven: strict Xfce starts in QEMU and passes the three checks above. This
replaces every "unproven" line about strict Xfce above. Not proven: real
hardware, and the wallpaper, which the pictures do not show.
