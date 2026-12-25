# Draft for Aurora Silicon: update-aura on ostree and bootc systems

Not sent. The owner sends it or not. Target: the repository that holds the
shared `bootchain.py` (the Debian package calls it "fedora-aurora's shared
updater").

---

**Title:** update-aura refuses every run on an ostree (bootc) system

On a system that ostree deploys, `update-aura` cannot compose a new Stage 2.
Measured with `update-aura` 20261124-37.fc45 and Ubuntu 20261023-22, by running
`bootchain.py` on a scratch root that has ostree's boot entries:

```
update-aura: kernel 1 has no DTB directory; preserve the Stage 2 files and trial evidence
```

Causes:

1. `kernel_images()` takes the `version` field of each BLS entry as a kernel
   release. ostree writes the deployment's number there (`version 1`,
   `version 2`). The kernel is in the `linux` path, and the deployment in the
   `ostree=` argument of `options`.
2. The kernels and device trees of the other deployments are under
   `/sysroot/ostree/deploy/*/deploy/*/usr/lib/modules`, not `/usr/lib/modules`.
3. `apply()` writes `/boot/dtb-<release>` and `/boot/dtb`. `/boot` is read-only
   on these systems. One kernel release can also carry other trees in a later
   image, which the kept directory then refuses.
4. From reading the code, not measured: `sanity()` asks `findmnt` for the block
   device of `/`. On a composefs root there is none, so a trial commit would
   fail. `/sysroot` names the device.
5. Also from reading the code: no hook of yours runs after `bootc upgrade` or a
   rollback, and `aurora-kernel-install-repair` would run `kernel-install` for
   kernels that ostree already lists under its own entries.

bootc's composefs backend has the same gap in another form: a deployment's files
are an EROFS image in `/sysroot/composefs`, which must be mounted to be read.

What would help: read bootc deployments (both backends) in `bootchain.py` itself, or offer a
documented extension point for where kernels and device trees come from. We
subclass `Update` today, and that depends on your method names.

Our subclass and its tests are in tunaOS:
`build_scripts/asahi/aurora-bootbin/aurora_bootbin.py` and
`tests/aurora_updater/bootbin.py`. We can turn them into a pull request if you want
that. None of this has run on a Mac yet.
