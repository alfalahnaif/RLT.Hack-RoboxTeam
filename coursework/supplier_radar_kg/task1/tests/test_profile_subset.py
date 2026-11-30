"""Focused Gate 0 tests; no production database or external services required."""
import csv
from datetime import date
import importlib.util
import json
from pathlib import Path

import psycopg
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "build" / "01_profile_subset.py"
spec = importlib.util.spec_from_file_location("gate0", SCRIPT)
gate0 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate0)


def candidate(prefix="26.20", suppliers=12, repeated=10, lots=30, items=40, customers=5):
    return dict(okpd2_prefix=prefix, distinct_valid_supplier_inns=suppliers,
                suppliers_in_at_least_2_lots=repeated, distinct_procurement_lots=lots,
                procurement_item_rows=items, distinct_customers=customers,
                earliest_relevant_publish_date=date(2024, 1, 1),
                latest_relevant_publish_date=date(2025, 12, 31))


@pytest.mark.parametrize("inn,flags,expected", [
    ("7707083893", [], True), ("500100732259", [], True),
    ("7707083894", [], False), ("500100732258", [], False),
    ("500100732249", [], False),  # first 12-digit control digit also matters
    ("770708389", [], False), ("７７０７０８３８９３", [], False),
    (" 7707083893", [], False), ("", [], False),
    ("7707083893", ["INVALID_INN_CHECKSUM"], False),
    ("7707083893", ["INVALID_INN_FORMAT"], False),
    ("0000000000", [], True),  # canonical rule, explicitly documented limitation
])
def test_reuses_canonical_inn_validation(inn, flags, expected):
    assert gate0.valid_supplier(dict(inn=inn, data_quality_flags=flags)) is expected


def test_ranking_support_boundary_and_deterministic_ties():
    rows = [candidate("26.21", 10, 10), candidate("26.20", 10, 10),
            candidate("10.10", 99, 9, 999), candidate("01.11", 11, 11)]
    result = gate0.rank_candidates(rows)
    assert [r["okpd2_prefix"] for r in result] == ["01.11", "26.20", "26.21", "10.10"]
    assert result == gate0.rank_candidates(reversed(rows))
    assert [r["rank"] for r in result] == [1, 2, 3, 4]
    assert [r["meets_support_rule"] for r in result] == [True, True, True, False]
    assert "rank" not in rows[0]  # inputs remain unchanged


@pytest.mark.parametrize("metric", ["distinct_valid_supplier_inns", "distinct_procurement_lots",
                                   "procurement_item_rows", "distinct_customers"])
def test_numeric_tie_breakers(metric):
    a, b = candidate("26.20"), candidate("26.21")
    b[metric] += 1
    assert gate0.rank_candidates([a, b])[0]["okpd2_prefix"] == "26.21"


class Rows:
    def __init__(self, value):
        self.value = value

    def fetchone(self):
        return self.value

    def fetchall(self):
        return self.value


class Connection:
    def __init__(self, read_only="on", isolation="repeatable read", fail=False, candidates=None):
        self.calls = []
        self.read_only, self.isolation, self.fail = read_only, isolation, fail
        self.candidates = candidates if candidates is not None else [candidate()]

    def execute(self, query, params=None):
        self.calls.append((query, dict(params) if params else None))
        if query == "SHOW transaction_read_only":
            return Rows({"transaction_read_only": self.read_only})
        if query == "SHOW transaction_isolation":
            return Rows({"transaction_isolation": self.isolation})
        if query == gate0.SUPPLIERS_SQL:
            if self.fail:
                raise psycopg.OperationalError("secret connection string")
            return Rows([dict(supplier_id="valid-uuid", inn="7707083893", data_quality_flags=[]),
                         dict(supplier_id="invalid-uuid", inn="7707083894", data_quality_flags=[])])
        if query == gate0.CANDIDATES_SQL:
            assert params["valid_ids"] == ["valid-uuid"]
            assert params["start"] == "2024-01-01" and params["end"] == "2026-01-01"
            return Rows(self.candidates)
        if query == gate0.QUALITY_SQL:
            return Rows({"lots_in_window": 30})
        if query == gate0.PROVENANCE_SQL:
            return Rows([])


def test_collect_read_only_snapshot_and_no_freeze():
    conn = Connection()
    report = gate0.collect(conn)
    assert conn.calls[0][0] == "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY"
    assert [c[0] for c in conn.calls[1:3]] == ["SHOW transaction_read_only", "SHOW transaction_isolation"]
    assert conn.calls[-1][0] == "ROLLBACK"
    assert report["selected_okpd2_prefix"] is None
    assert report["recommended_candidates"] == ["26.20"]
    assert report["data_quality"]["rejected_organizer_supplier_identifiers"] == 1
    assert report["result_sha256"] == gate0.collect(Connection())["result_sha256"]


@pytest.mark.parametrize("kwargs", [{"read_only": "off"}, {"isolation": "read committed"}])
def test_refuses_unprotected_reads(kwargs):
    conn = Connection(**kwargs)
    with pytest.raises(RuntimeError):
        gate0.collect(conn)
    assert gate0.SUPPLIERS_SQL not in [q for q, _ in conn.calls]
    assert conn.calls[-1][0] == "ROLLBACK"


def test_rollback_on_query_failure():
    conn = Connection(fail=True)
    with pytest.raises(psycopg.OperationalError):
        gate0.collect(conn)
    assert conn.calls[-1][0] == "ROLLBACK"


def test_no_eligible_candidates_or_empty_database():
    assert gate0.collect(Connection(candidates=[]))["recommended_candidates"] == []
    report = gate0.collect(Connection(candidates=[candidate(repeated=9)]))
    assert len(report["candidates"]) == 1
    assert report["recommended_candidates"] == []


def test_shortlist_contains_at_most_five_supported_branches():
    rows = [candidate(f"26.{i:02d}") for i in range(10, 17)] + [candidate("01.11", repeated=0)]
    report = gate0.collect(Connection(candidates=list(reversed(rows))))
    assert report["recommended_candidates"] == [f"26.{i:02d}" for i in range(10, 15)]
    assert report["selected_okpd2_prefix"] is None


def test_artifacts_are_byte_reproducible_and_contain_definitions(tmp_path):
    config = SCRIPT.parents[1] / "config" / "subset.yaml"
    before = config.read_bytes()
    report = gate0.collect(Connection())
    gate0.write_reports(report, tmp_path)
    original = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    gate0.write_reports(gate0.collect(Connection()), tmp_path)
    assert original == {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    data = json.loads((tmp_path / "subset_profile.json").read_text())
    with (tmp_path / "subset_candidates.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["distinct_procurement_lots"] == str(data["candidates"][0]["distinct_procurement_lots"])
    assert data["sql"] == gate0.SQL
    assert data["selected_okpd2_prefix"] is None
    assert "## Exact tables and SQL" in (tmp_path / "subset_profile.md").read_text()
    assert before == config.read_bytes()


def test_cli_missing_configuration_fails_without_replacing_reports(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    existing = tmp_path / "subset_profile.json"
    existing.write_text("previous successful run")
    assert gate0.main(["--output-dir", str(tmp_path)]) == 2
    assert "DATABASE_URL is not set" in capsys.readouterr().err
    assert existing.read_text() == "previous successful run"
    assert len(list(tmp_path.iterdir())) == 1


def test_cli_connection_failure_is_clear_and_redacts_credentials(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@host/db")

    def fail(*args, **kwargs):
        assert kwargs["autocommit"] is True
        assert "default_transaction_read_only=on" in kwargs["options"]
        assert kwargs["connect_timeout"] == 10
        raise psycopg.OperationalError("postgresql://user:secret@host/db")

    monkeypatch.setattr(psycopg, "connect", fail)
    assert gate0.main(["--output-dir", str(tmp_path)]) == 2
    error = capsys.readouterr().err
    assert "OperationalError" in error and "secret" not in error
    assert list(tmp_path.iterdir()) == []


def test_cli_success_writes_requested_artifacts(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "postgresql://test")

    class Context(Connection):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(psycopg, "connect", lambda *a, **k: Context())
    assert gate0.main(["--output-dir", str(tmp_path)]) == 0
    assert {p.name for p in tmp_path.iterdir()} == {
        "subset_candidates.csv", "subset_profile.json", "subset_profile.md"}


def test_cli_rejects_transaction_guard_failure(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://test")

    class Context(Connection):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(psycopg, "connect", lambda *a, **k: Context(read_only="off"))
    assert gate0.main(["--output-dir", str(tmp_path)]) == 2
    assert "snapshot validation failed" in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def test_data_queries_only_use_authorized_tables():
    import re
    tables = set(re.findall(r"public\.([a-z_]+)", "\n".join(gate0.SQL.values())))
    assert tables == {"procurement_lot", "procurement_item", "supplier_history", "supplier", "ingestion_delivery"}
    assert all(not re.search(r"\b(INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|TRUNCATE|COPY|CALL)\b", q)
               for q in gate0.SQL.values())
