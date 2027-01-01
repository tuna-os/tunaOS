# Package base observation v1 conformance corpus

Shared fixtures for #3475 for one package base observation, `schema_version` 1.
The observation records what a reviewer read from a pinned base image. The
catalog pins its bytes. The validator is
`bind_observation(catalog, config_directory)` in
`scripts/lib/package_catalogs.py`.
`tests/test_package_base_observation_conformance.py` gives each case to the
validator, with the case directory as the configuration directory.

Each directory is one case:

- `case.json`: a one-line `description`.
- `catalog.json`: the package catalog table. `valid-minimal` has only the
  fields that the function reads. The other cases have a complete version 2
  table.
- `observation.json`: the observation, as the bytes that the validator reads.
- `debian.pgp` and `tailscale.pgp`: the keyring files that the catalog names.
  The function only hashes them, so they are not real keys.
- `expected.json`: the normalized result, which is the parsed `observation` and
  the `keyring_sha256` of the returned keyring bytes for each source id, or
  `{"rejected": "<reason>"}`. The reason is the complete `CatalogError` text.

All data is synthetic. In each invalid case, the digests and pins agree, except
for the fault that the case tests. If you change an observation, update
`source_observation_sha256` too.

To add a case, add a directory with these files and write the expected result
from the rule, not from the output of the tool. If the meaning of an existing
case changes, make a new corpus directory.

The corpus checks reviewed pins only. It does not pull an image, authenticate
the observation or check repository signatures. Target observations
(`bind_target_configuration`) are in `package-target-observation-v2/`.

Known gaps in the validator, so no case here covers these:

- A duplicate JSON key is rejected, but the reason is `invalid observation JSON`.
  The specific text, `duplicate observation JSON key`, never reaches the caller,
  because the JSON reader catches it as a `ValueError`.
- A missing observation or keyring file raises `FileNotFoundError`, not a
  `CatalogError`. A keyring path that names a directory raises
  `IsADirectoryError`.
- A lone surrogate in `source_text` raises `UnicodeEncodeError`.
- A catalog with no source whose id is the catalog's release raises
  `StopIteration`.
- The values of `observed_at` and `upstream_artifact_commit` are not checked.
- A file size can be a float, such as `27.0`.

These rejections work, but the corpus has no case for them:

- A symlink in an observation or keyring path. A case needs a symlink in the
  tree.
- An observation or keyring path that is not a regular file. A case needs a
  FIFO or a device, which git cannot store.
- An input larger than 1 MiB. The file is too large to keep in the tree.
- The Ubuntu rules, such as `sources_list_text`. All cases here are Debian;
  `tests/test_package_catalog_grouper.py` covers Ubuntu.

A pass on these fixtures is not build, boot or install evidence.
