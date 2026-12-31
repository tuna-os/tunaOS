---
symptom: "A fork that removed variants from `tunaos.toml` gets `iso_builder: flavor_metadata must cover exact primary flavor IDs`, then `iso_builder: unknown primary base facet`, then `... unknown primary flavor facet`, then `package_catalogs: catalog refers to unknown variant`, with no hint which entry to delete"
area: "fork"
legacy_row: 62
---

# A fork that removed variants from `tunaos.toml` gets …

**Symptom:** A fork that removed variants from `tunaos.toml` gets `iso_builder: flavor_metadata must cover exact primary flavor IDs`, then `iso_builder: unknown primary base facet`, then `... unknown primary flavor facet`, then `package_catalogs: catalog refers to unknown variant`, with no hint which entry to delete

**Root cause:** Each validator raised a fixed sentence with no value: `flavor_metadata`, the ISO Builder `base`/`desktop`/`edition` facet values, and `[package_catalogs.ID]` all list ids that must still exist in `variants`. Measured by deleting every variant but `yellowfin` and `grouper` (run: `tests/test_fork_friction.py::test_pruning_walks_to_a_valid_file_one_named_table_at_a_time`)

**Fix:** The errors now name the missing and extra ids, the facet and values, and the catalog and variant. The removal checklist is in `docs/ROLL_YOUR_OWN.md`, "Prune". `just check` also fails on a `.github/workflows/build-ID.yml` wrapper whose variant is gone
