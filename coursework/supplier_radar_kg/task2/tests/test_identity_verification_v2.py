"""Gate 4B offline identity tests. Page text here is synthetic and is not evidence about the frozen suppliers."""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
import discovery_v2_lib as gate

INN = "7806301091"
OTHER = "7707083893"


def ogrn13(body: str) -> str:
    return body + str(int(body) % 11 % 10)


def ogrnip(body: str) -> str:
    return body + str(int(body) % 13 % 10)


def test_ogrn_and_ogrnip_checksums_and_boundaries():
    company = ogrn13("104785501667")
    person = ogrnip("32078470012438")
    assert gate.ogrn_checksum_ok(company) and gate.ogrn_kind(company) == "OGRN"
    assert gate.ogrn_checksum_ok(person) and gate.ogrn_kind(person) == "OGRNIP"
    assert not gate.ogrn_checksum_ok(company[:-1] + "0") if company[-1] != "0" else not gate.ogrn_checksum_ok(company[:-1] + "1")
    assert not gate.ogrn_checksum_ok(person[:13])
    text = f"ООО «Ромашка» ИНН {INN} ОГРНИП {person}"
    assert gate.extract_ogrn(text, INN) == person
    assert gate.extract_ogrn(text, INN) != person[:13]


def test_legal_name_normalization_and_registry_website_link():
    config = gate.load_config()
    assert gate.normalize_legal_name("ООО «ОФИС-КОННЕКТ»") == "офис-коннект"
    text = f"Сайт https://roma.example/ ООО «Ромашка» ИНН {INN} ОГРН {ogrn13('104785501667')}"
    assert gate.explicit_websites(text, INN, config) == ["https://roma.example/"]


def test_multi_company_page_does_not_assign_a_neighbor_name():
    config = gate.load_config()
    supplier = {"rank": "1", "supplier_node_id": "node", "inn": INN}
    text = f"ООО «ЧУЖАЯ» ИНН {OTHER} ООО «ЕЩЕ» ИНН 7813645960 ООО «НУЖНАЯ» ИНН {INN}"
    page = _page(supplier, "https://lists.example/catalog", text)
    identity = gate.resolve_identity(supplier, [page], config)
    assert identity["identity_status"] == "UNRESOLVED"
    assert identity["legal_or_business_name"] == ""
    assert identity["explicit_websites"] == []


def test_exact_operator_inn_is_attributed_to_the_page_that_contains_it():
    config = gate.load_config()
    suppliers = gate.load_frozen_suppliers(config)
    supplier = next(row for row in suppliers if row["inn"] == INN)
    home = _page(supplier, "https://roma.example/", "Каталог оборудования")
    contact = _page(supplier, "https://roma.example/contacts/", f"Реквизиты ООО «Ромашка» ИНН {INN}")
    collected = _collected(suppliers, [home, contact])
    rendered = gate.render(suppliers, collected, config, {})
    evidence = [gate.json.loads(line) for line in rendered["identity_evidence.jsonl"].decode().splitlines() if line.strip()]
    own = [row for row in evidence if row["inn"] == INN]
    assert own and own[0]["source_url"] == "https://roma.example/contacts/"
    assert own[0]["verification_method"] == "EXACT_OPERATOR_INN"
    assert "snapshots/pages.jsonl" in rendered
    pages = rendered["snapshots/pages.jsonl"].decode().splitlines()
    assert len(pages) == 2
    assert json_loads(pages[0])["final_url"] != json_loads(pages[1])["final_url"]


def test_third_party_inn_conflict_kpp_and_redirect_do_not_verify():
    config = gate.load_config()
    suppliers = gate.load_frozen_suppliers(config)
    supplier = next(row for row in suppliers if row["inn"] == INN)
    third = _page(supplier, "https://shop.example/", f"Наш партнер ИНН {INN} поставил товар")
    conflict = _page(supplier, "https://two.example/rekvizity/", f"Реквизиты ИНН {INN} ИНН {OTHER}")
    kpp = _page(supplier, "https://kpp.example/", "КПП 781101001")
    redirected = _page(supplier, "https://old.example/", "Реквизиты ИНН " + INN, final="https://other.example/", changed=True)
    collected = _collected(suppliers, [third, conflict, kpp, redirected])
    judged = gate.judge(suppliers, [], collected["pages"], [], {row["supplier_node_id"]: gate.resolve_identity(row, collected["pages"], config) for row in suppliers}, config)
    by_domain = {row["domain"]: row for row in judged["candidates"] if row["inn"] == INN}
    assert by_domain["shop.example"]["verification_status"] == "REJECTED"
    assert by_domain["shop.example"]["reason"] == "THIRD_PARTY_IDENTIFIER"
    assert by_domain["two.example"]["verification_status"] == "AMBIGUOUS"
    assert by_domain["kpp.example"]["verification_status"] != "VERIFIED"
    assert by_domain["old.example"]["reason"] == "REDIRECT_DOMAIN_CHANGED"


def test_registry_domain_link_needs_the_same_name_on_the_website():
    config = gate.load_config()
    suppliers = gate.load_frozen_suppliers(config)
    supplier = next(row for row in suppliers if row["inn"] == INN)
    number = ogrn13("104785501667")
    registry = _page(supplier, "https://checko.ru/company/1", f"Сайт https://roma.example/ ООО «Ромашка» ИНН {INN} ОГРН {number}")
    site = _page(supplier, "https://roma.example/", "О компании ООО «Ромашка». Каталог.")
    wrong = _page(supplier, "https://other.example/", "О компании ООО «Другая».")
    identities = {row["supplier_node_id"]: gate.resolve_identity(row, [registry], config) for row in suppliers}
    assert identities[supplier["supplier_node_id"]]["identity_status"] == "RESOLVED"
    judged = gate.judge(suppliers, [], [registry, site, wrong], [], identities, config)
    by_domain = {row["domain"]: row for row in judged["candidates"] if row["inn"] == INN}
    assert by_domain["roma.example"]["verification_status"] == "VERIFIED"
    assert by_domain["roma.example"]["verification_method"] == "REGISTRY_DOMAIN_CORROBORATED_BY_SITE_NAME"
    assert "other.example" not in by_domain or by_domain["other.example"]["verification_status"] != "VERIFIED"


def test_registry_boilerplate_is_not_accepted_as_a_person_name():
    config = gate.load_config()
    supplier = {"rank": "2", "supplier_node_id": "node-2", "inn": "780435345748"}
    bad = _page(supplier, "https://lists.example/a", "ИП присвоены ИНН 780435345748 ОГРНИП 320784700124385")
    good = _page(supplier, "https://saby.ru/profile/780435345748", "ИП Ступеньков Михаил Владимирович ИНН 780435345748")
    identity = gate.resolve_identity(supplier, [bad, good], config)
    assert identity["identity_status"] == "RESOLVED"
    assert identity["legal_or_business_name"] == "ИП Ступеньков Михаил Владимирович"
    only_bad = gate.resolve_identity(supplier, [bad], config)
    assert only_bad["legal_or_business_name"] == ""


def test_offline_replay_is_deterministic_and_keeps_all_ten_suppliers():
    config = gate.load_config()
    suppliers = gate.load_frozen_suppliers(config)
    collected = _collected(suppliers, [])
    first = gate.render(suppliers, collected, config, {"api_calls": 58, "verified_official_websites": 0})
    second = gate.render(suppliers, collected, config, {"api_calls": 58, "verified_official_websites": 0})
    assert first == second
    rows = first["supplier_identity_results.csv"].decode().strip().splitlines()
    assert len(rows) == 11
    assert rows[1].split(",")[0] == "1" and rows[-1].split(",")[0] == "10"
    comparison = json_loads(first["comparison.json"].decode())
    assert comparison["gate4"]["api_calls"] == 58
    assert comparison["gate4b"]["suppliers_investigated"] == 10


def json_loads(raw):
    return gate.json.loads(raw)


def _page(supplier, url, text, final="", changed=False):
    final = final or url
    record = {"supplier_node_id": supplier["supplier_node_id"], "inn": supplier["inn"], "rank": supplier["rank"],
              "discovery_channel": "BRAVE_SEARCH", "requested_url": url, "final_url": final, "title": "",
              "retrieval_timestamp_utc": "2026-12-15T00:00:00Z", "http_status": 200,
              "content_sha256": gate.sha256(text.encode()), "text": text, "error": "",
              "redirect_domain_changed": changed}
    record["page_id"] = gate.page_id(record)
    return record


def _collected(suppliers, pages):
    return {"blocked": False, "blocker": "", "api_calls": 0, "http_fetches": len(pages), "errors": [],
            "hits": [], "pages": pages, "seeds": []}
