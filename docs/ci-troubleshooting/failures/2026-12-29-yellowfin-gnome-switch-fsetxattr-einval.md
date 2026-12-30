---
symptom: "fsetxattr(security.selinux): Invalid argument"
area: "installer"
---

# `bootc switch` fails on installed `yellowfin:gnome`

**Symptom:** Stage 7 (`switch-rollback`) of `image-installer.yml` run
52575176467 (`yellowfin:gnome` amd64) failed on the CD-ROM and USB lanes:

```text
layers already present: 19; layers needed: 46 (1.7 GB)
error: Switching: Switching (ostree): Pulling: Importing: Writing merged filesystem to mtree: Writing content object: Setting xattrs: fsetxattr(security.selinux): Invalid argument
```

The booted digest was `sha256:c8c4dd466f5d…` (the medium's image, SELinux
`Enforcing`). The target was `ghcr.io/tuna-os/yellowfin@sha256:9a7d63b114f8…`.
`bootc switch` exited 1 about two minutes after it started, with 51 GB of disk
and 6.6 GB of memory free.

Seen again in run 52662493287 on the CD-ROM lane (target
`ghcr.io/tuna-os/yellowfin@sha256:ab03e74eed86…`).

**Measured cause:** unknown. The kernel refused a SELinux label while ostree
wrote a file of the target image. The evidence names neither the file nor the
label. One hypothesis, not measured: the target carries a label that the booted
policy does not define. `hummingbird:tuna` shows the same error (run
52116840296, `docs/WHAT-WE-CAN-PROVE.md`).

**Fix:** none yet. The harness runs a plain `bootc switch`, as a user does, so it
has no workaround. To find the cause, list the labels of the target image and
check each one against the booted policy of the source image.
