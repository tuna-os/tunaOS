# Package index receipt v1 conformance corpus

Shared fixtures for #3475 for one package index receipt, `schema_version` 1.
The receipt binds native index bytes to their declared source. The validator is
`load_index(path, family, max_age_days=7, now=...)` in
`scripts/lib/package_authoring.py`.
`tests/test_package_index_receipt_conformance.py` gives each case to the
validator.

Each directory is one case:

- `case.json`: a one-line `description`, the target `family` and a fixed `now`.
  Pass `now` to the validator, so no result depends on the clock. The maximum
  age is the default, 7 days.
- `receipt.json`: the receipt, as the bytes that the validator reads.
- `Packages` or `primary.xml`: the native index that the receipt names. A case
  has it only if the validator gets far enough to read it.
- `expected.json`: the normalized result, which is the sorted native `names` and
  the `receipt`, or `{"rejected": "<reason>"}`. The reason is the complete
  `AuthoringError` text. Some texts start with the receipt path. The test
  replaces that path with `<receipt>`.

To add a case, add a directory with these files and write the expected result
from the rule, not from the output of the tool. If the meaning of an existing
case changes, make a new corpus directory.

The corpus checks only the receipt binding. It does not check repository
signatures or an install transaction. The other index formats (`pacman-db` and
`gentoo-tree`) stay with `tests/test_package_authoring.py`.

Known gaps in the validator, so no case here covers these:

- `path` can be absolute or can contain `..`, so it can name a file outside the
  directory of the receipt. The SHA-256 must still match.
- `repository` can be any text without spaces after `https://`, such as
  `https://?`.
- `release` and `repository` are not compared with the index content.
- A receipt that is not valid JSON, a `retrieved_at` that cannot be parsed and
  an index file that does not exist raise `JSONDecodeError`, `ValueError` and
  `FileNotFoundError`, not an `AuthoringError`.

A pass on these fixtures is not build, boot or install evidence.
