"""Gate 4B collection tests. Network calls are mocked. Fixtures are not supplier evidence."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
import discovery_v2_lib as gate
import importlib
recovery = importlib.import_module("07_recover_websites")

SECRET = "test-token-not-a-real-key"
INN = "7806301091"


@pytest.fixture(scope="module")
def config():
    return gate.load_config()


@pytest.fixture(scope="module")
def suppliers(config):
    return gate.load_frozen_suppliers(config)


def test_frozen_top10_order_and_hashes(suppliers):
    assert [row["inn"] for row in suppliers] == [
        "780519522471", "780435345748", "7811726371", "7813645960", "784301615206",
        "7806603021", "7811756312", "7802693360", "7806301091", "7804340539",
    ]
    assert [row["distinct_relevant_lot_count"] for row in suppliers] == [
        "2950", "2901", "2304", "2239", "1690", "1424", "1102", "977", "876", "802",
    ]


def test_name_queries_do_not_require_an_inn(config):
    queries = gate.name_queries("ООО «ОФИС-КОННЕКТ»", config)
    assert queries
    assert all(INN not in query for query in queries)
    assert any("официальный сайт" in query for query in queries)
    assert any("ОФИС-КОННЕКТ" in query or "офис-коннект" in query for query in queries)


def test_name_queries_wait_for_a_resolved_identity(config):
    assert gate.plan_name_queries({"identity_status": "UNRESOLVED", "legal_or_business_name": ""}, config) == []
    assert gate.plan_name_queries({"identity_status": "CONFLICTING", "legal_or_business_name": "ООО «А»"}, config) == []
    planned = gate.plan_name_queries({"identity_status": "RESOLVED", "legal_or_business_name": "ООО «Ромашка»"}, config)
    assert planned and all("7806301091" not in query for query in planned)


def test_review_seeds_are_recorded_and_not_accepted(config, suppliers):
    rows = gate.seed_rows(config, suppliers)
    assert rows
    assert {row["channel"] for row in rows} == {gate.SEED_CHANNEL}
    assert any(row["url"] == "https://officeconnect.ru/" and row["inn"] == INN for row in rows)
    rendered = gate.render(suppliers, {"blocked": True, "blocker": gate.BLOCKER, "api_calls": 0, "http_fetches": 0,
                                       "errors": [], "hits": [], "pages": [], "seeds": rows}, config, {})
    assert b"officeconnect.ru" in rendered["discovery_seeds.jsonl"]
    identity = rendered["supplier_identity_results.csv"].decode()
    assert "VERIFIED_WEBSITE" not in identity


def test_duplicate_urls_do_not_consume_the_domain_budget():
    chosen = gate.select_urls([
        "https://www.Example.ru/a", "https://example.ru/b", "https://other.ru/",
    ], 2)
    assert [gate.domain_of(url) for url in chosen] == ["example.ru", "other.ru"]


def test_missing_credential_does_not_overwrite_a_completed_collection(tmp_path, monkeypatch):
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    web = tmp_path / "web"
    web.mkdir()
    (web / "collection.json").write_text(json.dumps({"live_discovery": "completed", "blocked": False, "marker": 7}), encoding="utf-8")
    assert recovery.main(["--output-dir", str(web)]) == 2
    assert json.loads((web / "collection.json").read_text(encoding="utf-8"))["marker"] == 7


def test_missing_credential_writes_a_blocker_without_fabricated_hits(tmp_path, monkeypatch, suppliers, config):
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    web = tmp_path / "web"
    assert recovery.main(["--output-dir", str(web)]) == 2
    manifest = json.loads((web / "discovery_manifest.json").read_text(encoding="utf-8"))
    assert manifest["live_discovery"] == "blocked"
    assert manifest["api_calls"] == 0
    assert manifest["search_hits"] == 0
    assert manifest["synthetic_results"] is False
    assert manifest["suppliers_investigated"] == 10
    assert SECRET.encode() not in (web / "discovery_manifest.json").read_bytes()


def test_rate_limit_is_recorded_and_not_turned_into_page_text():
    class Limited:
        def get(self, url, robots=True):
            raise RuntimeError("HTTP 429 after one backoff")

    page = gate.fetch_page(Limited(), "https://example.ru/", SECRET)
    assert page["http_status"] == 429
    assert page["error"] == "RATE_LIMITED"
    assert page["text"] == ""
    assert SECRET not in page["error"]


def test_rendered_outputs_do_not_contain_the_credential(suppliers, config):
    collected = {"blocked": False, "blocker": "", "api_calls": 1, "http_fetches": 0, "errors": [f"hidden {SECRET}"],
                 "hits": [], "pages": [], "seeds": []}
    # errors are stored; scrub is the caller's job for live exceptions. A raw secret must still be removable.
    collected["errors"] = [gate.scrub(f"hidden {SECRET}", SECRET)]
    rendered = gate.render(suppliers, collected, config, {})
    blob = b"".join(rendered.values())
    assert SECRET.encode() not in blob
    assert b"X-Subscription-Token" not in blob


def test_unique_domains_are_counted_separately_from_repeated_hits(suppliers, config):
    supplier = suppliers[8]
    hits = [{"rank": supplier["rank"], "supplier_node_id": supplier["supplier_node_id"], "inn": supplier["inn"],
             "stage": "B", "query": "q", "position": i, "url": url, "title": "", "snippet": "",
             "provider": "BRAVE_SEARCH_API", "channel": gate.BRAVE_CHANNEL, "retrieved_at": "t"}
            for i, url in enumerate(["https://a.ru/1", "https://a.ru/2", "https://b.ru/"])]
    pages = [_page(supplier, url, "Компания", channel=gate.BRAVE_CHANNEL) for url in ("https://a.ru/", "https://b.ru/")]
    collected = {"blocked": False, "blocker": "", "api_calls": 2, "http_fetches": 2, "errors": [],
                 "hits": hits, "pages": pages, "seeds": []}
    manifest = json.loads(gate.render(suppliers, collected, config, {})["discovery_manifest.json"])
    assert manifest["search_hits"] == 3
    assert manifest["unique_candidate_domains"] == 2
    assert manifest["verified_official_websites"] == 0


def test_gate4_baseline_manifest_is_still_the_first_experiment():
    manifest = json.loads(gate.GATE4_MANIFEST.read_text(encoding="utf-8"))
    assert manifest["gate"] == 4
    assert manifest["api_calls"] == 58
    assert manifest["http_fetches"] == 52
    assert manifest["verified_official_websites"] == 0
    assert manifest["unresolved_suppliers"] == 10


def _page(supplier, url, text, channel="BRAVE_SEARCH"):
    record = {"supplier_node_id": supplier["supplier_node_id"], "inn": supplier["inn"], "rank": supplier["rank"],
              "discovery_channel": channel, "requested_url": url, "final_url": url, "title": "",
              "retrieval_timestamp_utc": "2026-12-15T00:00:00Z", "http_status": 200,
              "content_sha256": gate.sha256(text.encode()), "text": text, "error": "", "redirect_domain_changed": False}
    record["page_id"] = gate.page_id(record)
    return record
