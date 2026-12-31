---
symptom: "An artifact matches a workflow run but its upload attempt cannot be established"
area: "workflow"
legacy_row: 57
---

# An artifact matches a workflow run but its upload attempt cannot be established

**Symptom:** An artifact matches a workflow run but its upload attempt cannot be established

**Root cause:** GitHub artifact metadata exposes run and head identity, but no upload-attempt field; receipt names and timestamps do not prove that linkage

**Fix:** The RFC014 read-only adapter accepts only a run observed at successful attempt one before and after archive verification. Reject reruns and missing linkage; preserve `authentication: not_authenticated` until a trusted caller and separate proof exist. Tests mutate the attempt before and after collection.
