---
symptom: "EL10 XFCE (`skipjack`, `yellowfin`, `albacore`) installed boot: gtkgreet's \"Command to run on login\" box is empty, and a login PAM accepts returns to the greeter with no session"
area: "boot"
---

# EL10 XFCE (`skipjack`, `yellowfin`, `albacore`) installed boot: gtkgreet's "Command to …

**Symptom:** EL10 XFCE (`skipjack`, `yellowfin`, `albacore`) installed boot: gtkgreet's "Command to run on login" box is empty, and a login PAM accepts returns to the greeter with no session

**Measured cause:** gtkgreet offers `-c` plus the lines of `/etc/greetd/environments`. `xfce-greeter.sh` wrote its own greetd config (`cage -s -- gtkgreet -l`) with no `-c`, and the `repo.tunaos.org/xfce` `gtkgreet-0.8-1.el10` RPM ships no environments file (`rpm -qlp`). Skipjack build job 130061913083 shows greetd from the COPR and this config. It is the niri defect of #4491, in a second copy of the greeter setup.

**Fix:** The xfce manifest runs `greetd-gtkgreet.sh` after `xfce-greeter.sh`, which now writes no greetd config. The shared script writes the session list from `/usr/share/wayland-sessions` (`startxfce4 --wayland`), resolves the greeter account, and adds the software-rendering wrapper. The desktop contract follows the wrapper and fails when the session list is empty.
