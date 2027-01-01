---
symptom: "upstream snap plasma-desktop-session failed to build"
area: "ci"
---

# `gate (kde)`: "upstream snap plasma-desktop-session failed to build"

## Symptom

`upstream snap plasma-desktop-session failed to build`

`build-snapper.yml`, step "Build the in-house session snaps", `kde` only.
Inside snapcraft's LXD instance: `Failed to refresh package list: failed to
run apt update.`

## Cause

Run 52889287451, job 163738770125, all three tries:

    Err:5 http://archive.neon.kde.org/release resolute InRelease
      502  Bad Gateway [IP: 212.102.46.11 80]

KDE neon's archive was down. A KDE forum thread reports maintenance with no
return date: <https://discuss.kde.org/t/kde-neon-repos-down-again/52908>.

## Fix

The gate job sets `UPSTREAM_FALLBACK=1`. After three failed tries,
`snapper/ci.sh` then takes the recipe's release asset, pinned by sha256 in
`snapper/snaps/plasma-desktop-session/upstream.env`, and records `FALLBACK`
in `facts.txt`. `publish (kde)` gets no fallback and stays red until neon
answers again.

snapcraft's apt lines are only in its own log; `snapcraft_log_tail` prints
its end in the job log.
