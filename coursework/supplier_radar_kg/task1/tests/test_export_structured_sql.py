"""Optional real PostgreSQL execution with VALUES-only, read-only test fixtures.

GATE1_TEST_DATABASE_URL can point at any PostgreSQL database: no test tables or
organizer data are required and no DDL/DML is executed.
"""
import os

import psycopg
from psycopg.rows import dict_row
import pytest

from test_export_structured import gate1, history, item, lot, source_data, supplier


def literal(value, column):
    if column in {"id", "item_id", "supplier_id", "delivery_id"}: kind = "uuid"
    elif column in {"publish_date", "first_seen_publish_date"}: kind = "date"
    elif column in {"line_no", "okpd2_depth", "source_row_no"}: kind = "integer"
    elif column in {"is_smp", "has_supplier_history", "is_winner", "is_generic_type_name"}: kind = "boolean"
    elif column == "start_price": kind = "numeric"
    elif column == "source_row_nos": kind = "integer[]"
    elif column == "data_quality_flags": kind = "text[]"
    else: kind = "text"
    if value is None: return "NULL::" + kind
    if isinstance(value, list):
        return "ARRAY[" + ",".join("'" + str(v).replace("'", "''") + "'" for v in value) + "]::" + kind
    if isinstance(value, bool): value = "true" if value else "false"
    return "'" + str(value).replace("'", "''") + "'::" + kind


def fixture_sql(query):
    data, deliveries = source_data()
    # A mixed-category lot, near-prefix branch, invalid/missing classifications,
    # out-of-window lots and an unreferenced supplier must not leak into output.
    data["lots.csv"] += [lot("before", "2023-12-31"), lot("after", "2026-01-01"), lot("other", "2024-01-01")]
    data["items.csv"] += [item("before", 1), item("after", 1), item("other", 1, code="26.21.11"),
                          item("first", 3, code="10.51"), item("first", 4, code="26.21"), item("first", 5, code="")]
    flagged = item("first", 6)
    flagged["data_quality_flags"] = ["INVALID_OKPD2"]
    data["items.csv"].append(flagged)
    data["supplier_history.csv"].append(history("other", "500100732259", True))
    data["suppliers.csv"].append(supplier("500100732259"))
    tables = [("procurement_lot", "fixture_lots", gate1.BASE_FIELDS["lots.csv"], data["lots.csv"]),
              ("procurement_item", "fixture_items", gate1.BASE_FIELDS["items.csv"], data["items.csv"]),
              ("supplier_history", "fixture_history", gate1.BASE_FIELDS["supplier_history.csv"], data["supplier_history.csv"]),
              ("supplier", "fixture_suppliers", gate1.BASE_FIELDS["suppliers.csv"], data["suppliers.csv"]),
              ("ingestion_delivery", "fixture_deliveries", list(deliveries[0]), deliveries)]
    ctes = []
    for table, alias, columns, rows in tables:
        query = query.replace("public." + table, alias)
        values = ["(" + ",".join(literal(row[column], column) for column in columns) + ")" for row in rows]
        ctes.append(alias + "(" + ",".join(columns) + ") AS (VALUES " + ",".join(values) + ")")
    prefix = "WITH " + ",\n".join(ctes)
    return prefix + (",\n" + query[5:] if query.startswith("WITH ") else "\n" + query)


PARAMS = {"prefix": gate1.PREFIX, "start": gate1.START, "end": gate1.END_EXCLUSIVE}


@pytest.fixture
def conn():
    dsn = os.environ.get("GATE1_TEST_DATABASE_URL")
    if not dsn: pytest.skip("Set GATE1_TEST_DATABASE_URL for VALUES-only PostgreSQL execution")
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row,
                        options="-c default_transaction_read_only=on", connect_timeout=10) as connection:
        connection.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        try:
            assert connection.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"] == "on"
            yield connection
        finally:
            connection.execute("ROLLBACK")


def assert_selection(data):
    assert {r["lot_id"] for r in data["lots.csv"]} == {"first", "last", "nohistory"}
    assert len(data["items.csv"]) == 4
    assert all(r["okpd2_group"] == "26.20" for r in data["items.csv"])
    assert {r["supplier_inn"] for r in data["supplier_history.csv"]} == {"7707083893", "invalid"}
    assert len(data["supplier_history.csv"]) == 3
    assert {r["inn"] for r in data["suppliers.csv"]} == {"7707083893", "invalid"}
    assert len(data["suppliers.csv"]) == 2


def test_actual_sql_limits_entities_to_exact_group_and_lot_window(conn):
    data = {name: conn.execute(fixture_sql(gate1.SQL[name]), PARAMS).fetchall() for name in gate1.BASE_FIELDS}
    assert_selection(data)


def test_sql_output_passes_complete_export_validation(conn, tmp_path):
    data = {name: conn.execute(fixture_sql(gate1.SQL[name]), PARAMS).fetchall() for name in gate1.BASE_FIELDS}
    deliveries = conn.execute(fixture_sql(gate1.SQL["ingestion_deliveries"]), PARAMS).fetchall()
    gate1.write_export(data, deliveries, tmp_path / "subset", "f" * 64)
    assert gate1.validate_export(tmp_path / "subset")["validation"]["passed"] is True
