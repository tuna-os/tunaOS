---
symptom: "gurnard-pantheon first boot: Initial Setup finishes, then the greeter shows the new account as \"Account disabled\" and never offers a password field (iso-builder run 44516439600)"
area: "installer"
---

# gurnard-pantheon first boot: Initial Setup finishes, then the greeter shows the new …

**Symptom:** gurnard-pantheon first boot: Initial Setup finishes, then the greeter shows the new account as "Account disabled" and never offers a password field (iso-builder run 44516439600)

**Measured cause:** io.elementary.greeter makes the account's card while accounts-daemon has created it locked, before Initial Setup sets the password. The card keeps the stale locked state. /etc/shadow held a `$y$` hash.

**Fix:** `pantheon-greeter-refresh.sh` wraps Initial Setup; after a successful exit that left a login account it restarts lightdm.service (polkit allows the lightdm user that one restart).
