"""Offline identity checks. None of these pages are real supplier evidence."""
import copy
from pathlib import Path
import sys

BUILD = Path(__file__).resolve().parents[1] / "build"
sys.path.insert(0, str(BUILD))
import discovery_lib as gate4

INN = "7707083893"
OTHER = "500100732259"
IP = "500100732259"


def supplier(inn=INN):
    return {"rank": "1", "supplier_node_id": "node-1", "inn": inn, "entity_type": "legal_entity"}


def hit(url, title="", snippet="", position=0, inn=INN):
    return {"rank": "1", "supplier_node_id": "node-1", "inn": inn, "query": f'"{inn}" реквизиты', "position": position,
            "url": url, "title": title, "snippet": snippet, "provider": "BRAVE_SEARCH_API", "retrieved_at": "2026-01-01T00:00:00Z"}


def page(url, text, final=None, status=200, error=""):
    body = text.encode("utf-8")
    return {"requested_url": url, "final_url": final or url, "http_status": status, "text": text, "error": error,
            "content_sha256": gate4.sha256(body), "retrieval_timestamp_utc": "2026-01-01T00:00:00Z"}


def test_exact_inn_verifies_and_a_longer_number_does_not():
    verified = gate4.judge_page(INN, f"ООО «Ромашка» ИНН {INN}")
    assert verified["verification_status"] == "VERIFIED"
    assert verified["identity_method"] == "EXACT_INN"
    assert verified["legal_or_business_name"].startswith("ООО")
    missed = gate4.judge_page(INN, f"код {INN}0 без реквизитов")
    assert missed["verification_status"] == "REJECTED"
    assert missed["reason"] == "MISSING_IDENTITY"


def test_conflicting_warning_and_directory_pages():
    assert gate4.judge_page(INN, f"ИНН {OTHER}")["reason"] == "CONFLICTING_INN"
    warning = gate4.judge_page(INN, f"Остерегайтесь мошенников, ИНН {INN} нам не принадлежит")
    assert warning["verification_status"] == "REJECTED"
    assert warning["reason"] == "INN_ONLY_IN_WARNING"
    many = " ".join(f"ИНН {suffix}" for suffix in ("7707083893", "500100732259", "7707083894", "5024006966"))
    assert gate4.judge_page(INN, many)["reason"] == "DIRECTORY_LIKE"
    both = gate4.judge_page(INN, f"ИНН {INN} ИНН {OTHER}")
    assert both["verification_status"] == "AMBIGUOUS"


def test_russian_names_individual_entrepreneurs_and_similar_names():
    assert gate4.normalize_legal_name('ООО «Ромашка»') == gate4.normalize_legal_name('Общество с ограниченной ответственностью "Ромашка"')
    entrepreneur = gate4.judge_page(IP, "Индивидуальный предприниматель Петров Петр Петрович, ИНН 500100732259, телефон +7 999 000-00-00")
    assert entrepreneur["verification_status"] == "VERIFIED"
    assert entrepreneur["legal_or_business_name"] == "ИП Петров Петр Петрович"
    assert "999" not in entrepreneur["legal_or_business_name"]
    only_name = gate4.judge_page(INN, "ООО «Ромашка» поставщик оборудования", registry_name="ООО «Ромашка»")
    assert only_name["verification_status"] == "CANDIDATE"
    assert only_name["reason"] == "NAME_WITHOUT_INN"
    similar = gate4.judge_page(INN, "Компания Ромашка поставляет технику", registry_name="ООО «Ромашка Плюс»")
    assert similar["reason"] == "SIMILAR_NAME_ONLY"
    linked = gate4.judge_page(INN, "ООО «Ромашка» ОГРН 1027700132195", registry_name="ООО «Ромашка»", registry_ogrn="1027700132195")
    assert linked["verification_status"] == "VERIFIED"
    assert linked["identity_method"] == "REGISTRY_LINKED_OGRN"


def test_registry_redirect_snippet_http_and_all_suppliers_remain():
    registry = hit("https://www.rusprofile.ru/id/1", snippet=f"ИНН {INN}")
    registry_page = page(registry["url"], f"ООО «Ромашка» ИНН {INN}")
    landing = hit("http://old.example.test/start")
    landing_page = page(landing["url"], f"ИНН {INN}", final="https://shop.example.test/")
    snippet = hit("https://shop.example.test/about", snippet=f"ИНН {INN}")
    failed = hit("https://down.example.test/")
    failed_page = page(failed["url"], "", status=429, error="HTTP 429")
    rows, identity, _ = gate4.judge_records(
        [supplier(), {"rank": "2", "supplier_node_id": "node-2", "inn": OTHER, "entity_type": "individual_entrepreneur"}],
        [registry, landing, snippet, failed], [registry_page, landing_page, failed_page])
    by_url = {row["candidate_url"]: row for row in rows}
    assert by_url[registry["url"]]["verification_status"] == "REJECTED"
    assert by_url[registry["url"]]["reason"].startswith("NOT_AN_OFFICIAL_WEBSITE")
    assert by_url[landing["url"]]["verification_status"] == "VERIFIED"
    assert by_url[landing["url"]]["final_url"] == "https://shop.example.test/"
    assert by_url[snippet["url"]]["verification_status"] == "CANDIDATE"
    assert by_url[snippet["url"]]["reason"] == "SNIPPET_WITHOUT_PAGE_EVIDENCE"
    assert by_url[failed["url"]]["reason"] == "RATE_LIMITED"
    assert [row["outcome"] for row in identity] == ["VERIFIED_WEBSITE", "UNRESOLVED"]
    assert identity[0]["legal_or_business_name"].startswith("ООО")
    assert identity[1]["inn"] == OTHER
    again, _, _ = gate4.judge_records(
        [supplier(), {"rank": "2", "supplier_node_id": "node-2", "inn": OTHER, "entity_type": "individual_entrepreneur"}],
        list(reversed([registry, landing, snippet, failed])), [failed_page, registry_page, landing_page])
    assert [(row["candidate_url"], row["verification_status"]) for row in rows] == [
        (row["candidate_url"], row["verification_status"]) for row in again]


def test_cached_judgement_is_deterministic_and_rejections_do_not_assign_a_website():
    config = gate4.load_config()
    suppliers = [supplier()]
    hits = [hit("https://shop.example.test/", snippet="похожая компания")]
    pages = [page(hits[0]["url"], "ООО «Ромашка Плюс» работает с 2010 года")]
    config = copy.deepcopy(config)
    first = gate4.render_judgement(suppliers, hits, pages, {"blocked": False, "api_calls": 1, "http_fetches": 1, "errors": []}, config)
    second = gate4.render_judgement(suppliers, list(reversed(hits)), list(reversed(pages)), {"blocked": False, "api_calls": 1, "http_fetches": 1, "errors": []}, config)
    assert first["supplier_identity_results.csv"] == second["supplier_identity_results.csv"]
    text = first["supplier_identity_results.csv"].decode()
    assert "VERIFIED_WEBSITE" not in text
    assert "UNRESOLVED" in text


def test_directory_page_is_not_an_official_website_and_neighbor_names_are_not_used():
    directory = gate4.judge_page(INN, f"ЛЕДОВСКОЙ АЛЕКСЕЙ ИГОРЕВИЧ ИНН {INN} Поставщик", host_class="DIRECTORY")
    assert directory["verification_status"] == "REJECTED"
    assert directory["reason"] == "NOT_AN_OFFICIAL_WEBSITE:DIRECTORY"
    assert directory["legal_or_business_name"] == "ИП Ледовской Алексей Игоревич"
    mixed = f'ООО «ЧУЖАЯ» ИНН {OTHER} ООО «КФО365» ИНН 7707083894 ООО «НУЖНАЯ» ИНН {INN}'
    assert gate4.extract_legal_name(mixed, INN) is None
    closest = f'ООО «ЧУЖАЯ» далеко. ООО «НУЖНАЯ» ИНН {INN}'
    assert "НУЖНАЯ" in gate4.extract_legal_name(closest, INN)


def test_committed_discovery_matches_cached_judgement_and_hides_credentials():
    config = gate4.load_config()
    rows = gate4.load_frozen_suppliers(config)
    web = gate4.WEB
    collection = __import__("json").loads((web / "collection.json").read_text(encoding="utf-8"))
    hits = [__import__("json").loads(line) for line in (web / "search_results.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    pages = [__import__("json").loads(line) for line in (web / "snapshots" / "pages.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    rendered = gate4.render_judgement(rows, hits, pages, collection, config)
    for name in ("supplier_identity_results.csv", "candidate_websites.csv", "discovery_manifest.json", "identity_evidence.jsonl"):
        assert (web / name).read_bytes() == rendered[name]
    manifest = __import__("json").loads(rendered["discovery_manifest.json"])
    assert manifest["live_discovery"] == "completed"
    assert manifest["api_calls"] == 58
    assert manifest["suppliers_investigated"] == 10
    assert manifest["verified_official_websites"] == 0
    assert manifest["synthetic_results"] is False
    blob = b"".join((web / name).read_bytes() for name in ("search_results.jsonl", "supplier_identity_results.csv", "discovery_manifest.json", "collection.json"))
    assert b"bsk_live" not in blob and b"X-Subscription-Token" not in blob
    identity = list(__import__("csv").DictReader((web / "supplier_identity_results.csv").open(encoding="utf-8")))
    assert [row["inn"] for row in identity] == [row["inn"] for row in rows]
    assert all(row["outcome"] == "UNRESOLVED" for row in identity)
    assert all("tender-race.ru" not in row["verified_website"] for row in identity)
