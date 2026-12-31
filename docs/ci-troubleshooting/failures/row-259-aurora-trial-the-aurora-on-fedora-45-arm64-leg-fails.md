---
symptom: "`Aurora trial`: the `aurora on Fedora 45 (arm64)` leg fails in `Build the local image` (run 51592163137, [#6090](https://github.com/tuna-os/tunaOS/issues/6090))"
area: "build"
legacy_row: 259
---

# `Aurora trial`: the `aurora on Fedora 45 (arm64)` leg fails in `Build the local image` …

**Symptom:** `Aurora trial`: the `aurora on Fedora 45 (arm64)` leg fails in `Build the local image` (run 51592163137, [#6090](https://github.com/tuna-os/tunaOS/issues/6090))

**Measured cause:** Inferred; the log of this run was not read. The kernel's `%posttrans` runs `kernel-install`, and rpm-ostree's `05-rpmostree.install` runs dracut. Dracut cannot rename its output into the tmpfs `/boot` (`Invalid cross-device link (os error 18)`), so dnf fails the transaction (recorded for run 51578384441).

**Fix:** `build_scripts/asahi/install-aurora-stack.sh` links `05-rpmostree.install` and `50-dracut.install` in `/etc/kernel/install.d` to `/dev/null` for the install, then removes its links. `asahi.sh` builds the initramfs afterwards.
