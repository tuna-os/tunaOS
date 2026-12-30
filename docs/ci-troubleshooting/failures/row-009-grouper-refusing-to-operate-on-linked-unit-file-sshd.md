---
symptom: "grouper: `Refusing to operate on linked unit file sshd.service`"
area: "general"
legacy_row: 9
---

# grouper: `Refusing to operate on linked unit file sshd.service`

**Symptom:** grouper: `Refusing to operate on linked unit file sshd.service`

**Root cause:** Debian/Ubuntu's `openssh-server` ships `sshd.service` as a compat **symlink** to the real `ssh.service` unit; `systemctl enable` refuses to target a linked unit directly

**Fix:** Require `sshd.service` to be a real (non-symlink) file before preferring it, else fall through to `ssh.service`
