from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from app.api.main import app
from app.enrichment.discovery import BraveSearchApi


class FakeFetcher:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []
        self.closed = False

    def close(self):
        self.closed = True

    def request_json(self, url, headers):
        self.calls.append((url, headers))
        return self.payload


def test_brave_global_search_uses_existing_adapter_without_russian_filter():
    fetcher = FakeFetcher({"web": {"results": [{"url": "https://vendor.example/product", "title": "Product", "description": "Details"}]}})
    hits = BraveSearchApi("secret", fetcher).search_web("AI document search", count=7)
    params = parse_qs(urlsplit(fetcher.calls[0][0]).query)
    assert params == {"q": ["AI document search"], "count": ["7"], "country": ["ALL"], "search_lang": ["en"], "result_filter": ["web"]}
    assert fetcher.calls[0][1]["X-Subscription-Token"] == "secret"
    assert hits[0].url == "https://vendor.example/product"


def test_brave_can_target_russian_market_without_changing_global_default():
    fetcher = FakeFetcher({"web": {"results": []}})
    BraveSearchApi("secret", fetcher).search_web("SCADA поставщик Россия", count=5, country="RU", search_lang="ru")
    params = parse_qs(urlsplit(fetcher.calls[0][0]).query)
    assert params["country"] == ["RU"]
    assert params["search_lang"] == ["ru"]


def test_brave_global_search_rejects_invalid_query_and_count():
    fetcher = FakeFetcher({})
    provider = BraveSearchApi("secret", fetcher)
    for query, count in [("", 5), ("x" * 601, 5), ("word " * 76, 5), ("valid", 0), ("valid", 21)]:
        try:
            provider.search_web(query, count=count)
        except ValueError:
            pass
        else:
            raise AssertionError("expected ValueError")
    assert fetcher.calls == []


def test_solution_discovery_requires_brave_key(monkeypatch):
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    monkeypatch.setenv("SEMANTIC_WARMUP", "0")
    with TestClient(app) as client:
        response = client.post("/api/v1/solution-discovery", json={"query": "AI document search"})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "BRAVE_NOT_CONFIGURED"


def test_solution_discovery_returns_global_leads_as_unverified(monkeypatch):
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "secret")
    monkeypatch.setenv("SEMANTIC_WARMUP", "0")
    fetcher = FakeFetcher({"web": {"results": [
        {"url": "https://vendor.example/product", "title": "Vendor product", "description": "A snippet"},
        {"url": "https://vendor.example/product", "title": "Duplicate", "description": "Duplicate"},
        {"url": "http://localhost/internal", "title": "Local", "description": "Unsafe"},
    ]}})
    monkeypatch.setattr("app.api.solution_discovery.make_fetcher", lambda: fetcher)
    with TestClient(app) as client:
        response = client.post("/api/v1/solution-discovery", json={"query": "AI document search"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["query"] == "AI document search"
    assert fetcher.closed
    assert data["results"] == [{"url": "https://vendor.example/product", "title": "Vendor product", "snippet": "A snippet", "source": "BRAVE_SEARCH_API", "evidence_status": "UNVERIFIED_SEARCH_HIT"}]
