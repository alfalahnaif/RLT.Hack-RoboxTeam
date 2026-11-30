import pytest

import httpx

from app.api.solution_search import Criterion, EvidencePage, FailoverSolutionLlm, NeedPlan, SolutionLlm, assess_pages, choose_pages, configured_llm, enforce_explicit_requirements, fallback_search_queries, fallback_search_query, normalize_required_criteria, russian_market_query, sanitize_search_query, run_search
from app.enrichment.discovery import SearchHit


def test_choose_pages_keeps_one_safe_page_per_vendor():
    hits = [SearchHit("https://vendor.example/product", "BRAVE", 0),
            SearchHit("https://vendor.example/pricing", "BRAVE", 1),
            SearchHit("https://directory.example/list", "BRAVE", 2),
            SearchHit("http://localhost/admin", "BRAVE", 3)]
    assert [h.url for h in choose_pages(hits, limit=3)] == ["https://vendor.example/product", "https://directory.example/list"]


def test_choose_pages_skips_comparison_blog_as_product_evidence():
    hits = [SearchHit("https://vendor.example/blog/best-scada-products", "BRAVE", 0),
            SearchHit("https://vendor.example/products/scada", "BRAVE", 1)]
    assert [hit.url for hit in choose_pages(hits)] == ["https://vendor.example/products/scada"]


def test_assessment_rejects_quotes_not_in_fetched_pages():
    plan = NeedPlan(search_queries=["support software official product"], criteria=[Criterion(name="Arabic support", weight=1)])
    pages = [EvidencePage(id="p1", url="https://vendor.example/product", title="Vendor", text="Vendor supports Arabic support teams.")]

    class FakeLlm:
        def assess(self, need, plan, pages):
            return {"candidates": [{"provider": "Vendor", "offering": "Product", "page_id": "p1", "ratings": [
                {"criterion": "Arabic support", "score": 5, "quote": "Invented SOC 2 certification", "page_id": "p1"}]}]}

    assert assess_pages("support software", plan, pages, FakeLlm()) == []


def test_assessment_scores_only_grounded_criteria():
    plan = NeedPlan(search_queries=["support software official product"], criteria=[Criterion(name="Arabic support", weight=2), Criterion(name="Price", weight=1)])
    pages = [EvidencePage(id="p1", url="https://vendor.example/product", title="Vendor", text="Vendor supports Arabic support teams. Pricing is available on request.")]

    class FakeLlm:
        def assess(self, need, plan, pages):
            return {"candidates": [{"provider": "Vendor", "offering": "Product", "page_id": "p1", "ratings": [
                {"criterion": "Arabic support", "score": 4, "quote": "supports Arabic support teams", "page_id": "p1"},
                {"criterion": "Price", "score": None, "quote": None, "page_id": None}]}]}

    ranked = assess_pages("support software", plan, pages, FakeLlm())
    assert len(ranked) == 1
    assert ranked[0].score == 80
    assert ranked[0].evidence_coverage == pytest.approx(2 / 3, abs=.001)
    assert ranked[0].ratings[1].score is None


def test_required_criterion_unknown_keeps_candidate_for_review():
    plan = NeedPlan(search_queries=["support software"], criteria=[Criterion(name="Arabic", weight=1, required=True)])
    pages = [EvidencePage(id="p1", url="https://vendor.example/product", title="Vendor", text="Vendor support product")]

    class FakeLlm:
        def assess(self, need, plan, pages):
            return {"candidates": [{"provider": "Vendor", "offering": "Product", "page_id": "p1", "ratings": [
                {"criterion": "Arabic", "score": None, "quote": None, "page_id": None}]}]}

    # A relevant claim is needed to assess a candidate; an unknown required
    # criterion must remain visible as a review item, never as a verified match.
    pages[0].text = "Vendor support product with a ticketing interface"
    plan.criteria.append(Criterion(name="Ticketing", weight=1))

    class ReviewLlm:
        def assess(self, need, plan, pages):
            return {"candidates": [{"provider": "Vendor", "offering": "Product", "page_id": "p1", "ratings": [
                {"criterion": "Arabic", "score": None, "quote": None, "page_id": None},
                {"criterion": "Ticketing", "score": 4, "quote": "ticketing interface", "page_id": "p1"}]}]}

    ranked = assess_pages("Arabic support", plan, pages, ReviewLlm())
    assert len(ranked) == 1
    assert ranked[0].eligibility == "NEEDS_VERIFICATION"
    assert ranked[0].missing_requirements == ["Arabic"]


def test_verified_required_mismatch_still_excludes_candidate():
    plan = NeedPlan(search_queries=["support software"], criteria=[Criterion(name="Arabic", weight=1, required=True)])
    pages = [EvidencePage(id="p1", url="https://vendor.example/product", title="Vendor", text="Vendor supports English only.")]

    class FakeLlm:
        def assess(self, need, plan, pages):
            return {"candidates": [{"provider": "Vendor", "offering": "Product", "page_id": "p1", "ratings": [
                {"criterion": "Arabic", "score": 1, "quote": "supports English only", "page_id": "p1"}]}]}

    assert assess_pages("Arabic support", plan, pages, FakeLlm()) == []


def test_unrelated_directory_cannot_masquerade_as_official_provider():
    plan = NeedPlan(search_queries=["support software"], criteria=[Criterion(name="Fit", weight=1)])
    pages = [EvidencePage(id="p1", url="https://directory.example/vendor", title="Vendor", text="Vendor support product")]

    class FakeLlm:
        def assess(self, need, plan, pages):
            return {"candidates": [{"provider": "Vendor", "offering": "Product", "page_id": "p1", "ratings": [
                {"criterion": "Fit", "score": 5, "quote": "support product", "page_id": "p1"}]}]}

    assert assess_pages("support software", plan, pages, FakeLlm()) == []


def test_llm_rate_limit_keeps_checked_sources_without_claiming_rank(monkeypatch):
    class RateLimitedLlm:
        def plan(self, need):
            raise httpx.HTTPStatusError("429", request=httpx.Request("POST", "https://llm.example"),
                                        response=httpx.Response(429, request=httpx.Request("POST", "https://llm.example")))

        def assess(self, need, plan, pages):
            raise httpx.HTTPStatusError("429", request=httpx.Request("POST", "https://llm.example"),
                                        response=httpx.Response(429, request=httpx.Request("POST", "https://llm.example")))

    monkeypatch.setattr("app.api.solution_search.BraveSearchApi.search_web",
                        lambda self, query, count: [SearchHit("https://vendor.example/product", "BRAVE", 0, title="Vendor")])
    result = run_search("Find support software", brave_key="test", llm=RateLimitedLlm(), fetch=lambda url: "Vendor support product")
    assert result.candidates == []
    assert result.sources[0].url == "https://vendor.example/product"
    assert result.sources[0].checked_at == result.searched_at
    assert any("LLM" in warning for warning in result.warnings)


def test_fallback_plan_never_verifies_unassessed_user_requirements(monkeypatch):
    class MalformedPlanner:
        def plan(self, need):
            raise ValueError("invalid LLM plan")

        def assess(self, need, plan, pages):
            return {"candidates": [{"provider": "Vendor", "offering": "SCADA", "page_id": "p1", "ratings": [
                {"criterion": "Functional fit", "score": 5, "quote": "water SCADA platform", "page_id": "p1"}]}]}

    monkeypatch.setattr("app.api.solution_search.BraveSearchApi.search_web",
                        lambda self, query, **kwargs: [SearchHit("https://vendor.example/water", "BRAVE", 0, title="Vendor")])
    result = run_search("SCADA for water requiring OPC UA and security controls", brave_key="test", llm=MalformedPlanner(),
                        fetch=lambda url: "Vendor water SCADA platform")
    assert result.candidates[0].eligibility == "NEEDS_VERIFICATION"
    assert result.candidates[0].missing_requirements == ["Original requirements need individual verification"]


def test_openrouter_takes_over_after_primary_failure_and_stays_active():
    calls = []

    class Primary:
        def plan(self, need):
            calls.append("primary-plan")
            request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
            raise httpx.HTTPStatusError("Groq rate limited", request=request, response=httpx.Response(429, request=request))

        def assess(self, need, plan, pages):
            calls.append("primary-assess")
            raise AssertionError("primary should not be retried after failover")

    class Fallback:
        def plan(self, need):
            calls.append("fallback-plan")
            return NeedPlan(search_queries=["official support software"], criteria=[Criterion(name="Fit", weight=1)])

        def assess(self, need, plan, pages):
            calls.append("fallback-assess")
            return {"candidates": []}

    llm = FailoverSolutionLlm(Primary(), Fallback())
    plan = llm.plan("support software")
    llm.assess("support software", plan, [])
    assert calls == ["primary-plan", "fallback-plan", "fallback-assess"]
    assert llm.used_fallback


def test_successful_primary_does_not_call_openrouter():
    class Primary:
        def plan(self, need):
            return NeedPlan(search_queries=["support software"], criteria=[Criterion(name="Fit", weight=1)])

    class Fallback:
        def plan(self, need):
            raise AssertionError("fallback should not be called")

    llm = FailoverSolutionLlm(Primary(), Fallback())
    assert llm.plan("support software").search_queries == ["support software"]
    assert not llm.used_fallback


def test_configured_llm_uses_openrouter_alone_when_groq_is_missing(monkeypatch):
    monkeypatch.delenv("SOLUTION_LLM_API_KEY", raising=False)
    monkeypatch.delenv("SOLUTION_LLM_MODEL", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "router-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "openai/gpt-oss-20b:free")
    llm = configured_llm()
    assert llm.model == "openai/gpt-oss-20b:free"
    assert llm.url == "https://openrouter.ai/api/v1/chat/completions"


def test_groq_toggle_uses_openrouter_even_when_groq_key_exists(monkeypatch):
    monkeypatch.setenv("SOLUTION_GROQ_ENABLED", "0")
    monkeypatch.setenv("SOLUTION_LLM_API_KEY", "groq-key")
    monkeypatch.setenv("SOLUTION_LLM_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("SOLUTION_LLM_MODEL", "qwen/qwen3.8-27b")
    monkeypatch.setenv("OPENROUTER_API_KEY", "router-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "openai/gpt-oss-120b")
    llm = configured_llm()
    assert isinstance(llm, SolutionLlm)
    assert llm.model == "openai/gpt-oss-120b"
    assert llm.url == "https://openrouter.ai/api/v1/chat/completions"


def test_openrouter_is_default_primary_without_toggle(monkeypatch):
    monkeypatch.delenv("SOLUTION_GROQ_ENABLED", raising=False)
    monkeypatch.setenv("SOLUTION_LLM_API_KEY", "groq-key")
    monkeypatch.setenv("SOLUTION_LLM_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("SOLUTION_LLM_MODEL", "qwen/qwen3.8-27b")
    monkeypatch.setenv("OPENROUTER_API_KEY", "router-key")
    monkeypatch.setenv("OPENROUTER_MODEL", "openai/gpt-oss-120b")
    llm = configured_llm()
    assert isinstance(llm, SolutionLlm)
    assert llm.url == "https://openrouter.ai/api/v1/chat/completions"


def test_groq_can_be_reenabled_without_restoring_code(monkeypatch):
    monkeypatch.setenv("SOLUTION_GROQ_ENABLED", "1")
    monkeypatch.setenv("SOLUTION_LLM_API_KEY", "groq-key")
    monkeypatch.setenv("SOLUTION_LLM_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("SOLUTION_LLM_MODEL", "qwen/qwen3.8-27b")
    monkeypatch.setenv("OPENROUTER_API_KEY", "router-key")
    llm = configured_llm()
    assert isinstance(llm, FailoverSolutionLlm)
    assert llm.primary.url == "https://api.groq.com/openai/v1/chat/completions"


def test_openrouter_uses_bearer_key_and_json_response_format(monkeypatch):
    sent = []

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, url, headers, json):
            sent.append((url, headers, json))
            return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok":true}'}}]},
                                  request=httpx.Request("POST", url))

    monkeypatch.setattr("app.api.solution_search.httpx.Client", FakeClient)
    llm = SolutionLlm("secret", "https://openrouter.ai/api/v1", "openai/gpt-oss-20b:free")
    assert llm._json("Return JSON", {"need": "test"}) == {"ok": True}
    assert sent[0][0] == "https://openrouter.ai/api/v1/chat/completions"
    assert sent[0][1]["Authorization"] == "Bearer secret"
    assert sent[0][2]["response_format"] == {"type": "json_object"}


def test_openrouter_retries_one_transient_timeout(monkeypatch):
    calls = []

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, url, headers, json):
            calls.append(url)
            if len(calls) == 1:
                raise httpx.ReadTimeout("temporary timeout")
            return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok":true}'}}]},
                                  request=httpx.Request("POST", url))

    monkeypatch.setattr("app.api.solution_search.httpx.Client", FakeClient)
    assert SolutionLlm("secret", "https://openrouter.ai/api/v1", "model")._json("Return JSON", {}) == {"ok": True}
    assert len(calls) == 2


def test_search_reports_openrouter_fallback_with_grounded_result(monkeypatch):
    class Primary:
        def plan(self, need):
            raise httpx.ReadTimeout("Groq unavailable")

    class Fallback:
        def plan(self, need):
            return NeedPlan(search_queries=["vendor support"], criteria=[Criterion(name="Fit", weight=1)])

        def assess(self, need, plan, pages):
            return {"candidates": [{"provider": "Vendor", "offering": "Support", "page_id": "p1", "ratings": [
                {"criterion": "Fit", "score": 4, "quote": "support platform", "page_id": "p1"}]}]}

    monkeypatch.setattr("app.api.solution_search.BraveSearchApi.search_web",
                        lambda self, query, count: [SearchHit("https://vendor.example/product", "BRAVE", 0, title="Vendor")])
    result = run_search("Find support software", brave_key="test", llm=FailoverSolutionLlm(Primary(), Fallback()),
                        fetch=lambda url: "Vendor support platform")
    assert len(result.candidates) == 1
    assert result.candidates[0].score == 80
    assert "OpenRouter used after the primary LLM failed" in result.warnings


def test_broad_scada_question_has_focused_fallback_query():
    query = "What is the best company in the world for industrial control systems, specifically in SCADA?"
    assert fallback_search_query(query) == "industrial control systems SCADA official vendor product"


def test_fallback_splits_explicit_requirements_into_focused_web_queries():
    query = ("Compare SCADA platforms for a water treatment plant requiring OPC UA integration, "
             "remote monitoring, and documented security controls.")
    assert fallback_search_queries(query) == [
        "SCADA platforms water treatment plant OPC UA integration official vendor product",
        "SCADA platforms water treatment plant remote monitoring official vendor product",
        "SCADA platforms water treatment plant documented security controls official vendor product",
    ]


def test_required_criterion_drops_unrequested_example_standard():
    plan = NeedPlan(search_queries=["SCADA security"], criteria=[
        Criterion(name="Documented security controls (e.g., IEC 62443 compliance)", weight=2, required=True),
        Criterion(name="OPC UA integration (as requested)", weight=1, required=True),
    ])
    normalize_required_criteria(plan, "Require documented security controls and OPC UA integration (as requested)")
    assert [criterion.name for criterion in plan.criteria] == [
        "Documented security controls", "OPC UA integration (as requested)"]


def test_planner_accepts_descriptive_criterion_name():
    criterion = Criterion(name="Offers documented security controls (e.g., authentication, encryption, audit logging)",
                          weight=2, required=True)
    assert criterion.required


def test_explicit_requirements_override_llm_added_restrictions():
    query = ("Compare SCADA platforms for a water treatment plant requiring OPC UA integration, "
             "remote monitoring, and documented security controls.")
    plan = NeedPlan(search_queries=["SCADA water"], criteria=[
        Criterion(name="OPC UA server/client functionality", weight=2, required=True),
        Criterion(name="Web-based remote monitoring dashboards", weight=2, required=True),
        Criterion(name="Water treatment fit", weight=1),
    ])
    enforce_explicit_requirements(plan, query)
    assert [criterion.name for criterion in plan.criteria if criterion.required] == [
        "OPC UA integration", "remote monitoring", "documented security controls"]
    assert plan.criteria[-1].name == "Water treatment fit"


def test_search_plan_drops_unsupplied_site_filter_placeholder():
    assert sanitize_search_query("SCADA OPC UA security site:vendor.com", "water treatment SCADA") == "SCADA OPC UA security"
    assert sanitize_search_query("MasterSCADA training site:prosoft.ru", "Compare offerings from prosoft.ru") == "MasterSCADA training site:prosoft.ru"


def test_russian_market_query_combines_named_product_and_local_roles():
    query = "Which industrial automation distributors in Russia supply MasterSCADA 4D and provide certified training?"
    assert russian_market_query(query) == "MasterSCADA 4D дистрибьютор обучение Россия"


def test_cyrillic_provider_name_matches_its_official_domain():
    plan = NeedPlan(search_queries=["MasterSCADA Россия"], criteria=[Criterion(name="Training", weight=1)])
    pages = [EvidencePage(id="p1", url="https://www.prosoft.ru/training", title="ПРОСОФТ", text="ПРОСОФТ проводит обучение MasterSCADA 4D")]

    class FakeLlm:
        def assess(self, need, plan, pages):
            return {"candidates": [{"provider": "ПРОСОФТ", "offering": "MasterSCADA 4D training", "page_id": "p1", "ratings": [
                {"criterion": "Training", "score": 5, "quote": "проводит обучение MasterSCADA 4D", "page_id": "p1"}]}]}

    assert len(assess_pages("training", plan, pages, FakeLlm())) == 1


@pytest.mark.parametrize("quote,page_id", [("   ", "p1"), ("Arabic support", "p2"), ("Arabic support", "missing")])
def test_required_claim_needs_nonempty_quote_on_same_vendor(quote, page_id):
    plan = NeedPlan(search_queries=["support"], criteria=[
        Criterion(name="Arabic", weight=1, required=True), Criterion(name="Ticketing", weight=1)])
    pages = [EvidencePage(id="p1", url="https://vendor.example/product", title="Vendor", text="Ticketing platform"),
             EvidencePage(id="p2", url="https://other.example/product", title="Other", text="Arabic support")]

    class Llm:
        def assess(self, *args):
            return {"candidates": [{"provider": "Vendor", "offering": "Support", "page_id": "p1", "ratings": [
                {"criterion": "Arabic", "score": 5, "quote": quote, "page_id": page_id},
                {"criterion": "Ticketing", "score": 4, "quote": "Ticketing platform", "page_id": "p1"}]}]}

    result = assess_pages("Arabic support", plan, pages, Llm())
    assert result[0].eligibility == "NEEDS_VERIFICATION"
    assert result[0].missing_requirements == ["Arabic"]
    assert result[0].ratings[0].score is None
    assert result[0].ratings[0].quote is None


def test_redirected_page_is_attributed_to_final_domain(monkeypatch):
    from app.api.solution_search import FetchedPage

    class Llm:
        def plan(self, need):
            return NeedPlan(search_queries=["support"], criteria=[Criterion(name="Fit", weight=1)])

        def assess(self, *args):
            return {"candidates": []}

    monkeypatch.setattr("app.api.solution_search.BraveSearchApi.search_web",
                        lambda *a, **k: [SearchHit("https://old.example/product", "BRAVE", 0)])
    result = run_search("support software", brave_key="test", llm=Llm(),
                        fetch=lambda url: FetchedPage("https://vendor.example/product", "Vendor product"))
    assert result.sources[0].url == "https://vendor.example/product"


def test_solution_routes_and_configuration_errors(monkeypatch):
    from fastapi.testclient import TestClient
    from app.api.main import app

    monkeypatch.setenv("SEMANTIC_WARMUP", "0")
    for key in ("BRAVE_SEARCH_API_KEY", "SOLUTION_LLM_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    routes = {(method, route.path) for route in app.routes for method in getattr(route, "methods", [])}
    assert {("POST", "/api/v1/solution-search"), ("POST", "/api/v1/solution-discovery"),
            ("POST", "/api/v1/supplier-search"), ("GET", "/api/v1/health")} <= routes
    with TestClient(app) as client:
        for endpoint in ("solution-search", "solution-discovery"):
            response = client.post("/api/v1/" + endpoint, json={"query": "support software"})
            assert response.status_code == 503
            assert response.json()["detail"]["code"] == "BRAVE_NOT_CONFIGURED"
        monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "test-not-used")
        response = client.post("/api/v1/solution-search", json={"query": "support software"})
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "SOLUTION_LLM_NOT_CONFIGURED"


@pytest.mark.parametrize("url", ["https://localhost/", "https://127.0.0.1/", "https://[::1]/",
    "https://10.1.2.3/", "https://172.16.0.1/", "https://192.168.1.1/", "https://169.254.169.254/",
    "https://[fe80::1]/", "https://user:pass@vendor.example/", "https://@vendor.example/",
    "http://vendor.example/", "https://vendor.example:99999/"])
def test_unsafe_page_urls_are_rejected_before_fetch(monkeypatch, url):
    from app.api.solution_search import _pinned_url

    def no_dns(*args, **kwargs):
        raise AssertionError("unsafe URL reached DNS")

    monkeypatch.setattr("app.api.solution_search.socket.getaddrinfo", no_dns)
    with pytest.raises(ValueError):
        _pinned_url(url)


@pytest.mark.parametrize("addresses", [["127.0.0.1"], ["10.0.0.1"], ["169.254.1.1"],
                                      ["93.184.216.34", "::1"], []])
def test_private_or_mixed_dns_answers_are_rejected(monkeypatch, addresses):
    from app.api.solution_search import _pinned_url
    monkeypatch.setattr("app.api.solution_search.socket.getaddrinfo",
                        lambda *a, **k: [(2, 1, 6, "", (address, 443)) for address in addresses])
    with pytest.raises(ValueError):
        _pinned_url("https://vendor.example/")


def test_fetch_pins_public_ip_preserves_tls_name_and_rechecks_redirect(monkeypatch):
    from app.api.solution_search import fetch_page
    real_client = httpx.Client
    requests, resolutions = [], []

    def resolve(host, port, **kwargs):
        resolutions.append(host)
        return [(2, 1, 6, "", ("93.184.216.34", port))]

    def handler(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(302, headers={"Location": "https://other.example/final"})
        return httpx.Response(200, headers={"Content-Type": "text/html"}, text="<p>Evidence</p>")

    def client(**kwargs):
        assert kwargs["follow_redirects"] is False and kwargs["trust_env"] is False
        assert kwargs["timeout"] == 6
        assert kwargs["limits"].max_keepalive_connections == 0
        return real_client(**kwargs, transport=httpx.MockTransport(handler))

    monkeypatch.setattr("app.api.solution_search.socket.getaddrinfo", resolve)
    monkeypatch.setattr("app.api.solution_search.httpx.Client", client)
    page = fetch_page("https://vendor.example/start")
    assert page.url == "https://other.example/final" and page.text == "Evidence"
    assert resolutions == ["vendor.example", "other.example"]  # exactly one resolution per hop
    assert all(r.url.host == "93.184.216.34" for r in requests)
    assert [r.headers["Host"] for r in requests] == ["vendor.example", "other.example"]
    assert [r.extensions["sni_hostname"] for r in requests] == ["vendor.example", "other.example"]


@pytest.mark.parametrize("mode", ["private_redirect", "large", "not_html", "redirect_loop", "missing_location"])
def test_fetch_bounds_and_unsafe_redirects_remain_enforced(monkeypatch, mode):
    from app.api.solution_search import fetch_page
    real_client = httpx.Client
    requests = []
    monkeypatch.setattr("app.api.solution_search.socket.getaddrinfo",
                        lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])

    def handler(request):
        requests.append(request)
        if mode == "missing_location":
            return httpx.Response(302)
        if mode in ("private_redirect", "redirect_loop"):
            return httpx.Response(302, headers={"Location": "https://127.0.0.1/" if mode == "private_redirect" else "/again"})
        return httpx.Response(200, headers={"Content-Type": "text/html" if mode == "large" else "application/json"},
                              content=b"x" * (500_001 if mode == "large" else 10))

    monkeypatch.setattr("app.api.solution_search.httpx.Client",
                        lambda **kwargs: real_client(**kwargs, transport=httpx.MockTransport(handler)))
    with pytest.raises(ValueError):
        fetch_page("https://vendor.example/")
    assert len(requests) == (3 if mode == "redirect_loop" else 1)
