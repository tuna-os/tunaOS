---
symptom: "TUNAOS_BRANDING_FAIL variant=albacore desktop=gnome failed=fastfetch"
area: "boot"
---

# `failed=fastfetch` only on a system installed from a renamed image (#6435)

**Symptom.** `tunaos-branding-contract.service` is failed on a fresh
`albacore:gnome` install (escape-hatch run 52602570931, `ostree-rebase-plan`
baseline), while a direct boot of the image passes:

```
TUNAOS_BRANDING_FAIL variant=albacore desktop=gnome failed=fastfetch
```

**Cause.** escape-hatch `bootc-migrate/tests/run-e2e.sh` does not install the
published image. It builds `localhost/e2e-bluefin-ssh:latest` FROM it (to
enable sshd) and installs that. fastfetch's `image` line prints the booted
reference (`/usr/libexec/tunaos/fetch-image`), and `check_fastfetch` searched
the whole output for `bluefin`, `aurora`, `bazzite` and `ublue`. This is read
from the two sources and reproduced with a stub fastfetch; the run's
`TUNAOS_BRANDING_REPORT` detail was not read.

**Fix.** `check_fastfetch` leaves the `image` line out of that search: the
reference is where the system updates from, not what it calls itself. The
`system` line and all other lines are still judged. Test:
`tests/bats/test_branding_runtime.bats`, "the image line's reference is not
branding (#6435)". escape-hatch can remove its allowlist entry after the fix
reaches the promoted image.
