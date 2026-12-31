---
symptom: "`brussels:xfce` stage 1 fails with `no readiness stamp below $XDG_RUNTIME_DIR`; the live journal repeats `xfce4-session: Cannot open display: .` about every second and `greetd.service` is `failed` (image-installer run 52637888595, USB and CD)"
area: "installer"
---

# The XFCE live session restarts in a loop with `Cannot open display`

**Symptom:** `brussels:xfce` stage 1 fails with `no readiness stamp below $XDG_RUNTIME_DIR`; the live journal repeats `xfce4-session: Cannot open display: .` about every second and `greetd.service` is `failed` (image-installer run 52637888595, USB and CD).
The `guest`
field of `*-stages.json` repeats, about every second:

```
xfce-wayland-session: xfwl4 on the user bus /run/user/1000/bus
/etc/xdg/xfce4/xinitrc: line 78: xrdb: command not found
xfce4-session: Cannot open display: .
```

`greetd.service` and `seatd.service` are `failed`.

**Measured cause:** The live launcher
(`installer-medium/frontends/xfce/wayland-session`) named the compositor only in
`XFCE4_SESSION_COMPOSITOR` and ran the image's `xinitrc`. The `xinitrc` of
`xfce4-session` 4.21.0 ends in
`exec ${XFCE4_SESSION_COMPOSITOR:-xfce4-session}`. In 4.21.3 it ends in
`exec xfce4-session`, so no compositor starts. 4.21.3 also runs `xrdb` at line
78, which matches the journal. tuna-os/brussels pins `xfce4-session-4.21.3`,
moved to the 4.21 December releases (tuna-os/brussels#469) and left GNOME OS for
greetd (tuna-os/brussels#424) after the earlier passing run 50446897017.

The artifact does not record the image digest of the failed run. Why
`seatd.service` failed is not known.

**Fix:** tunaOS#5126. When the `xinitrc` does not read the variable, the
launcher runs `xfwl4`, which starts `xfce4-session` itself (`xfwl4` 4.21.4
`src/app/cli.rs`). Test:
`tests/regressions/test_issue_5126_xfce_live_session_without_compositor_in_xinitrc.py`.
No VM run has confirmed the fix.
