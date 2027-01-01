---
symptom: "failed after 97 s (run 53151963112)"
area: "signing"
---

# Signature policy VM test fails with only `Process completed with exit code 1`

**Symptom.** `Signature policy VM test`, step `Upgrade and switch in the VM`,
failed after 97 s (run 53151963112). The only annotation was the exit code.

**Cause.** `slot_digest` in `scripts/installed-lifecycle-pilot.py` returns bare
hex. `scripts/sigpolicy-vm-test.py` compared it with `sha256:<hex>` registry
digests, so an accepted image never matched. Running `run_cases` against a fake
VM on the old code gives `signed image sha256:111… not staged (staged 111…)`.
The job log was not read, so this does not rule out a second fault in that run.

**Fix.** The harness adds the `sha256:` prefix before it compares. A failure now
writes `failure.txt` and `results.json` to the `sigpolicy-vm` artifact and puts
the case and reason in the check's annotation.
`tests/test_sigpolicy_vm_test.py` runs all six cases against a fake VM.
