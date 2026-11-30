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
writes `config/subset.yaml`; `subset.okpd2_prefix` remains null.

Task 2 website data is intentionally excluded from this directory.
