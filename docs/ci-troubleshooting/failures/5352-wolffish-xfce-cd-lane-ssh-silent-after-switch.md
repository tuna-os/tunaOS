---
symptom: "the VM did not come back after the reboot"
area: "installer"
---

# wolffish:xfce CD lane: stage 7 times out with the greeter on screen

**Symptom:** `switch-rollback` fails with
"the VM did not come back after the reboot" and
`guest: no answer: ssh does not answer on the switched boot`
(image-installer run 53208474194, `wolffish:xfce`, CD lane). The USB lane of the
same run passed all seven stages.

**Measured (artifact `image-installer-wolffish-xfce`):**

- Stages 1 to 6 passed on both lanes. `fisherman_ref` is `58dd8cd3` on both.
- Both lanes started stage 7 from baseline `sha256:5037f27de82d…` and switched to
  `ghcr.io/tuna-os/wolffish@sha256:e049b90ba1ba…`. The `bootc switch` output is
  identical, and it ended with `rc=0` in the first sample in both lanes.
- The CD lane typed the disk passphrase once on the switched boot
  (`cdrom-unlock-typed-1741.png`, the wolf splash). `cdrom-7-failed.png` shows the
  greeter, clock `23:01`, about 600 s after the reboot, so the boot reached
  greetd. `serial-cdrom-installed.log` ends with `TUNAOS_DESKTOP_CONTRACT_OK` and
  `TUNAOS_BRANDING_OK` of that boot.
- The serial log of the switched boot has no kernel or sshd lines in either lane
  (the USB lane's switched boot is equally silent and SSH answered there), so the
  log cannot say why the CD lane's SSH got no boot id.

**Cause:** not established. The guest booted the candidate and showed the greeter;
the harness got no `boot_id` from SSH in 600 s. `reboot_to` kept no record of what
SSH answered (a hang, a refusal or a wrong key look the same, and ssh exits 255
with empty stdout for all three), and
`switched_boot_diagnostics` could not run because SSH did not answer. One lane
failed and one passed on the same image and pin, so a defect in the image is not
shown; a hung sshd, a port-forward fault or a timeout on that runner are all still
possible.

**Change:** `reboot_to` now ends with the return code, output and stderr of the
last SSH attempt (`root_shell` keeps stderr in `root.stderr`), so the next failure
names which of these it is (`Connection refused`, `Permission denied (publickey)`,
a reset, or a timeout)
(`tests/regressions/test_issue_5352_reboot_timeout_names_the_last_ssh_answer.py`).
The next run of `wolffish:xfce` must be read for that line before anything else is
changed.
