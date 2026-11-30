"""Execute the actual PostgreSQL SELECTs over VALUES-only fixtures (no DDL/DML).

Optional: set GATE0_TEST_DATABASE_URL to run against any PostgreSQL database.
Fixtures shadow canonical table references only inside each SELECT statement.
No tables are created, populated or modified, including during test setup.
"""
import os

import psycopg
from psycopg.rows import dict_row
import pytest

from test_profile_subset import gate0

UUID_A = "00000000-0000-0000-0000-000000000001"
UUID_B = "00000000-0000-0000-0000-000000000002"

# Mirrors only columns consumed by Gate 0. A source row repeated in a lot is
# intentionally a second item row; a mixed-category lot belongs to both groups.
FIXTURES = """
fixture_lots(lot_id, publish_date, customer_inn, platform, data_quality_flags) AS (
 VALUES ('before', DATE '2023-12-31', 'c0', 'EM', ARRAY[]::text[]),
        ('first', DATE '2024-01-01', 'c1', 'EM', ARRAY[]::text[]),
        ('last', DATE '2025-12-31', 'c2', 'AIS_GZ', ARRAY[]::text[]),
        ('zero', DATE '2024-05-01', NULL, 'EM', ARRAY['MISSING_INN']::text[]),
        ('after', DATE '2026-01-01', 'c0', 'EM', ARRAY[]::text[])
), fixture_items(item_id, lot_id, okpd2_code, okpd2_group, data_quality_flags) AS (
 VALUES (1, 'before', '26.20.11.110', '26.20', ARRAY[]::text[]),
        (2, 'first', '26.20.11.110', '26.20', ARRAY[]::text[]),
        (3, 'first', '26.20.11.110', '26.20', ARRAY[]::text[]),
        (4, 'first', '10.51', '10.51', ARRAY[]::text[]),
        (5, 'last', '26.20', '26.20', ARRAY['MISSING_PRODUCT_NAME']::text[]),
        (6, 'zero', '25.11', '25.11', ARRAY[]::text[]),
        (7, 'after', '26.20', '26.20', ARRAY[]::text[]),
        (8, 'first', NULL, NULL, ARRAY['MISSING_OKPD2']::text[]),
        (9, 'last', NULL, NULL, ARRAY['INVALID_OKPD2']::text[]),
        (10, 'first', '26', NULL, ARRAY[]::text[])
), fixture_suppliers(supplier_id, inn, origin, data_quality_flags) AS (
 VALUES ('00000000-0000-0000-0000-000000000001'::uuid, '7707083893', 'ORGANIZER_DATA', ARRAY[]::text[]),
        ('00000000-0000-0000-0000-000000000002'::uuid, '500100732259', 'ORGANIZER_DATA', ARRAY[]::text[]),
        ('00000000-0000-0000-0000-000000000003'::uuid, '7707083894', 'ORGANIZER_DATA', ARRAY['INVALID_INN_CHECKSUM']::text[]),
        ('00000000-0000-0000-0000-000000000004'::uuid, '7736050003', 'EXTERNAL_ENRICHMENT', ARRAY[]::text[])
), fixture_history(lot_id, supplier_id, supplier_inn, publish_date, platform, data_quality_flags) AS (
 VALUES ('first', '00000000-0000-0000-0000-000000000001'::uuid, '7707083893', DATE '2024-01-01', 'EM', ARRAY['DUPLICATE_SUPPLIER_RELATION']::text[]),
        ('last', '00000000-0000-0000-0000-000000000001'::uuid, '7707083893', DATE '2025-12-31', 'AIS_GZ', ARRAY[]::text[]),
        ('first', '00000000-0000-0000-0000-000000000002'::uuid, '500100732259', DATE '2024-01-01', 'EM', ARRAY[]::text[]),
        ('first', '00000000-0000-0000-0000-000000000003'::uuid, '7707083894', DATE '2024-01-01', 'EM', ARRAY['INVALID_INN_CHECKSUM']::text[]),
        ('first', '00000000-0000-0000-0000-000000000004'::uuid, '7736050003', DATE '2024-01-01', 'EM', ARRAY[]::text[]),
        ('last', '00000000-0000-0000-0000-000000000002'::uuid, 'mismatch', DATE '2024-01-01', 'AIS_GZ', ARRAY[]::text[])
)
"""


def fixture_sql(query):
    for table, alias in (("procurement_lot", "fixture_lots"), ("procurement_item", "fixture_items"),
                         ("supplier_history", "fixture_history"), ("supplier", "fixture_suppliers")):
        query = query.replace("public." + table, alias)
    assert query.startswith("WITH ")
    return "WITH " + FIXTURES + ", " + query[5:]


@pytest.fixture
def conn():
    dsn = os.environ.get("GATE0_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("GATE0_TEST_DATABASE_URL not set; VALUES-only PostgreSQL checks are optional")
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row,
                         options="-c default_transaction_read_only=on", connect_timeout=10) as connection:
        connection.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        try:
            assert connection.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"] == "on"
            yield connection
        finally:
            connection.execute("ROLLBACK")


PARAMS = {"start": gate0.START, "end": gate0.END_EXCLUSIVE, "valid_ids": [UUID_A, UUID_B]}


def assert_candidates(rows):
    by_prefix = {r["okpd2_prefix"]: r for r in rows}
    assert set(by_prefix) == {"10.51", "25.11", "26.20"}
    group = by_prefix["26.20"]
    assert group["distinct_procurement_lots"] == 2  # both inclusive date boundaries
    assert group["procurement_item_rows"] == 3  # repeated items retained, not multiplied by history
    assert group["distinct_valid_supplier_inns"] == 2
    assert group["suppliers_in_at_least_2_lots"] == 1  # two lines in first lot do not suffice
    assert group["distinct_customers"] == 2
    assert str(group["earliest_relevant_publish_date"]) == "2024-01-01"
    assert str(group["latest_relevant_publish_date"]) == "2025-12-31"
    assert by_prefix["10.51"]["suppliers_in_at_least_2_lots"] == 0
    assert by_prefix["25.11"]["distinct_procurement_lots"] == 1
    assert by_prefix["25.11"]["distinct_valid_supplier_inns"] == 0
    assert by_prefix["25.11"]["distinct_customers"] == 0


def assert_quality(row):
    assert row["total_canonical_lots"] == 5
    assert row["excluded_lots_outside_window"] == 2
    assert row["lots_in_window"] == 3
    assert row["lots_without_supplier_history"] == 1
    assert row["items_without_canonical_okpd2"] == 2
    assert row["items_flagged_missing_okpd2"] == 1
    assert row["items_flagged_invalid_okpd2"] == 1
    assert row["items_too_shallow_for_group"] == 1
    assert row["items_missing_product_name"] == 1
    assert row["excluded_supplier_history_rows"] == 3
    assert row["deduplicated_supplier_relation_rows"] == 1
    assert row["supplier_identity_mismatch_rows"] == 1
    assert row["history_date_mismatch_rows"] == 1


def test_postgres_candidate_counts_without_join_inflation(conn):
    assert_candidates(conn.execute(fixture_sql(gate0.CANDIDATES_SQL), PARAMS).fetchall())


def test_postgres_quality_diagnostics(conn):
    assert_quality(conn.execute(fixture_sql(gate0.QUALITY_SQL), PARAMS).fetchone())


def test_postgres_supplier_scope_and_empty_valid_ids(conn):
    suppliers = conn.execute(fixture_sql(gate0.SUPPLIERS_SQL), PARAMS).fetchall()
    assert len(suppliers) == 3  # external-origin supplier is never a validation input
    assert sum(gate0.valid_supplier(s) for s in suppliers) == 2
    rows = conn.execute(fixture_sql(gate0.CANDIDATES_SQL), {**PARAMS, "valid_ids": []}).fetchall()
    assert len(rows) == 3
    assert all(r["distinct_valid_supplier_inns"] == 0 for r in rows)
