"""Fixture tests for the final identity review and Gate 5 corpus. The page text is synthetic."""
from __future__ import annotations

from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
import corpus_lib as corpus
import identity_review_lib as review

INN = "7811756312"
OGRN = "1217800028445"
OTHER = "7735039737"


def page(inn, url, text):
    return {"inn": inn, "final_url": url, "requested_url": url, "text": text, "error": "", "http_status": 200,
            "content_sha256": "abc", "page_id": "p", "supplier_node_id": "node", "title": "t",
            "retrieval_timestamp_utc": "2026-12-15T00:00:00Z", "page_type": "home",
            "collection_method": "TARGETED_VERIFIED_SITE", "verification_method": "EXACT_OPERATOR_INN"}


def test_multi_source_chain_requires_every_retrieved_check():
    name = "ООО «ПРО100СНАБ»"
    complete = [
        page(INN, "https://saby.ru/profile/x", f"ИНН {INN} сайт pro100snab.ru"),
        page(INN, "https://otc.ru/organization/all/x", f"ИНН {INN} https://pro100snab.ru/"),
        page(INN, "https://pro100snab.ru/offerta/", f"Политика. ООО «ПРО100СНАБ» (Оператор). Тел. +7 (812) 245-90-10 ул. Рижская"),
        page(INN, "https://pro100snab.ru/", "Тел. +7 (812) 245-90-10 ул. Рижская"),
        page(INN, "https://pro100snab.clients.site/", f"ИНН {INN} ОГРН {OGRN} +7 (812) 245-90-10 ул. Рижская"),
    ]
    assert review.multi_source_chain(complete, INN, OGRN, "pro100snab.ru", name)["accepted"]
    incomplete = [item for item in complete if "otc.ru" not in item["final_url"]]
    assert not review.multi_source_chain(incomplete, INN, OGRN, "pro100snab.ru", name)["accepted"]


def test_conflicting_operator_inn_rejects_the_candidate():
    lead = {"rank": "4", "inn": "7813645960", "domain": "mks.ru", "ogrn": "", "role": "conflict_check", "urls": []}
    pages = [page("7813645960", "https://mks.ru/ru/contacts", f"ООО «Медицинские компьютерные системы» ИНН {OTHER}")]
    decision = review.judge_lead(lead, pages, "ООО «КОМПЬЮТЕРНЫЕ СИСТЕМЫ»")
    assert decision["method"] == "CONFLICTING_OPERATOR_INN"
    assert decision["conflicting_inn"] == OTHER
    assert decision["outcome"] == "UNRESOLVED"
    assert OTHER in decision["evidence_passage"]


def test_name_and_city_warning_does_not_accept_or_reject():
    lead = {"rank": "8", "inn": "7802693360", "domain": "caros.ru", "ogrn": "", "role": "warning_check", "urls": []}
    pages = [page("7802693360", "https://caros.ru/", "Компания в Москве поставляет холодильное оборудование.")]
    decision = review.judge_lead(lead, pages, "ООО «Карос»")
    assert decision["outcome"] == "UNRESOLVED"
    assert decision["domain_status"] == "CANDIDATE"
    assert decision["warning"] == "ADDRESS_ACTIVITY_WARNING"


def test_review_keeps_ten_suppliers_and_does_not_verify_an_unreviewed_row():
    suppliers = [{"rank": str(i), "inn": f"{i:010d}", "supplier_node_id": f"n{i}", "distinct_relevant_lot_count": "1"} for i in range(1, 11)]
    baseline = [{"rank": row["rank"], "inn": row["inn"], "supplier_node_id": row["supplier_node_id"],
                 "distinct_relevant_lot_count": "1", "legal_or_business_name": "", "candidate_domains": "",
                 "verified_website": "", "identity_evidence": "", "evidence_urls": "", "verification_method": "",
                 "outcome": "UNRESOLVED", "unresolved_reason": "NO_VERIFIED_OFFICIAL_WEBSITE"} for row in suppliers]
    judged = review.review(suppliers, baseline, [])
    assert len(judged["rows"]) == 10
    assert all(row["outcome"] == "UNRESOLVED" for row in judged["rows"])


def test_corpus_admits_only_verified_sites_and_hashes_passages():
    try:
        corpus.assert_only_verified([page("999", "https://example.ru/", "text")], {"7811756312"})
        raised = False
    except ValueError:
        raised = True
    assert raised
    text = "Компания поставляет компьютеры, мониторы и периферийное оборудование организациям Санкт-Петербурга."
    passages = corpus.build_passages([page(INN, "https://officeconnect.ru/about/", text)])
    assert len(passages) == 1
    assert passages[0]["passage_sha256"] == corpus.sha256(passages[0]["text"].encode())
    again = corpus.build_passages([page(INN, "https://officeconnect.ru/about/", text)])
    assert passages[0]["passage_id"] == again[0]["passage_id"]
    assert passages[0]["relevant"] is True


def test_repeated_navigation_is_dropped_and_near_duplicates_share_a_split():
    nav = "Главная Каталог Контакты Доставка Оплата О компании Сервис и поддержка клиентов компании."
    pages = [page(INN, f"https://officeconnect.ru/{name}", nav + " " + extra)
             for name, extra in (("a", "Компьютеры и картриджи для организаций."), ("b", "Серверы и комплектующие для офиса."), ("c", "Принтеры и периферийное оборудование."))]
    for item in pages:
        item["text"] = nav
    passages = corpus.build_passages(pages)
    assert passages == []
    left = "Компания поставляет компьютеры, мониторы, принтеры и картриджи организациям."
    right = "Компания поставляет компьютеры, мониторы, принтеры и картриджи организациям сегодня."
    split = corpus.split_passages(corpus.build_passages([
        page(INN, "https://officeconnect.ru/a", left),
        page(INN, "https://officeconnect.ru/b", right),
    ]))
    groups = {item["passage_id"]: item["split"] for item in split["assignment"]}
    assert len(set(groups.values())) == 1
    assert split["company_holdout"] is False


def test_gate4_and_gate4b_counts_are_unchanged():
    gate4 = json.loads(Path("coursework/supplier_radar_kg/task2/data/web/discovery_manifest.json").read_text())
    gate4b = json.loads(Path("coursework/supplier_radar_kg/task2/data/web_v2/discovery_manifest.json").read_text())
    assert gate4["api_calls"] == 58 and gate4["verified_official_websites"] == 0
    assert gate4b["api_calls"] == 124 and gate4b["verified_official_websites"] == 1
