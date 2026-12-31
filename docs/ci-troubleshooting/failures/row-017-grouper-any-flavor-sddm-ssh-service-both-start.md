---
symptom: "grouper (any flavor) — `sddm`/`ssh.service` both start successfully, but SSH never connects; VM eventually shuts itself down"
area: "desktop"
legacy_row: 17
---

# grouper (any flavor) — `sddm`/`ssh.service` both start successfully, but SSH never …

**Symptom:** grouper (any flavor) — `sddm`/`ssh.service` both start successfully, but SSH never connects; VM eventually shuts itself down

**Root cause:** Serial log never reaches `network.target`/`network-online.target` — no DHCP/network-configuration service (systemd-networkd, NetworkManager) ever runs in grouper's live squash, so `eth0` never gets an IP and QEMU's `hostfwd` can't reach it at the TCP/IP level even though sshd is listening

**Fix:** Not fixed — a foundational live-ISO networking gap for the Ubuntu variant, affects every grouper flavor uniformly regardless of desktop, unrelated to fisherman/install logic. Needs its own investigation into what network service grouper's live squash should enable
