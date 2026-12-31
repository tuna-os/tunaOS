---
symptom: "Mesa comparison installs and boots both guests, but times out with `no-live-guest-observation` and `plymouth-quit-wait.service/start running`"
area: "mesa"
---

# Mesa comparison installs and boots both guests, but times out with …

**Symptom:** Mesa comparison installs and boots both guests, but times out with `no-live-guest-observation` and `plymouth-quit-wait.service/start running`

**Measured cause:** [Run40997005201](https://github.com/tuna-os/tunaOS/actions/runs/40997005201), head `73ca947017a74a60aa3b0dd787066ab511286d6b`, retained zero probe/snapshot/renderer observations in either arm. The lab probe waited for Plymouth to quit before allowing GDM to start. The exact installed `gdm-47.0-24.el10_2` unit explicitly owns quitting Plymouth, while `plymouth-24.004.60-17.el10.alma.2` waits without a timeout: an execution dependency deadlock, not a measured Mesa negative verdict.

**Fix:** Remove only the lab probe's ordering after `plymouth-quit-wait.service`; retain udev readiness, pre-display ordering and all probe/greeter gates. A bounded native systemd reproduction must demonstrate the blocked old chain and probe → display → splash-wait completion with the corrected unit. This repair supplies no candidate Mesa/GDM verdict; review before authorizing any changed-head experiment.
