---
symptom: "Strict installed checks fail `not ok - SSH host keys were generated` on Debian/Ubuntu images that correctly ship sshd off with no keys ([#4446](https://github.com/tuna-os/tunaOS/issues/4446), iso-builder run 42488951825 plain + LUKS legs)"
area: "installer"
---

# Strict installed checks fail `not ok - SSH host keys were generated` on Debian/Ubuntu …

**Symptom:** Strict installed checks fail `not ok - SSH host keys were generated` on Debian/Ubuntu images that correctly ship sshd off with no keys ([#4446](https://github.com/tuna-os/tunaOS/issues/4446), iso-builder run 42488951825 plain + LUKS legs)

**Measured cause:** The gate in `e2e-runtime-checks.sh` treated `systemctl is-enabled` exit 0 as "enabled". On Debian/Ubuntu `sshd.service` is an alias of `ssh.service`, and `is-enabled` prints `alias` and exits 0 for aliases. The live serial captured `# ssh gate applies via sshd.service: is-enabled=alias is-active=inactive` followed by the failure. An alias is a name, not an enabled unit.

**Fix:** The gate matches an actual enabled state (`[[ "$state" == enabled* ]]`, keeping the `is-active` arm for running daemons) and still echoes the unit and both states on every application. Held by `tests/regressions/test_issue_4446_alias_sshd_must_not_apply_host_key_gate.py`. Any gate that branches on `is-enabled` must compare the printed state, never the bare exit status.
