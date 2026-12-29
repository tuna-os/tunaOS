---
symptom: "image-installer.yml workflow_dispatch finished cancelled with no job started"
area: "workflow"
---

# #6401: an `image-installer.yml` dispatch is cancelled before any job starts

**Symptom:** `image-installer.yml workflow_dispatch finished cancelled with no job started`. 
A manual dispatch on `main` finished with zero jobs (run 52039734684, for #5127). No cell ran,
so no `6-screen-reader` result or picture exists for `tromso:kde` or
`brussels:xfce`.

**Measured cause:** the workflow group was `image-installer-${{ github.ref }}`
for `schedule` and for every `workflow_dispatch` on `main`, so they all shared
`image-installer-refs/heads/main`. GitHub keeps one running and one pending run
per group. A run that waits behind another is replaced when a newer run joins
the group, and the replaced run ends `cancelled` with no job. The only
exceptions were `push` (`-push`), a labelled pull request for another label
(`-other-label-<run_id>`) and arm64 dispatches (`-arm64-<run_id>`, #6221).

**Fix:** a `workflow_dispatch` with `publish: false`, or with `arm64: true`,
gets its own group `image-installer-<ref>-dispatch-<run_id>` and is never
replaced while queued. A dispatch with `publish: true` and no `arm64` stays in
`image-installer-<ref>` with `schedule`, so tag pushes and retention pruning do
not overlap. `cancel-in-progress` is unchanged: only `pull_request` cancels.

Test: `tests/test_installer_e2e_pr_smoke.py`
(`test_push_has_its_own_concurrency_group`,
`test_publishing_dispatch_shares_concurrency_group_with_schedule`) resolves the
group expression per event. Both failed on the previous workflow (`assert
'image-installer-refs/heads/main' != 'image-installer-refs/heads/main'`) and
pass now.

To check a similar cancelled run, list its jobs and its group:

```bash
gh run view <run-id> --json conclusion,jobs --jq '{conclusion, jobs: (.jobs | length)}'
```

`conclusion` is `cancelled` and `jobs` is `0` for this failure. A cancelled run
that has jobs was cancelled while running, which is a different cause.
