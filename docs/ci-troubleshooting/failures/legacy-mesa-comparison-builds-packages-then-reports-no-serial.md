---
symptom: "Mesa comparison builds packages, then reports no serial/QMP log or `UNIX socket path ... is too long`"
area: "mesa"
---

# Mesa comparison builds packages, then reports no serial/QMP log or …

**Symptom:** Mesa comparison builds packages, then reports no serial/QMP log or `UNIX socket path ... is too long`

**Measured cause:** Run40979437307 put Corral state below the runner workspace; its QMP paths were 133/137 bytes. Linux allows at most 107 bytes. Neither guest supplied a live observation.

**Fix:** Use the private marked `/tmp/m3969-<run-id>` runtime root and compact Corral homes/names. Admission checks both QMP and TPM paths before package builds. A local QEMU TCG/QMP handshake and real swtpm startup passed at the maximum admitted ID, with 97/105-byte paths and owned cleanup. This does not prove Mesa or desktop repair.
