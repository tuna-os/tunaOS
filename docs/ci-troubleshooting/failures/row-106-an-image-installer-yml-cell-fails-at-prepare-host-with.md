---
symptom: "An `image-installer.yml` cell fails at `Prepare host` with `The action 'Prepare host' has timed out after 25 minutes`. The test never starts, and the log ends in slow `Get:NNN http://us-west-2.ec2.archive.ubuntu.com` lines (runs 46714406289, 46703632252)"
area: "installer"
legacy_row: 106
---

# An `image-installer.yml` cell fails at `Prepare host` with …

**Symptom:** An `image-installer.yml` cell fails at `Prepare host` with `The action 'Prepare host' has timed out after 25 minutes`. The test never starts, and the log ends in slow `Get:NNN http://us-west-2.ec2.archive.ubuntu.com` lines (runs 46714406289, 46703632252)

**Measured cause:** The Ubuntu mirror served one package every 2-20 s. Each cell downloaded about 150 packages, plus `linux-modules-extra` on a GPU cell

**Fix:** `Prepare host` points apt at `~/apt-archives`, and `actions/cache` keeps the `.deb` files there for each ISO week. A cell then downloads only what changed since the last saved run.
