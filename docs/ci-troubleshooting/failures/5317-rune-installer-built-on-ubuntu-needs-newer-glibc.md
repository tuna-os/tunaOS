---
symptom: "needs glibc 2.43, and the oldest cell has 2.39"
area: "ci"
---

# The installer on Rune does not build for Snapper: check-glibc refuses it

## Symptom

`snapper/medium-payload.sh` builds `bootc-installer-niri` on Ubuntu 26.04 for
12 minutes, then stops:

```text
check-glibc: .../bootc-installer-niri needs glibc 2.43, and the oldest cell has 2.39:
0000000000000000      DF *UND*	0000000000000000 (GLIBC_2.43) atan2f
0000000000000000      DF *UND*	0000000000000000 (GLIBC_2.43) asinf
0000000000000000      DF *UND*	0000000000000000 (GLIBC_2.43) acosf
```

`bootc-installer-kde` stops the same way. Measured in an `ubuntu:26.04`
container on 2027-01-01, before any CI run.

## Cause

glibc 2.43 has new versions of some math symbols, and a program that is linked
on Ubuntu 26.04 takes them. `rune/check-glibc` holds every program to glibc
2.39, the one of the oldest cell, because the other media share one Fedora
builder. Snapper's payload goes into one image only, whose base is Ubuntu 26.04
too, so the limit was wrong for it, not the program.

## Fix

`medium-payload.sh` reads the glibc version of the base from its `libc.so.6` and
gives it to `check-glibc` in `MEDIUM_OLDEST_GLIBC`. The check still runs: a
builder that is newer than the base fails.
