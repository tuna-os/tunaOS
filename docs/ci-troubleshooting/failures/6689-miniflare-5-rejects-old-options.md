---
symptom: "Unrecognized keys:"
area: "ci"
---

# countme tests: miniflare 5 rejects the old constructor options

## Symptom

`npm test --prefix services/countme` or `npm run test:site`:

    "message": "Unrecognized keys: \"modules\", \"script\", \"compatibilityDate\", \"d1Databases\", \"bindings\""

## Cause

miniflare 5 has a new options shape (measured with 5.20261216.0, the Renovate
major update #5753).

A second fault had no error. The `sharp`, `undici` and `ws` overrides in
`services/countme/package.json` were keyed to `miniflare@4.20260730.0`. The
miniflare 5 that wrangler 4.176.0 installs did not get them, and `npm audit`
reported 3 high findings.

## Fix

Pass the miniflare 5 shape (`workers: [{ config: ... }]`) to the constructor. Key
the overrides to `miniflare`, with no version: a versioned key, even the current
one, stops applying at the next update.
`services/countme/test/overrides.test.js` fails when the key has a version or an
installed miniflare does not get the overrides.
