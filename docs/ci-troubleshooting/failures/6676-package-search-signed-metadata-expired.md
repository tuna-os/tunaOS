---
symptom: "ERROR: signed metadata expired"
area: "build"
---

# Package search: `signed metadata expired` or `base metadata changed`

**Symptom.** `scripts/search-base-packages.py` or `config-packages.py plan`
fails for a whole catalog with `ERROR: signed metadata expired`, or with
`base metadata changed; explicit observation refresh required`.

**Cause, measured 2027-01-01.**

- `ubuntu-resolute`: the Tailscale `noble` InRelease was signed
  `Tue, 22 Dec 2026 23:07:44 UTC`, past the catalog's seven-day bound. The other
  four sources authenticated. The Tailscale `trixie` InRelease had the same date.
- `debian-trixie`: `base metadata changed`. The pinned `trixie` envelope no
  longer matches what `deb.debian.org` serves.

**Fix.** Check the dates first:

```sh
curl -s https://pkgs.tailscale.com/stable/ubuntu/dists/noble/InRelease | grep '^Date'
```

An old Tailscale date clears when Tailscale signs again. The seven-day bound is
a trust policy: do not raise it to make a search pass. A changed base envelope
needs the reviewed refresh in [BASE-PACKAGE-SEARCH.md](../../BASE-PACKAGE-SEARCH.md).
