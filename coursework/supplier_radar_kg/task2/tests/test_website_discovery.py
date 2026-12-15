"""Offline Gate 4 discovery tests. Fixtures are not evidence about the frozen suppliers."""
import copy
from pathlib import Path
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit

import pytest

BUILD = Path(__file__).resolve().parents[1] / "build"
sys.path.insert(0, str(BUILD))
import discovery_lib as gate4

INN = "7707083893"
SECRET = "super-secret-token"


def supplier(inn=INN, rank="1", node="node-1"):
    return {"rank": rank, "supplier_node_id": node, "inn": inn, "entity_type": "legal_entity"}


@pytest.fixture(scope="module")
def config():
    loaded = gate4.load_config()
    loaded["fetch"]["extra_pages"] = 0
    return loaded


def test_frozen_top10_hashes_and_order(config):
    rows = gate4.load_frozen_suppliers(config)
    assert [row["rank"] for row in rows] == [str(i) for i in range(1, 11)]
    assert len({row["inn"] for row in rows}) == 10
    assert len({row["supplier_node_id"] for row in rows}) == 10
    assert rows[0]["inn"] == "780519522471"


def test_tampered_frozen_csv_is_rejected(config, tmp_path):
    raw = gate4.TOP10_CSV.read_bytes().replace(b"780519522471", b"780519522470", 1)
    path = tmp_path / "top10_suppliers.csv"
    path.write_bytes(raw)
    with pytest.raises(gate4.DiscoveryError, match="CSV hash"):
        gate4.load_frozen_suppliers(config, csv_path=path)


def test_inn_queries_are_deterministic_and_quoted(config):
    first = gate4.inn_queries(INN, config)
    assert first == gate4.inn_queries(INN, config)
    assert first[0] == f'"{INN}" официальный сайт'
    assert all(INN in query for query in first)
    assert len(first) == 4


def test_brave_parser_and_credential_are_not_stored(config):
    class Api:
        def __init__(self):
            self.headers = []

        def request_json(self, url, headers):
            self.headers.append(headers)
            raise RuntimeError(f"failed with {SECRET}")

        def get(self, url, robots=True):
            raise AssertionError("pages are not fetched when search fails")

    api = Api()
    hits, pages, collection = gate4.collect(config, [supplier()], {config["brave"]["env_var"]: SECRET}, api, lambda: "2026-01-01T00:00:00Z")
    rendered = gate4.render_judgement([supplier()], hits, pages, collection, config)
    blob = b"".join(rendered.values())
    assert SECRET.encode() not in blob
    assert api.headers[0]["X-Subscription-Token"] == SECRET
    assert collection["api_calls"] == 4
    assert "REDACTED" in collection["errors"][0]


def test_missing_credential_makes_no_calls_and_keeps_ten_suppliers(config):
    class Api:
        def request_json(self, url, headers):
            raise AssertionError("Brave was called without a credential")

    hits, pages, collection = gate4.collect(config, [supplier()], {}, Api(), lambda: "2026-01-01T00:00:00Z")
    assert hits == [] and pages == [] and collection["blocked"] is True and collection["api_calls"] == 0
    rows = gate4.load_frozen_suppliers(config)
    rendered = gate4.render_blocked(rows, config)
    identity = rendered["supplier_identity_results.csv"].decode()
    assert identity.count("UNRESOLVED") == 10
    assert rendered["search_results.jsonl"] == b""
    assert b"https://" not in rendered["candidate_websites.csv"]


def test_name_queries_follow_a_registry_snippet_and_budget_stops(config):
    seen = []

    class Api:
        def request_json(self, url, headers):
            query = parse_qs(urlsplit(url).query)["q"][0]
            seen.append(query)
            if "реквизиты" in query and "Ромашка" not in query:
                return {"web": {"results": [{"url": "https://www.rusprofile.ru/id/1", "title": "ООО «Ромашка»",
                                             "description": f"ИНН {INN}"}]}}
            return {"web": {"results": []}}

        def get(self, url, robots=True):
            return url, "<html></html>"

    limited = copy.deepcopy(config)
    limited["brave"]["max_queries"] = 2
    hits, _, collection = gate4.collect(limited, [supplier()], {"BRAVE_SEARCH_API_KEY": "k"}, Api(), lambda: "2026-01-01T00:00:00Z")
    assert collection["api_calls"] == 2
    assert "QUERY_BUDGET_EXHAUSTED" in collection["errors"]
    assert hits and hits[0]["provider"] == "BRAVE_SEARCH_API"
    full = copy.deepcopy(config)
    full["fetch"]["extra_pages"] = 0
    _, _, second = gate4.collect(full, [supplier()], {"BRAVE_SEARCH_API_KEY": "k"}, Api(), lambda: "2026-01-01T00:00:00Z")
    assert second["api_calls"] == 6
    assert any("Ромашка" in query for query in seen)


def test_cli_blocks_without_writing_synthetic_sites(tmp_path):
    env = {key: value for key, value in __import__("os").environ.items() if key != "BRAVE_SEARCH_API_KEY"}
    completed = subprocess.run([sys.executable, str(BUILD / "05_discover_websites.py"), "--output-dir", str(tmp_path)],
                               cwd=gate4.ROOT, env=env, capture_output=True, text=True)
    assert completed.returncode == 2
    assert "BRAVE_SEARCH_API_KEY" in completed.stderr
    assert (tmp_path / "search_results.jsonl").read_bytes() == b""
    assert "https://" not in (tmp_path / "supplier_identity_results.csv").read_text(encoding="utf-8")
