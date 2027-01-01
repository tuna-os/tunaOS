---
symptom: "boot gate: AppArmor denied the tuna session"
area: "boot"
---

# #5608: what the strictly confined Tuna session needs

## Symptom

`gate (tuna)` of `build-snapper.yml` with a `strict` `tuna-desktop-session`
prints:

```
boot gate: AppArmor denied the tuna session
```

## Cause

The accesses below have no grant in the recipe of run 53082766604. Measured in
the artifact `snapper-tuna-evidence` of that run, `devmode` session:
`session-allowed.txt` has no `snapper-cut:` line, and `session-denials.txt` is
empty, which says nothing about `strict`. The session had the
`login-session-control` and `hardware-observe` connections.

## Fix: lines and answers

The D-Bus and file rules were read in the snapd fork at f28d679 with the
Snapper patches. The `systemctl` calls were read in `tuna-desktop`
v1.0.0-beta.3, `crates/compositor/src/session_services.rs`.

| Recorded lines | Answer |
| --- | --- |
| 21 `dbus_bind` names on the session bus, listed below | A `dbus` slot for each. |
| login1 `GetUser`, `CanRebootToBootLoaderMenu`, `Properties.Get` on `user/_1000`, `/run/systemd/sessions/2` | `login-session-observe`. Tuna needs it, like Xfce. |
| login1 `Ping`, `bind` of `@*/bus/tuna-compositor/system` | `shutdown` |
| `Accounts` `Properties.Get` | `accountsservice`, to `accountsservice:accountsservice` |
| polkit `RegisterAuthenticationAgent`, `CheckAuthorization`, `Changed` | `polkit-agent` |
| NetworkManager `GetAll`, `GetDevices`, `AgentManager.Register` | `network-manager`, to `network-manager:service`. It gives control of the network. The read-only `network-manager-observe` has no `Register`. The GNOME session connects the same plug. |
| `/etc/fstab`, `/proc/*/mounts`, `/proc/*/mountinfo`, `/run/mount/utab` | `mount-observe` |
| `/proc/*/attr/current` by the thread `sandbox-metadat` | A rule for the snap named `tuna-desktop-session` only, `snapper/snapd/0009-session-snap-tuna-record.patch`. |
| `exec` of `/usr/bin/systemctl` by `tuna-compositor`, all lines of `systemctl` and its `//null-` profile, with the inherited `/dev/udmabuf` | Removed in the snap: `systemctl` on the session's `PATH` is a script that exits 1. |
| `loaders.cache` of `gnome-desktop-runtime` by `tuna-shell-gtk` | `run-session.sh` unsets `GDK_PIXBUF_MODULE_FILE`. That the variable is the source is inferred from the path. |

The 21 names:

- `org.freedesktop.`: `Notifications`, `a11y.Manager`,
  `impl.portal.desktop.tuna`
- `org.gnome.Mutter.`: `ColorManager`, `DisplayConfig`, `IdleMonitor`,
  `InputCapture`, `RemoteDesktop`, `ScreenCast`, `ServiceChannel`
- `org.gnome.`: `ScreenSaver`, `SessionManager`, `SettingsDaemon.Color`,
  `Shell`
- `org.gnome.Shell.`: `AudioDeviceSelection`, `Brightness`, `Introspect`,
  `Screencast`, `Screenshot`, `Wacom.PadOsd`
- `org.kde.StatusNotifierWatcher`

The `systemctl` calls did nothing before this change. `serial.log` has
`session services: display environment import failed`, which the compositor
prints when both its `systemctl` call and its `gdbus` call fail.

`wayland` slot rules of patches 0005 to 0008 apply to Tuna too, so the record
has no line for `lsm_get_self_attr`, the AppArmor query of `dbus-daemon` or an
open of `/dev/udmabuf`.

## The lock screen, which no record shows

`tuna-compositor` locks the session after five minutes without input
(`crates/compositor/src/lock.rs`) and checks the password with PAM in a copy of
itself, inside the snap's profile (`pam.rs`, `pam_helper.rs`). The gate does not
lock the session, so the record has no line for it. Without these grants a
`strict` user cannot unlock. The answers come from `tuna-desktop`
v1.0.0-beta.3 and the snapd sources, not from a run.

| Access | Answer |
| --- | --- |
| `exec` of `/usr/sbin/unix_chkpwd` and `/usr/sbin/pam_extrausers_chkpwd`, `/run/faillock/`, the audit socket | `pam-unix-chkpwd`. `0009` offers its slot on classic. |
| The service file. The package's `tuna-lock` only includes `login`, and it is inside the snap, where PAM does not look. | `run-session.sh` sets `TUNA_PAM_SERVICE=login`. |
| `/etc/pam.d/`, `/etc/security/`, `/etc/login.defs`, `/etc/nologin`, `/run/nologin` | A rule for the snap named `tuna-desktop-session` only, in `0009`. The interface does not include them. |

PAM may also try to read `/etc/shadow` or `/var/lib/extrausers/shadow` before it
runs a helper. That is not granted: the helper reads the file. A denial line for
it after an unlock is expected.

## Not granted

`tuna-compositor` and `tuna-shell-gtk` made seccomp calls 141 (`setpriority`)
and 203 (`sched_setaffinity`). A `strict` session is refused both. A search of
the `tuna-desktop` sources found no call of either, so the callers are likely
libraries; their sources were not read. The strict Xfce session of run
53082766604 ran with the same two refusals. That they are not fatal for Tuna is
not measured.

## Not proven

No `strict` Tuna session has run. Strict Tuna is unproven until `gate (tuna)`
passes.

Lock and unlock are unproven, also after a green `gate (tuna)`: the gate does
not lock the session. To prove them, lock a `strict` session, unlock it with the
password and read the denials.

The record can lack lines: the kernel can drop audit lines, and an access that
the session makes only on use was not exercised. Also not exercised: the network
menu, an authentication dialog, fingerprint unlock (no `fprintd` plug) and
starting an application from the shell. If the gate fails with no narrow answer, set the
recipe back to `devmode` and keep this record.
