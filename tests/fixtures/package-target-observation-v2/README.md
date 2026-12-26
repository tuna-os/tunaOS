# Package target observation v2 conformance corpus

Shared fixtures for #3475 for one package target observation,
`schema_version` 2. The observation records the files of a checkout that decide
which package sources a target uses. The catalog pins its bytes. The validator
is `bind_target_configuration(catalog, document, config_directory, flavor)` in
`scripts/lib/package_catalogs.py`.
`tests/test_package_target_observation_conformance.py` gives each case to the
validator.

`base/` is one synthetic checkout. It holds only the files that the function
reads. `base/observation.json` is the observation that agrees with them.

Each other directory is one case:

- `case.json`: a one-line `description` and the `flavor`.
- `catalog.json`: only the catalog fields that the function reads.
- `document.json`: the desktop profiles.
- `expected.json`: the parsed observation, or `{"rejected": "<reason>"}`. The
  reason is the complete `CatalogError` text.
- `tree/` (optional): the files that differ from `base/`. The test copies
  `base/` to a temporary directory and writes `tree/` over it.

All data is synthetic. In each invalid case, the pins, sizes and hashes agree,
except for the fault that the case tests. If you change an observation, update
`target_observation_sha256` too. If you change a file in `base/`, update its
size and hash in every observation, and then each pin.

To add a case, add a directory with these files and write the expected result
from the rule, not from the output of the tool. If the meaning of an existing
case changes, make a new corpus directory.

The corpus checks reviewed pins only. It does not build an image, authenticate
the observation or show what the real checkout installs. Base observations are
in `package-base-observation-v1/`.

Known gaps in the validator, so no case here covers these:

- A missing observation or configuration file raises `FileNotFoundError`, not a
  `CatalogError`.
- A flavor that is not in the catalog `flavors` is accepted, if it has a
  supported apt policy.
- A profile whose `packages` value is not a table raises `AttributeError`.
- A build source with a missing field, such as `keyring_url`, raises
  `KeyError`.
- A duplicate JSON key is rejected, but the reason is
  `invalid observation JSON`, not `duplicate observation JSON key`.
  `duplicate-json-key` expects the present reason.
- A directory in place of an observation or configuration file raises
  `IsADirectoryError`, not a `CatalogError`.
- A `desktops` value or a profile that is not a table, or a repository that is
  not a table, raises `AttributeError`.
- The age of `observed_at` is not checked.

These rejections work, but the corpus has no case for them:

- A symlink in an observation, configuration or copied source path. A case
  needs a symlink in the tree, and the test copies files, not links.
- A `scripts/build-image-inner.sh` that is not UTF-8. The `shfmt` lint gate
  reads every `*.sh` file and cannot parse one.
- An `image-versions.yaml` that is not UTF-8
  (`image version input is not UTF-8`). The `yamllint` gate reads every
  `*.yaml` file and stops on one.
- A FIFO or a device as an input. Git cannot store them.
- An input that is larger than the size limit (1 MiB or 8 MiB). The file is too
  large to keep in the tree.

A pass on these fixtures is not build, boot or install evidence.
