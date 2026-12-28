---
symptom: "A **gurnard** build succeeds after logging `WARNING: /etc/ssh carries host keys and no sshd-keygen.service regenerates them; leaving them`; every installation then inherits the private host keys created by `openssh-server` during the image build"
area: "build"
legacy_row: 71
---

# A gurnard build succeeds after logging …

**Symptom:** A **gurnard** build succeeds after logging `WARNING: /etc/ssh carries host keys and no sshd-keygen.service regenerates them; leaving them`; every installation then inherits the private host keys created by `openssh-server` during the image build

**Root cause:** Ubuntu noble's [openssh-server file list](https://packages.ubuntu.com/noble/amd64/openssh-server/filelist) contains `ssh.service`, `ssh.socket` and `rescue-ssh.target`, but no `sshd-keygen.service`. `99-cleanup.sh` removed baked keys only when that distro unit existed, and its fallback deliberately retained them

**Fix:** For bases with `ssh.service` but no distro generator, `99-cleanup.sh` now installs a conditional `tunaos-ssh-host-keygen.service`, makes `ssh.service` require it, and removes the baked keys. Any image with keys and neither verified generator now fails its build. `tests/regressions/test_issue_3298_gurnard_ssh_host_keys.py` runs the noble-shaped cleanup path, key generation and fatal fallback
