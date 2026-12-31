# Package catalog v2 conformance corpus

Shared fixtures for #3475 for one `[package_catalogs.*]` table,
`schema_version` 2. The source is `tunaos.toml`. The validator is
`validate(catalog)` in `scripts/lib/package_catalogs.py`.
`tests/test_package_catalog_conformance.py` gives each case to the validator.
It also checks that each live table passes and has the same keys as
`valid-debian-trixie`. It does not compare the digests or pins, because a
reviewed refresh changes them.

Each directory is one case:

- `case.json`: a one-line `description`.
- `catalog.json`: the catalog table as JSON.
- `expected.json`: the normalized result, which is the catalog that the
  validator returns, or `{"rejected": "<reason>"}`. The reason is the complete
  `CatalogError` text.

To add a case, add a directory with these files and write the expected result
from the rule, not from the output of the tool. If the meaning of an existing
case changes, make a new corpus directory.

The corpus checks only the shape and the reviewed values of the table. These
stay with `tests/test_package_catalogs.py` and `tests/test_signed_apt.py`:
signed metadata, the binding to the observation files, and freshness against
the clock.

Known gaps in the validator, so no case here rejects these:

- A source URI can have an upper-case scheme, an empty query or an empty
  fragment. Tab and newline characters in it are removed before the check.
- A source URI that cannot be parsed, such as `https://[`, raises a plain
  `ValueError` and not a `CatalogError`.
- `variant` can be any well-formed name, not only a configured variant.

A pass on these fixtures is not build, boot or install evidence.
