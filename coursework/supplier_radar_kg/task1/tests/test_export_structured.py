"""Gate 1 logic and complete export verification over synthetic canonical records."""
from datetime import date
from decimal import Decimal
import hashlib
import importlib.util
import json
from pathlib import Path
import re
from uuid import UUID

import psycopg
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "build" / "02_export_structured.py"
spec = importlib.util.spec_from_file_location("gate1", SCRIPT)
gate1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate1)
from app.shared.ids import delivery_uuid, history_uuid, item_uuid, lot_uuid, supplier_uuid
from app.shared.normalize import normalize_okpd2

NOTICES, ITEMS, HISTORY = "a" * 64, "b" * 64, "c" * 64


def lot(key, day, customer="0770708389", kpp="001001001"):
    return dict(lot_id=key, id=lot_uuid(key), procedure_id="procedure-" + key, publish_date=date.fromisoformat(day),
        platform="EM", subject='Компьютеры, "серия"\nC:\\warehouse', procedure_name_variant=None,
        start_price=Decimal("123456789012345.6700"), reqnum=None, is_smp=False, customer_inn=customer,
        customer_kpp=kpp, has_supplier_history=key != "nohistory",
        data_quality_flags=["MISSING_INN"] if customer is None else ["INVALID_INN_CHECKSUM"],
        source_sha256=NOTICES, source_row_no={"first": 1, "last": 2, "nohistory": 3}.get(key, 9))


def item(key, line, code="26.20.11.110", name="Компьютер"):
    norm = normalize_okpd2(code)
    return dict(item_id=item_uuid(key, line), lot_id=key, line_no=line, content_hash="d" * 64,
        product_name_raw=name, product_name_normalized=name or None, is_generic_type_name=False,
        **norm._asdict(), publish_date=date(2024, 1, 1),
        data_quality_flags=list(norm.flags) + (["MISSING_PRODUCT_NAME"] if not name else []), source_sha256=ITEMS, source_row_no=line)


def history(key, inn, winner):
    return dict(id=history_uuid(key, inn), lot_id=key, supplier_id=supplier_uuid(inn), supplier_inn=inn,
        supplier_kpp=None, is_winner=winner, platform="EM", publish_date=date(2024, 1, 1),
        coverage_semantics="MIXED_WINNER_NONWINNER_ROWS_OBSERVED",
        data_quality_flags=["INVALID_INN_FORMAT"] if inn == "invalid" else ["DUPLICATE_SUPPLIER_RELATION"],
        source_sha256=HISTORY, source_row_nos=[2, 7] if inn != "invalid" else [8])


def supplier(inn):
    return dict(supplier_id=supplier_uuid(inn), inn=inn, entity_type="unknown" if inn == "invalid" else "legal_entity",
        inn_region_code=None if inn == "invalid" else inn[:2], origin="ORGANIZER_DATA",
        first_seen_publish_date=date(2023, 12, 1), data_quality_flags=["INVALID_INN_FORMAT"] if inn == "invalid" else [])


def source_data():
    data = {
        "lots.csv": [lot("last", "2025-12-31", None, None), lot("first", "2024-01-01"),
                     lot("nohistory", "2024-06-01", kpp="002002002")],
        "items.csv": [item("first", 1, name="\\N"), item("first", 2, name="\\N"),
                      item("last", 1, name=""), item("nohistory", 1)],
        "supplier_history.csv": [history("first", "7707083893", True), history("last", "7707083893", False),
                                 history("first", "invalid", False)],
        "suppliers.csv": [supplier("invalid"), supplier("7707083893")],
    }
    # _asdict contains the normalizer's flags; it is not a database column.
    for row in data["items.csv"]:
        row.pop("flags")
    deliveries = [dict(delivery_id=delivery_uuid(NOTICES, HISTORY, ITEMS, gate1.NORMALIZATION_VERSION),
        notices_sha256=NOTICES, suppliers_sha256=HISTORY, items_sha256=ITEMS,
        normalization_version=gate1.NORMALIZATION_VERSION, status="complete")]
    return data, deliveries


@pytest.fixture
def exported(tmp_path):
    data, deliveries = source_data()
    output = tmp_path / "subset"
    manifest = gate1.write_export(data, deliveries, output, "f" * 64)
    return output, manifest


def test_config_is_frozen_and_dates_fixed(tmp_path):
    config = gate1.TASK / "config" / "subset.yaml"
    assert gate1.load_config(config) == hashlib.sha256(config.read_bytes()).hexdigest()
    bad = tmp_path / "config.yaml"
    for text in [config.read_text().replace('"26.20"', "null"),
                 config.read_text().replace('"26.20"', "26.20"),
                 config.read_text().replace("2024-01-01", "2023-01-01"), "subset: []", "subset: ["]:
        bad.write_text(text)
        with pytest.raises(gate1.ExportError):
            gate1.load_config(bad)


def test_complete_export_preserves_contract_fields_and_resolves_references(exported):
    output, manifest = exported
    assert {p.name for p in output.iterdir()} == gate1.ALL_FILES
    assert {name: manifest["files"][name]["row_count"] for name in gate1.FIELDS} == {
        "lots.csv": 3, "items.csv": 4, "supplier_history.csv": 3, "suppliers.csv": 2,
        "customers.csv": 1, "okpd2_categories.csv": 2}
    data = {name: gate1.read_csv(output / name) for name in gate1.FIELDS}
    assert gate1.validate_export(output) == manifest
    assert manifest["selected_prefix"] == "26.20"
    assert manifest["sql"] == gate1.SQL
    assert manifest["ingestion_deliveries"][0]["items_sha256"] == ITEMS
    assert data["customers.csv"][0]["customer_inn"] == "0770708389"  # leading zero retained
    assert data["customers.csv"][0]["customer_kpps"] == ["001001001", "002002002"]
    assert len(data["customers.csv"][0]["source_refs"]) == 2
    last = next(r for r in data["lots.csv"] if r["lot_id"] == "last")
    assert last["customer_id"] is None and last["customer_resolution"] == "UNRESOLVED_MISSING_INN"
    assert last["start_price"] == "123456789012345.6700"
    assert '"серия"\nC:\\warehouse' in last["subject"]
    assert all(r["source_ref"]["dataset"] == "items_24_25" for r in data["items.csv"])
    assert {r["product_name_raw"] for r in data["items.csv"]} == {"\\N", "", "Компьютер"}
    relation = next(r for r in data["supplier_history.csv"] if r["supplier_inn"] == "invalid")
    assert relation["data_quality_flags"] == ["INVALID_INN_FORMAT"]  # no silent valid-INN filtering
    assert {r["is_winner"] for r in data["supplier_history.csv"]} == {"true", "false"}
    duplicate = next(r for r in data["supplier_history.csv"] if len(r["source_row_nos"]) == 2)
    assert duplicate["source_refs"] == [{"dataset": "suppliers_24_25", "row_number": 2},
                                         {"dataset": "suppliers_24_25", "row_number": 7}]
    assert not any("name" in key for key in gate1.FIELDS["customers.csv"])
    assert manifest["validation"]["data_quality"]["history_date_mismatch_rows"] == 1


def test_customer_ids_are_stable_and_missing_is_not_fabricated():
    assert gate1.customer_id(None) is None and gate1.customer_id("") is None
    assert gate1.customer_id("0770708389") == gate1.customer_id("0770708389")
    assert gate1.customer_id("0770708389") != gate1.customer_id("7707083893")
    assert str(UUID(gate1.customer_id("invalid"))) == gate1.customer_id("invalid")


@pytest.mark.parametrize("value", [None, "", "\\N", "\\\\N", 'quoted, "value"\nline', "C:\\new\\tab"])
def test_cell_encoding_keeps_null_empty_and_backslashes_distinct(value):
    assert gate1.decode_cell(gate1.encode_cell(value)) == value


def test_reordered_inputs_and_reruns_are_byte_identical(exported):
    output, _ = exported
    original = {p.name: p.read_bytes() for p in output.iterdir()}
    data, deliveries = source_data()
    data = {name: list(reversed(rows)) for name, rows in data.items()}
    gate1.write_export(data, list(reversed(deliveries)), output, "f" * 64)
    assert {p.name: p.read_bytes() for p in output.iterdir()} == original


@pytest.mark.parametrize("mutation", ["item_lot", "history_lot", "history_supplier", "customer", "duplicate",
    "group", "invalid_code", "no_matching_item", "outside_window", "extra_supplier", "identity_mismatch"])
def test_reference_scope_and_identity_failures_are_detected(exported, mutation):
    output, _ = exported
    records = {name: gate1.read_csv(output / name) for name in gate1.FIELDS}
    if mutation == "item_lot": records["items.csv"][0]["lot_id"] = "missing"
    elif mutation == "history_lot": records["supplier_history.csv"][0]["lot_id"] = "missing"
    elif mutation == "history_supplier": records["supplier_history.csv"][0]["supplier_id"] = "missing"
    elif mutation == "customer": records["customers.csv"] = []
    elif mutation == "duplicate": records["items.csv"].append(dict(records["items.csv"][0]))
    elif mutation == "group": records["items.csv"][0]["okpd2_group"] = "26.21"
    elif mutation == "invalid_code": records["items.csv"][0]["okpd2_code"] = "26.20.bad"
    elif mutation == "no_matching_item": records["items.csv"] = [r for r in records["items.csv"] if r["lot_id"] != "nohistory"]
    elif mutation == "outside_window": records["lots.csv"][0]["publish_date"] = "2026-01-01"
    elif mutation == "extra_supplier": records["supplier_history.csv"] = []
    elif mutation == "identity_mismatch": records["supplier_history.csv"][0]["supplier_inn"] = "mismatch"
    with pytest.raises(gate1.ExportError):
        gate1.validate_records(records)


@pytest.mark.parametrize("mode", ["count", "hash", "file"])
def test_manifest_matches_actual_serialized_files(exported, mode):
    output, manifest = exported
    if mode == "file":
        with (output / "items.csv").open("a") as handle: handle.write("tampered\n")
    else:
        manifest["files"]["items.csv"]["row_count" if mode == "count" else "sha256"] = 999
        (output / "manifest.json").write_text(json.dumps(manifest, default=str))
    with pytest.raises((gate1.ExportError, json.JSONDecodeError)):
        gate1.validate_export(output)


def test_failed_validation_does_not_replace_successful_output(exported):
    output, _ = exported
    before = {p.name: p.read_bytes() for p in output.iterdir()}
    data, deliveries = source_data()
    data["items.csv"][0]["lot_id"] = "missing"
    with pytest.raises(gate1.ExportError):
        gate1.write_export(data, deliveries, output, "f" * 64)
    assert before == {p.name: p.read_bytes() for p in output.iterdir()}
    assert not list(output.parent.glob(".gate1-*"))


def test_replacement_failure_restores_previous_output(exported, monkeypatch):
    output, _ = exported
    before = {p.name: p.read_bytes() for p in output.iterdir()}
    rename = Path.rename

    def fail_once(path, target):
        if path.name == "payload": raise OSError("synthetic publish failure")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", fail_once)
    with pytest.raises(OSError): gate1.write_export(*source_data(), output, "f" * 64)
    assert before == {p.name: p.read_bytes() for p in output.iterdir()}


@pytest.mark.parametrize("mode", ["empty", "missing_delivery", "wrong_version", "wrong_dataset", "unrelated_output"])
def test_source_and_output_guards(tmp_path, mode):
    data, deliveries = source_data()
    output = tmp_path / "subset"
    if mode == "empty": data = {name: [] for name in data}
    elif mode == "missing_delivery": deliveries = []
    elif mode == "wrong_version": deliveries[0]["normalization_version"] = "different"
    elif mode == "wrong_dataset": data["items.csv"][0]["source_sha256"] = NOTICES
    elif mode == "unrelated_output":
        output.mkdir()
        (output / "user-file.txt").write_text("keep")
    with pytest.raises(gate1.ExportError): gate1.write_export(data, deliveries, output, "f" * 64)
    if mode == "unrelated_output": assert (output / "user-file.txt").read_text() == "keep"
    else: assert not output.exists()


class Rows:
    def __init__(self, value): self.value = value
    def fetchone(self): return self.value
    def fetchall(self): return self.value


class Connection:
    def __init__(self, read_only="on", isolation="repeatable read", fail=False):
        self.read_only, self.isolation, self.fail = read_only, isolation, fail
        self.calls = []
        self.data, self.deliveries = source_data()
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def execute(self, query, params=None):
        self.calls.append((query, params))
        if query == "SHOW transaction_read_only": return Rows({"transaction_read_only": self.read_only})
        if query == "SHOW transaction_isolation": return Rows({"transaction_isolation": self.isolation})
        for name, sql in gate1.SQL.items():
            if query == sql:
                if self.fail: raise psycopg.OperationalError("do-not-print-credentials")
                if name == "ingestion_deliveries": return Rows(self.deliveries)
                assert params == {"prefix": "26.20", "start": "2024-01-01", "end": "2026-01-01"}
                return Rows(self.data[name])


def test_read_only_snapshot_checked_before_data_queries_and_rolled_back():
    conn = Connection()
    assert gate1.collect(conn) == (conn.data, conn.deliveries)
    assert [q for q, _ in conn.calls[:3]] == ["BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY",
        "SHOW transaction_read_only", "SHOW transaction_isolation"]
    assert conn.calls[-1][0] == "ROLLBACK"


@pytest.mark.parametrize("kwargs", [{"read_only": "off"}, {"isolation": "read committed"}, {"fail": True}])
def test_failed_or_unprotected_queries_rollback(kwargs):
    conn = Connection(**kwargs)
    with pytest.raises((gate1.ExportError, psycopg.OperationalError)): gate1.collect(conn)
    assert conn.calls[-1][0] == "ROLLBACK"
    if not kwargs.get("fail"):
        assert not any(query in gate1.SQL.values() for query, _ in conn.calls)


def test_only_expected_tables_are_read_without_mutations():
    text = "\n".join(gate1.SQL.values())
    assert set(re.findall(r"public\.([a-z_]+)", text)) == {
        "procurement_lot", "procurement_item", "supplier_history", "supplier", "ingestion_delivery"}
    assert not re.search(r"\b(INSERT|UPDATE|DELETE|CREATE|ALTER|DROP|TRUNCATE|COPY|CALL)\b", text)
    assert "LIKE" not in text
    assert "is_winner =" not in text


def test_cli_missing_database_writes_nothing_and_preserves_existing(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    output = tmp_path / "subset"
    assert gate1.main(["--output-dir", str(output)]) == 2
    assert "DATABASE_URL is not set" in capsys.readouterr().err
    assert not output.exists()
    output.mkdir()
    (output / "manifest.json").write_text("old export")
    assert gate1.main(["--output-dir", str(output)]) == 2
    assert (output / "manifest.json").read_text() == "old export"


def test_cli_unavailable_database_redacts_credentials(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:do-not-print-credentials@missing/db")
    def fail(*args, **kwargs):
        assert kwargs["autocommit"] is True
        assert "default_transaction_read_only=on" in kwargs["options"]
        raise psycopg.OperationalError("do-not-print-credentials")
    monkeypatch.setattr(psycopg, "connect", fail)
    assert gate1.main(["--output-dir", str(tmp_path / "subset")]) == 2
    text = capsys.readouterr().err
    assert "OperationalError" in text and "do-not-print-credentials" not in text
    assert list(tmp_path.iterdir()) == []


def test_cli_success_emits_manifest_hash_and_exact_output_set(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://test")
    monkeypatch.setattr(psycopg, "connect", lambda *a, **k: Connection())
    assert gate1.main(["--output-dir", str(tmp_path / "subset")]) == 0
    digest = hashlib.sha256((tmp_path / "subset" / "manifest.json").read_bytes()).hexdigest()
    assert digest in capsys.readouterr().out
    assert {p.name for p in (tmp_path / "subset").iterdir()} == gate1.ALL_FILES
