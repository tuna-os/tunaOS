---
symptom: "Mesa comparison records `live-observer-gap-after-first-observation` with `ssh: connect to host 127.0.0.1 port 2285: Connection refused` right after the gate's result"
area: "mesa"
---

# Mesa comparison records `live-observer-gap-after-first-observation` with …

**Symptom:** Mesa comparison records `live-observer-gap-after-first-observation` with `ssh: connect to host 127.0.0.1 port 2285: Connection refused` right after the gate's result

**Measured cause:** Run41051314549 candidate: the pinned `corral-boot-gate.sh` EXIT trap ran `corral delete` while the gate process was still alive, so three SSH samples hit a VM that was already deleted. They were counted as gaps although the observer had not failed.

**Fix:** The lab gives the pinned gate a `CORRAL` shim. Only `delete` goes through `mesa_3969_guest.py teardown-barrier`, which publishes the request, then waits up to 70 s for an in-flight observation before deleting. `report.json` `teardown` keeps the ordering events. A gap is now a sample that failed while the VM was still kept alive. `teardown-overlapped-live-observation` means the wait expired.
