---
symptom: "`aa-exec -p fishermand` stops because the profile does not exist, or an Icefish install under the enforced `fishermand` profile stops with `apparmor=\"DENIED\"` on `systemd-repart` ([#5487](https://github.com/tuna-os/tunaOS/issues/5487))"
area: "installer"
legacy_row: 190
---

# `aa-exec -p fishermand` stops because the profile does not exist, or an Icefish install …

**Symptom:** `aa-exec -p fishermand` stops because the profile does not exist, or an Icefish install under the enforced `fishermand` profile stops with `apparmor="DENIED"` on `systemd-repart` ([#5487](https://github.com/tuna-os/tunaOS/issues/5487))

**Measured cause:** Two causes. A profile that starts with a path has that path as its kernel name; the `security.apparmor.policies` key names only the file. The first rule set gave no execute permission below `/run/medium-sysinstall-ext`, where `medium-fishermand` mounts the pinned systemd tools. A read-only Varlink call does not run them, so the gate showed no event.

**Fix:** The profile is `profile fishermand <path>`. `apparmor_parser -N FILE` prints the name of a profile without a kernel. The rules now follow the daemon source at `fisherman_ref`, and `tests/test_icefish_apparmor_install_path.py` checks them. Read that source again when the pin moves. A full install under the profile is not run.
