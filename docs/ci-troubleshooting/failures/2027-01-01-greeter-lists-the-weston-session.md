---
symptom: "the session runs but its desktop shell does not: no xfce4-panel"
area: "installer"
---

# Stage 6 finds no xfce4-panel: the user logged in to Weston

**Symptom.** `brussels:xfce`, image-installer run 53091830167 (`main`,
2027-01-01). USB passed all seven stages. CD failed stage 6, and with it stage 7:

```
desktop-status: fail: the session runs but its desktop shell does not: no xfce4-panel
```

**Cause.** The processes of the user `tester` in the same log:

```
1692 weston
1710 /usr/libexec/weston-keyboard
1711 /usr/libexec/weston-desktop-shell
```

There is no `xfwl4`, no crash and no core dump. The image has two session
files: `xfwl4.desktop`, and the `weston.desktop` that the `weston` package
installs. Weston is there only to draw the login screen. regreet offers both
sessions, and nothing in the image sets a default, so one lane got XFCE and the
other got Weston. The greeter's own Weston is a different process: it
runs as `greeter` with `--shell=kiosk-shell.so`.

**Fix.** The image must list one session. tuna-os/brussels#481 removes
`weston*.desktop` at export and fails the export if any other session is left.
It is open. Do not rerun the cell to get a green: the result depends on which
session the greeter preselects.

**Look here first.** When stage 6 misses the shell of a desktop, read
`shell-diagnostics` in the group `*-stages.json` of the job log. A compositor of
another desktop there means a wrong session, not a crash.
