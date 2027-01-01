---
symptom: "A package-list test passes, but the Tuna image does not have GRD or shares the screen by default"
area: "build"
---

# A package-list test passes, but the Tuna image does not have GRD or shares the screen by …

**Symptom:** A package-list test passes, but the Tuna image does not have GRD or shares the screen by default

**Measured cause:** A test of the source list does not examine the installed image. A generated Arch adapter can replace the list.

**Fix:** The desktop contract examines the built image. It runs [`grdctl --help`](https://man.archlinux.org/man/grdctl.1) and finds the daemon. It requires the system unit and the user unit. It reads the RDP schema and requires `enable` to be `false`. If the package goes, this contract fails. It does not test a listener, credentials, login or a client.
