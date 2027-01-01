---
symptom: "/usr/bin/gnome-setup: No such file or directory"
area: "installer"
---

# The live session of an Icefish medium never starts the installer

**Symptom:** stage 1 fails on USB and CD with `no readiness stamp below $XDG_RUNTIME_DIR` (image-installer run 53092916417, `icefish:gnome`). The log has `/usr/libexec/medium-live-gnome-setup: line 30: /usr/bin/gnome-setup: No such file or directory` and `/usr/libexec/medium-live-gdm-session: /usr/bin/python3: bad interpreter: No such file or directory`.

**Measured cause:** a NixOS root has no `/usr/bin`. `icefish/pkgs/medium-payload.nix` patched the bash scripts only: its build had no python3, and it skipped `usr/lib/medium-live`. The launcher kept the FHS path of gnome-setup.

**Fix:** the payload patches every script, names gnome-setup and the polkit rule's `grep` in the store, and its build fails when a script still names an interpreter or a program in `/usr/bin`. `icefish/modules/medium-live.nix` gives the live setup, `fishermand` and the finish step a PATH of store tools, and gives nix-ld the libraries that the medium's pinned systemd tools (built on Fedora) load. `icefish/tests/install-boot.nix` boots with `tunaos.live` and asserts `medium-live-setup`, the frontend's stamp and those libraries.

**Next fault, same boot:** `installer socket (io.systemd.SysInstall) skipped, unmet condition check ConditionPathExists=/usr/libexec/fishermand` (Build Icefish run 53100803334, job `gnome`). On Icefish a tmpfiles rule links `/usr/libexec`, and the sockets started before it, so the installer had no daemon to talk to. The sockets now start after `systemd-tmpfiles-setup.service`, and `install-boot` asserts `ConditionResult` for all four.

**Trap in the test:** the NixOS test driver runs each command with `pipefail`. `find /run/user ... | grep .` printed the stamp and still failed, because root cannot read the FUSE mounts there. Test the path itself.

A change in `icefish/` reaches the medium only after `build-icefish.yml` publishes a new image from `main`.
