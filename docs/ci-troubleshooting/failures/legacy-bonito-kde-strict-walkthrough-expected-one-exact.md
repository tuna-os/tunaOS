---
symptom: "bonito-kde strict walkthrough: `expected one exact control label: Get started; got 0` on both legs (iso-builder run 43819011919)"
area: "installer"
---

# bonito-kde strict walkthrough: `expected one exact control label: Get started; got 0` on …

**Symptom:** bonito-kde strict walkthrough: `expected one exact control label: Get started; got 0` on both legs (iso-builder run 43819011919)

**Measured cause:** A Plasma "Limited Connectivity" notification from NetworkManager's connectivity check covered the installer's Welcome button on the offline live session.

**Fix:** `customize-live.sh` writes `/etc/NetworkManager/conf.d/90-tunaos-live-no-connectivity-check.conf` (`[connectivity] enabled=false`) on live media only.
