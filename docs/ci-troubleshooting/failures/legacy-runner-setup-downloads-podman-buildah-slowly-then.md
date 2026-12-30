---
symptom: "Runner setup downloads podman/buildah slowly, then reports `Remote end closed connection`, `Connection failed` or apt exit 100 ([#3812](https://github.com/tuna-os/tunaOS/issues/3812))"
area: "workflow"
---

# Runner setup downloads podman/buildah slowly, then reports …

**Symptom:** Runner setup downloads podman/buildah slowly, then reports `Remote end closed connection`, `Connection failed` or apt exit 100 ([#3812](https://github.com/tuna-os/tunaOS/issues/3812))

**Measured cause:** #3983 jobs 121768105381 and 121768378530 transferred resolute packages at about 15 kB/s through the pinned setup-runner action’s AMD64 Azure HTTP endpoint. Mesa [run41251482381](https://github.com/tuna-os/tunaOS/actions/runs/41251482381), head `096747ca`, built and signed the changed candidate, then failed before KVM or any guest: `azure.archive.ubuntu.com:80` (`52.252.163.49`) timed out while acquiring resolute dpkg, podman and dependencies. No four-case probe or Mesa verdict ran.

**Fix:** Build-image and both Mesa jobs disable the action's Podman upgrade and call the existing `setup-runner-podman.py`. It retains the four resolute selectors and trust keys, uses official Ubuntu HTTPS archive/ports endpoints, bounds acquisition to 600 seconds and three download attempts, verifies cached SHA256 hashes, then installs with downloads disabled. Storage stays in the pinned action; KVM, boot, native-overlay and evidence guards stay unchanged. The script and its bounds are not altered for the Mesa caller. Old sealed inputs cannot be rebound to another source head or run: live producer identity remains exact, so a reviewed changed run must build its own pair. Keep the successful `096747ca` build as package evidence, not runtime repair or guest qualification.
