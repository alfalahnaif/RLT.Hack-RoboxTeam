"""The search uses the same stored legal identity as Supplier 360."""
from unittest.mock import Mock

from app.api.supplier_search import _stored_names, _supplier_name


def test_stored_names_reads_only_requested_inns():
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [("1234567890", "ООО Проверенное")]

    assert _stored_names(conn, ["1234567890", "0987654321"]) == {"1234567890": "ООО Проверенное"}
    query, params = conn.execute.call_args.args
    assert "supplier_enrichment_profile" in query
    assert "legal_name" in query
    assert params == (["1234567890", "0987654321"],)
    assert _stored_names(conn, []) == {}
    assert conn.execute.call_count == 1


def test_stored_legal_name_takes_precedence_over_curated_name():
    assert _supplier_name("ООО Официальное", "ООО Каталог", "ООО Контакты") == "ООО Официальное"
    assert _supplier_name(None, "ООО Каталог", "ООО Контакты") == "ООО Каталог"
    assert _supplier_name(None, None, "ООО Контакты") == "ООО Контакты"
    assert _supplier_name(None, None, None) is None
