---
symptom: "`build-image-inner.sh` stops after a build with `TUNAOS_IMAGE_HOSTNAME_FAIL image=<image> hostname=<name>`, or a booted grouper reports hostname `localhost.localdomain` and the Gate's runtime branding check fails `hostname` (run 44926166422) ([#4865](https://github.com/tuna-os/tunaOS/issues/4865))"
area: "build"
---

# `build-image-inner.sh` stops after a build with …

**Symptom:** `build-image-inner.sh` stops after a build with `TUNAOS_IMAGE_HOSTNAME_FAIL image=<image> hostname=<name>`, or a booted grouper reports hostname `localhost.localdomain` and the Gate's runtime branding check fails `hostname` (run 44926166422) ([#4865](https://github.com/tuna-os/tunaOS/issues/4865))

**Measured cause:** The image ships an `/etc/hostname` with a name in it, so systemd never uses `DEFAULT_HOSTNAME`. `docker.io/library/ubuntu:resolute` ships the file containing `localhost.localdomain`. A RUN step cannot remove it: the builder bind-mounts its own `/etc/hostname` over the image's, and `rm` fails with `Device or resource busy`. `verify-image-hostname.sh` reads the finished image with `podman cp`; an absent or empty file passes.

**Fix:** Build with `--no-hostname` (both builds in `build-image-inner.sh` do), so `90-image-info.sh` sees and removes the base's file. A later layer must not write `/etc/hostname`; the installer writes it for an installed system.
