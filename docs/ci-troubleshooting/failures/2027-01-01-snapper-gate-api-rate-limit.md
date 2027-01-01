---
symptom: "HTTP 403: API rate limit exceeded"
area: "snapper"
---

# A Snapper gate fails in "Build the gate image" with HTTP 403

**Symptom.** One or more `gate (<desktop>)` jobs of `build-snapper.yml` stop
within a second of `==> patch the base and gadget with upstream build.sh`:

```
==> colord-snap: downloading desktop-26-latest/colord.snap from canonical/colord-snap
HTTP 403: API rate limit exceeded for 52.40.23.199.
```

Other desktops of the same run can pass (run 53152988471: `tuna` failed first).

**Cause.** `build.sh` of canonical/ubuntu-core-desktop runs its `build-snaps.sh`,
which downloads each snap that is not in `snaps/` yet. Since upstream 464fd7e
that includes `colord`, which `snapper/ci.sh fetch` does not get. The gate job
gave `GH_TOKEN` to the fetch step only, so the download was anonymous and used
the API limit of the runner's shared address. The publish job sets the token
for all its steps.

**Fix.** Both build steps of the gate job have `GH_TOKEN`.
`tests/test_snapper_build_token.py` checks each step that can download.
