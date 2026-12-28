---
symptom: "Failures that the native installer runs found (2026-11-28 and 2026-11-29)"
area: "installer"
---

# 11. Failures that the native installer runs found (2026-11-28 and 2026-11-29)
The row numbers continue from the table of section 4. Each row names the
run that showed the failure. [WHAT-WE-CAN-PROVE.md](../../WHAT-WE-CAN-PROVE.md)
says which cells pass today.

Each row of this table is its own file in this directory: `row-NNN-*.md`. `scripts/failure-catalog.py row N` prints the file of row N.

Bonito NVIDIA, packages the Fedora path takes from negativo17 `fedora-nvidia` (Fedora 44, 2026-12-26):

| Package | Another signed source (x86_64 and aarch64) |
|---|---|
| `nvidia-driver-selinux` | **No.** Only `fedora-nvidia`; recommended by `nvidia-driver`, so a build without it ships no policy |
| driver userspace, `nvidia-kmod-common`, `kmod-nvidia` | Yes: the akmods bundle |
| `egl-gbm`, `egl-wayland2`, `egl-x11`, `libglvnd-egl` | Yes: Fedora 44 and updates |

```bash
# Bundle listing: manifest of ghcr.io/ublue-os/akmods-nvidia-open:coreos-stable-44-<arch>, then its layer tars
# Resolution without negativo17 (RPMs from the bundle in rpms-<arch>/, kernel-core and kernel-modules-core included):
B=https://dl.fedoraproject.org/pub/fedora/linux
dnf5 -y --assumeno --installroot=$(mktemp -d) --releasever=44 --forcearch=<arch> --setopt=reposdir=/nonexistent \
  --repofrompath=f,$B/releases/44/Everything/<arch>/os --repofrompath=u,$B/updates/44/Everything/<arch> \
  --repofrompath=rf,https://download1.rpmfusion.org/free/fedora/releases/44/Everything/<arch>/os \
  --repofrompath=rn,https://download1.rpmfusion.org/nonfree/fedora/releases/44/Everything/<arch>/os \
  --setopt={f,u,rf,rn}.gpgcheck=0 install rpms-<arch>/*.rpm
# Who has the policy: repeat with each repo alone
dnf5 -q --setopt=reposdir=/nonexistent --releasever=44 --forcearch=<arch> \
  --repofrompath=n,https://negativo17.org/repos/nvidia/fedora-44/<arch>/ repoquery --available nvidia-driver-selinux
```
