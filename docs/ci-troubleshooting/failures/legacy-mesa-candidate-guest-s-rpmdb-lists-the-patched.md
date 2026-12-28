---
symptom: "Mesa candidate guest's rpmdb lists the patched packages, yet the probe and greeter still crash in `dri2_initialize_device (libEGL_mesa.so.0 + 0x1cfaa)`"
area: "mesa"
---

# Mesa candidate guest's rpmdb lists the patched packages, yet the probe and greeter still …

**Symptom:** Mesa candidate guest's rpmdb lists the patched packages, yet the probe and greeter still crash in `dri2_initialize_device (libEGL_mesa.so.0 + 0x1cfaa)`

**Measured cause:** [Run41051314549](https://github.com/tuna-os/tunaOS/actions/runs/41051314549): both arms install `mesa-libEGL-25.2.7-4.el10.alma.5`; the control, candidate and Alma vault `libEGL_mesa.so.0.0.0` payloads are three different files (`09d52c83…`, `b5fbea34…`, `3c1d37e4…`) under one NEVRA, and the crash frames match the unpatched layout. A header or NEVRA query cannot tell them apart.

**Fix:** The guest hashes the Mesa files each process maps through `/proc/<pid>/map_files` (the probe runs under ptrace so its mappings are read before exit). The comparison checks them against digests read from the transferred RPM payloads and fails `candidate-library-not-loaded`, or `control-maps-candidate-bytes`. `byte_provenance` in `comparison.json` lists the digest at the committed image, Corral's derived image, the ostree deployment, the running root and the mapping, and names the first stage that differs.
