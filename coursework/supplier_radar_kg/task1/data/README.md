# Task 1 data

Task 1 uses a fixed, reproducible subset of Supplier Radar historical procurement data for 2024-2025.

The course pipeline reads canonical structured records from the existing Supplier Radar data layer.

Raw organizer files and database dumps must not be committed here.

Gate 0 generates `subset_candidates.csv`, `subset_profile.json`, and
`subset_profile.md` only after a successful read of the canonical PostgreSQL
database. No actual historical statistics are available until that run; committed
reports elsewhere in the repository are not a substitute. See the Task 1 README
for execution, exact SQL locations, metric definitions, and focused checks.

The profiler ranks candidates for manual review. It never freezes a category or
writes `config/subset.yaml`. After real-database Gate 0 review, the owner manually
approved `subset.okpd2_prefix: "26.20"`.

Gate 1's `02_export_structured.py` creates `subset/lots.csv`, `items.csv`,
`supplier_history.csv`, `suppliers.csv`, `customers.csv`, `okpd2_categories.csv`,
`manifest.json`, and `README.md` only after a successful read-only canonical
database export and file validation. No synthetic export or placeholder manifest
is committed here when PostgreSQL is unavailable. See the Task 1 README for the
command, exact selection/serialization rules, customer resolution and provenance.

Task 2 website data is intentionally excluded from this directory.
