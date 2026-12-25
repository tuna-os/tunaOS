# Installed package receipt v1 conformance corpus

Shared fixtures for #3475 for the receipt that an image keeps at
`/usr/share/tunaos/image-packages.tsv`. The producer is
`build_scripts/lib/image-packages.sh`. The validator is
`verify_modified_receipt` in `scripts/qualify-image-packages.py`.
`tests/test_installed_package_receipt_conformance.py` gives each case to the
validator. It also runs the producer for each valid case, with stubbed package
wrappers, and compares the bytes. Nothing is built or installed.

The receipt has no version field. The `v1` in the directory name is the version
of this corpus.

The corpus covers the receipt that the qualifier reads: the header and one
`required` row. It does not cover every receipt that the producer can write.
Receipts with several packages, or with `optional`, `optional-missing`,
`removed` or `repository` rows, are outside it.

Each directory is one case:

- `receipt.tsv`: the exact bytes of the receipt.
- `case.json`: a one-line `description`, and the `variant`, `manager` and
  `package` that the validator expects.
- `expected.json`: the normalized result, `{"receiptSha256": "sha256:…"}` of the
  bytes, or `{"rejected": "<reason>"}`. The reason is the error message without
  its location prefix.

To add a case, add a directory with these files and write the expected result
from the rule, not from the output of the tool. If the meaning of an existing
case changes, make a new corpus directory.

Known gaps in the validator, so no case here rejects these:

- It splits the text into lines before it compares. It accepts CRLF or CR line
  endings, other Unicode line breaks, and a last line with no line ending. The
  producer writes LF only.
- It compares `manager` and `package` as text. The names are checked before this
  step, not by this function.

A pass on these fixtures is not build, boot or install evidence.
