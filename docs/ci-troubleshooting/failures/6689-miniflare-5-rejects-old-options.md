---
symptom: "countme tests fail with `Unrecognized keys: \"modules\", \"script\", \"compatibilityDate\", \"d1Databases\", \"bindings\"` after a miniflare 5 bump"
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
reported 3 high findings in `ws`.

## Fix

Wrap the old options in `convertV4MiniflareOptions()`. Key the overrides to
`miniflare`, with no version. `services/countme/test/overrides.test.js` fails
when an installed miniflare does not get them.
