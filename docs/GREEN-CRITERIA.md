# What "green" means

A **cell** is one (variant, flavor) pair — `yellowfin:gnome`, `marlin:kde`.

Until 2026-08-17, green meant *the image built and promoted*. That is the
weakest claim this pipeline can make. An image can build, push, promote and
ship no desktop at all. `marlin:kde` published with no
`/usr/share/wayland-sessions/` at all, because one package from the AUR failed
the entire KDE set in silence (tunaOS#858).

Green now means the image **works**. It boots, the desktop starts, and the ISO
installs. The installed system updates and rolls back, and the package set is
what it claims to be.

The criteria live in [`.github/green-criteria.yml`](../.github/green-criteria.yml).
That file is the source of truth; this document explains why.
`tests/test_green_criteria.py` holds the two in step.

---

## The composite rule

> A cell reaches green only when every criterion that blocks it holds an
> affirmative, current result. Skipped, never-tested and stale all count as **not green**.

This rule matters more than the list. Every criterion below already existed in
some form before we raised the bar, and almost none of them blocked anything.
CI could skip the boot Gate. Every image carried the parity manifest, and
nothing read it. Bootc Lifecycle had never run for a single cell.

New criteria on a system that does not enforce the ones it has add only more
things that fail to run, and fail in silence. On 2026-08-17 somebody moved a
file path, and that broke the boot Gate across the whole matrix. marlin still
looked fine: 21 of its 25 jobs passed, and the 4 that mattered were the 4 that
vanished (#1811).

**"Never tested" must never render as green.** It is the difference between
"we checked and it works" and "nobody has ever looked".

A result must also be about the image the cell publishes. Promote records the
platform digests it published. Every other producer records the digest it
tested. The matrix board compares the two for each cell and axis (#3381):

- **match**: the result counts.
- **digest-mismatch**: the run tested another image. The result never counts.
- **digest-unknown**: the run recorded no digest. The result does not count
  after the date in `digest_binding.unknown_downgrades_from`
  (`.github/green-criteria.yml`).
- **promoted-digest-unavailable**: Promote recorded no digest. The result
  counts, as it did before.

The board lists each withdrawn result with its reason.
`docs/matrix-provenance.json` records it as `downgrade_reason`.

---

## The criteria

| # | Criterion | Enforcement | State on 2026-08-17 |
|---|---|---|---|
| 1 | Image builds and promotes | **blocking** | 84 / 142 cells |
| 2 | Declared desktop is present and startable | advisory | 35 / 52 (5 never tested) |
| 3 | Boots to a graphical session | advisory | skippable; broke matrix-wide |
| 4 | ISO boots and offers an installer | unimplemented | 31/36 ever tested, **0 pass** |
| 5 | Installation completes and boots | advisory | 31 / 52 (5 never tested) |
| 6 | Update, rebase and rollback work | unimplemented | **0 / 52 — never run** |
| 7 | Package parity with upstream | unimplemented | not scheduled |
| 8 | The build tells the truth about what it shipped | unimplemented | written, never read |
| 9 | The image can still be built tomorrow | advisory | 13 / 13 base pins resolve |
| 10 | No cell declares an arch it cannot satisfy | unimplemented | hummingbird arm64 404s |

### Why some of these are separate that look similar

**2 vs 3 — present vs startable.** Desktop Contract Sweep inspects the
published image and never boots it. The Gate boots a disk and waits for a real
session. An image can satisfy one and fail the other, and guppy:gnome does
exactly that now (#1801).

**4 vs 5 — ISO vs install.** LUKS E2E drives the installer backend over SSH and
never looks at the screen. It proves a system installs and boots; it does not
prove a human could have started that install. `yellowfin:cosmic` was green on
LUKS while its installer GUI had never once been observed.

**7 vs 8 — parity vs honesty.** Parity asks whether the package set matches
upstream. Honesty asks whether the build *admitted* what it dropped.
`install_available` and `--skip-unavailable` mean missing packages never fail a
build. That is deliberate, so one partial repo cannot fail everything at once.
The consequence is an image that builds cleanly with a hole in it. Every image
already carries the evidence at `/usr/share/tunaos/missing-on-*.txt`. It needs
a reader.

### Why lifecycle ranks higher than it looks

Criterion 6 has never run for a single cell in 52. For a bootc OS the update
transaction *is* the product. An image that installs perfectly and cannot
`bootc upgrade`, or cannot roll back off a bad deployment, has failed at the
one thing that immutability promises. Every user meets the upgrade path again
and again, and the ISO exactly once.

### What is deliberately excluded

**A signature and an attestation do not block green.** Provenance has its own
axis. Sigstore outages are frequent, and they say nothing about whether an
image works. The coupling cost the matrix a full day on 2026-08-15, when a
Rekor 502 took 136 cells down after the signature had already succeeded
(#1560).

**Anything CI structurally cannot test.** Four of five desktops need a DRM
render node that hosted runners do not have, and NVIDIA needs real hardware.
Folding those into green manufactures permanent red that says nothing about the
product. They are tracked as *not yet covered*, not as failures.

---

## Gates are proven, not declared

A criterion's `asserted_by` is prose for humans. Its `gates` block is the
same claim in a form a test can check: the workflow, the job, the step that
produces the verdict, and the scripts it runs. `scripts/check-ci-contract.py`
(run by `tests/test_ci_contract.py` on every PR that touches a workflow or
this file, and by `just test-contract` locally) walks every gate and fails
when any of the following is true:

- the workflow, job, verdict step, or script does not exist;
- the workflow is not reachable from a `schedule`, `push`, or `pull_request`
  trigger, directly or through a chain of `uses:` calls — a reusable
  workflow nobody calls, or one that only fires by hand, asserts nothing;
- a **blocking** gate's job or verdict step carries `continue-on-error`;
- a **blocking** gate's job is skipped on the flavor without the criterion
  declaring a reviewed `scope` exemption;
- the schedule that produces the evidence fires less often than the
  criterion's `freshness_sla_days`.

The last one is what gives `stale_is_not_green` a number: `builds`,
`desktop`, `parity`, `no_silent_omissions`, `rebuildable` and `arch_honesty`
are refreshed nightly (SLA 2 days); `lifecycle` and `iso` weekly (8);
`install` monthly (35). A verdict older than its SLA is evidence that
something stopped running, not evidence that the cell still works.

This exists because every one of those shapes has already happened here:
`boots` was skippable per cell and broke matrix-wide unnoticed (#1811);
`package-parity.sh` existed for weeks before anything scheduled it; the
omissions manifest was written into every image and read by nothing; the
lifecycle workflow ran once, for nine seconds, while the matrix believed it
was covered. A test existing in the repository is not the same as a test
being run (#2250).

That proves the declaration. `scripts/check-gate-liveness.py` proves the
operation: once a day, a job in `matrix-status.yml` asks GitHub whether every
gate and every scheduled workflow is enabled and has a recent scheduled run.
It opens one `ci-failure` issue for each workflow that does not, and closes it
when the workflow runs again. To excuse a workflow for a time, add it to
`.github/gate-liveness-exceptions.yml` with a reason and an expiry date.

---

## Getting there

The gap is not evenly distributed, and the cheapest wins are not the loudest
ones:

1. **Run Bootc Lifecycle once.** It is written and has never executed. Going
   from "0 tested" to any number at all is the single largest information gain
   available.
2. **Make the boot Gate non-skippable** for any cell claiming green on a
   desktop CI can actually test.
3. **Read the omissions manifest on a schedule.** The data already exists in
   every published image.
4. **Unblock the ISO axis** (#1772, #1556). Zero cells pass today, so
   "working ISOs" is unproven everywhere.
5. **Make an unsatisfiable architecture a config error**, so it stops
   producing nightly failures nobody can fix (#1755 §3).

Raising the bar will drop the reported number sharply — a cell counted for
building is not a cell that works. That drop is the point: the smaller number
is the true one.
