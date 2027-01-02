---
symptom: "merge queue stops moving and its first entry has no check runs"
area: "build"
---

# The head of the merge queue has no check runs

**Symptom:** the merge queue stops moving and its first entry has no check runs.
The entries behind it pass, and `main` does not move. On 2027-01-02 this held
the queue for about seven hours behind #6752.

**Cause:** `renovate-gated-automerge.yml` armed auto-merge with the Actions
token. GitHub starts no workflow for an event that this token creates, so the
`merge_group` checks for that entry never ran.

**Fix:** the workflow arms with the org's bot token. To free a stuck queue,
remove the first entry (for example, convert it to draft and back) and queue it
again from a person's account.
