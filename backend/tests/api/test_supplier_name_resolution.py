"""Name-only registry lookups must never mark a supplier profile as fully enriched."""
from datetime import datetime, timezone
from unittest.mock import Mock

from app.api.supplier_name_resolution import NameResolutionQueue, save_registry_name
from app.enrichment.profile_models import SourceType, Sourced


def test_save_registry_name_keeps_full_enrichment_available():
    conn = Mock()
    name = Sourced("ООО Пример", "https://egrul.nalog.ru/index.html", SourceType.FNS_EGRUL,
                   datetime(2026, 10, 23, tzinfo=timezone.utc))

    save_registry_name(conn, "7817306535", name)

    sql, params = conn.execute.call_args.args
    assert "'NOT_ENRICHED'" in sql
    assert "WHERE supplier_enrichment_profile.legal_name IS NULL" in sql
    assert params[0] == "7817306535"
    assert params[1] == "ООО Пример"


def test_queue_deduplicates_pending_and_cools_down_failed_lookups():
    queue = NameResolutionQueue(start_worker=False)
    assert queue.enqueue(["7817306535", "7817306535"]) is True
    assert queue.pending_count == 1
    queue.mark_finished("7817306535", success=False)
    assert queue.enqueue(["7817306535"]) is False
    assert queue.pending_count == 0


def test_name_only_update_does_not_change_existing_enrichment_state():
    conn = Mock()
    name = Sourced("Example", "https://egrul.nalog.ru/", SourceType.FNS_EGRUL, datetime.now(timezone.utc))
    save_registry_name(conn, "7817306535", name)
    update = conn.execute.call_args.args[0].split("DO UPDATE SET")[1]
    assert "enrichment_status =" not in update
    assert "last_enriched_at =" not in update


def test_names_endpoint_handles_absent_database_and_rejects_non_ascii_inn(monkeypatch):
    from fastapi.testclient import TestClient
    from app.api.main import app

    monkeypatch.setenv("SEMANTIC_WARMUP", "0")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(app) as client:
        response = client.post("/api/v1/supplier-search/names", json={"inns": ["7817306535"]})
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "HISTORICAL_DATA_UNAVAILABLE"
        assert client.post("/api/v1/supplier-search/names", json={"inns": ["１２３４５６７８９０"]}).status_code == 422
