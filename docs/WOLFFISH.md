# Wolffish — what it is

Wolffish is the experimental tunaOS variant on
[Wolfi](https://github.com/wolfi-dev), the glibc distribution from Chainguard.
Wolfi ships no bootc, ostree, dracut or kernel. tunaOS builds this boot stack in
[tuna-os/tunaos-packages](https://github.com/tuna-os/tunaos-packages) under
`wolfi/`. The image consumes it as an apk repository pinned by digest. The
variant is amd64-only and dispatch-only. It has no ISO, qcow2 or LUKS cell.

See [tunaOS#5345](https://github.com/tuna-os/tunaOS/issues/5345) for the build plan
and [GREEN-MASTER-PLAN.md](GREEN-MASTER-PLAN.md) for the state of each flavor.

## Kernel module signing

### The trade-off

The kernel recipe `wolfi/recipes/linux.yaml` comes from
[Construct](https://github.com/Construct-Linux/os). It signs each module with a
key that exists only inside the build. It sets `CONFIG_MODULE_SIG_FORCE=y` and
`CONFIG_LOCK_DOWN_KERNEL_FORCE_INTEGRITY=y`. The key never leaves the build, so
the kernel trusts no module that the build itself did not sign.

**Modules built after the kernel cannot load on wolffish.** The NVIDIA driver is
the case that matters. The rule covers every other module too: a module loads
only when the kernel recipe itself built and signed it.

### The decision

**Keep Construct's strict rules. Ship no `-nvidia` flavor. Use nouveau.** This is
option 1 of [tunaOS#5363](https://github.com/tuna-os/tunaOS/issues/5363). The
maintainer decided it on 2026-12-04.

| Option | What it would do | Status |
|---|---|---|
| 1. Strict signatures | Keep the throwaway build key and `MODULE_SIG_FORCE`; no wolffish `-nvidia` flavor; nouveau only | **Chosen** |
| 2. Co-build modules | Build the modules in the kernel recipe, so the same key signs them | Revisit when a request for a wolffish NVIDIA flavor exists |
| 3. Persistent key | Sign with a tunaOS key that lives for a long time, as the akmods flow does on other variants | Not approved. It needs a new secret, so the owner must decide |

Option 2 couples the driver build to each kernel build. Option 3 adds a secret
for a long-lived key. Neither cost buys anything before a request exists for
an NVIDIA flavor of wolffish, so neither is worth the cost now.

### What this means for users

- wolffish has no `*-nvidia` flavor, and `tunaos.toml` declares none. Do not add
  one: the image would boot, but the NVIDIA module would not load.
- A machine with an NVIDIA GPU uses nouveau on wolffish. Nouveau is in-tree, and
  the kernel build signs it.
- Modules that you build later never load. This covers DKMS, akmods, and any
  module that you compile on the machine.
- A new signature does not help. The image has no key that signs modules, and
  no one can get it after the build.

If a request for a wolffish NVIDIA flavor becomes real, reopen
[tunaOS#5363](https://github.com/tuna-os/tunaOS/issues/5363) and take option 2.
Build the modules in the same recipe, so the kernel build signs each module
with that key.
