"""Gate 4 identity and website discovery over the frozen Top 10.

Network collection and offline judgement are separate. Search hits and page text
are untrusted inputs. A missing Brave credential stops live collection; this
module never invents results.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "backend"))
from app.enrichment.discovery import BraveSearchApi, classify_host  # noqa: E402
from app.enrichment.providers import (  # noqa: E402
    FALLBACK_CONTACT_PATHS, _INN_LABEL, _LEGAL_FORMS, _QUOTES, _WARNING, _WS, _fold, _self_identified,
    contact_links, html_to_text,
)
from app.shared.normalize import normalize_inn  # noqa: E402

TASK2 = Path(__file__).resolve().parents[1]
TOP10_CSV = TASK2 / "data" / "top10" / "top10_suppliers.csv"
TOP10_MANIFEST = TASK2 / "data" / "top10" / "top10_manifest.json"
GRAPH_MANIFEST = ROOT / "coursework" / "supplier_radar_kg" / "task1" / "graph" / "graph_manifest.json"
CONFIG_PATH = TASK2 / "config" / "discovery.yaml"
WEB = TASK2 / "data" / "web"
BLOCKER = "BRAVE_SEARCH_API_KEY is not set. Live search and page retrieval were not run."
CANDIDATE_COLUMNS = [
    "rank", "supplier_node_id", "inn", "search_query", "search_position", "result_url", "result_title",
    "candidate_url", "final_url", "host_class", "legal_or_business_name", "retrieval_timestamp_utc",
    "http_status", "identity_method", "evidence_passage", "evidence_url", "content_sha256",
    "verification_status", "reason",
]
SUPPLIER_COLUMNS = [
    "rank", "supplier_node_id", "inn", "entity_type", "legal_or_business_name", "name_source_url",
    "candidate_websites", "verified_website", "evidence_passage", "evidence_url", "verification_method",
    "outcome", "unresolved_reason",
]
_QUOTED_NAME = re.compile(
    r"(общество с ограниченной ответственностью|акционерное общество|публичное акционерное общество|"
    r"индивидуальный предприниматель|ооо|ао|пао|зао|оао|ип)\s+[\"«]([^\"»]{2,160})[\"»]", re.I)
_IP_NAME = re.compile(
    r"(?:индивидуальный предприниматель|ип)\s+([А-ЯЁ][а-яё-]{2,}(?:\s+[А-ЯЁ][а-яё-]{2,}){1,2})", re.I)
_CAPS_NAME = re.compile(r"([А-ЯЁ]{3,}(?:\s+[А-ЯЁ]{3,}){1,2})")
_EXTRA_HOSTS: dict[str, tuple[str, ...]] = {}


class DiscoveryError(ValueError):
    """Frozen inputs or cached evidence cannot support this gate."""


def require(condition, message):
    if not condition:
        raise DiscoveryError(message)


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load_config(path=CONFIG_PATH) -> dict:
    import yaml
    config = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    require(config.get("gate") == 4 and config.get("sample_size") == 10, "Unexpected discovery configuration")
    return config


def load_frozen_suppliers(config, csv_path=TOP10_CSV, manifest_path=TOP10_MANIFEST, graph_manifest=GRAPH_MANIFEST):
    """Return the ten frozen suppliers in rank order after checking the Gate 3 trust anchors."""
    csv_raw, manifest_raw, graph_raw = Path(csv_path).read_bytes(), Path(manifest_path).read_bytes(), Path(graph_manifest).read_bytes()
    frozen = config["frozen"]
    require(sha256(csv_raw) == frozen["csv_sha256"], "Frozen Top 10 CSV hash differs from Gate 3")
    require(sha256(manifest_raw) == frozen["manifest_sha256"], "Frozen Gate 3 manifest hash differs")
    require(sha256(graph_raw) == frozen["graph_manifest_sha256"], "Task 1 graph manifest hash differs")
    graph = json.loads(graph_raw)
    require(graph.get("graph_sha256") == frozen["graph_sha256"], "Task 1 graph content hash differs")
    require(graph.get("selected_prefix") == "26.20", "Task 1 graph is not the frozen 26.20 subset")
    manifest = json.loads(manifest_raw)
    rows = list(csv.DictReader(io.StringIO(csv_raw.decode("utf-8"), newline="")))
    require(len(rows) == 10, "The frozen sample is not exactly ten suppliers")
    selected = manifest["selected_suppliers"]
    require([row["rank"] for row in rows] == [str(i) for i in range(1, 11)], "Frozen ranks are not 1..10 in order")
    for row, item in zip(rows, selected):
        require(row["supplier_node_id"] == item["supplier_node_id"], "Frozen supplier node ID changed")
        require(row["inn"] == item["inn"] and row["inn"].isdigit(), "Frozen INN changed")
        parsed = normalize_inn(row["inn"])
        require(parsed.inn == row["inn"] and not parsed.flags, f"Frozen INN fails the canonical checksum: {row['inn']}")
        require(int(row["rank"]) == item["rank"], "Frozen rank does not match the manifest")
    return rows


def inn_queries(inn: str, config) -> list[str]:
    require(isinstance(inn, str) and inn.isdigit(), "Search queries require the preserved INN string")
    return [template.format(inn=inn) for template in config["queries"]["inn"]]


def name_queries(inn: str, name: str, config) -> list[str]:
    cleaned = " ".join(name.split())
    require(cleaned != "", "A name query needs a non-empty public business name")
    return [template.format(inn=inn, name=cleaned) for template in config["queries"]["name"]]


def normalize_legal_name(value: str) -> str:
    """Fold a Russian legal or entrepreneur name the same way Supplier 360 removes the legal form."""
    if not isinstance(value, str):
        return ""
    core = _WS.sub(" ", _QUOTES.sub(" ", _LEGAL_FORMS.sub("", _fold(value)))).strip(" -")
    return core


def name_on_page(name: str, text: str) -> bool:
    core = normalize_legal_name(name)
    if len(core) < 3 or not text:
        return False
    plain = _WS.sub(" ", _QUOTES.sub(" ", _fold(text)))
    return re.search(rf"(?<![\w-]){re.escape(core)}(?![\w])", plain) is not None


def configure_hosts(config) -> None:
    """Add Gate 4 host classes without changing the production classifier."""
    global _EXTRA_HOSTS
    _EXTRA_HOSTS = {key: tuple(value) for key, value in (config.get("extra_hosts") or {}).items()}


def exact_inn_in_text(text: str, inn: str) -> bool:
    found, warned_only = _self_identified(inn, [text or ""])
    return found and not warned_only


def _clean_name(name: str) -> str:
    name = _WS.sub(" ", name).strip(" ,.-")
    if not name or "@" in name or re.search(r"\d{6,}", name) or len(name) > 200:
        return ""
    return name


def extract_legal_name(text: str, inn: str) -> str | None:
    """Public business name nearest an exact INN. A neighboring company's name is not used."""
    if not text or not exact_inn_in_text(text, inn):
        return None
    best = ""
    best_distance = 10**9
    for match in re.finditer(rf"(?<!\d){re.escape(inn)}(?!\d)", text):
        start, end = max(0, match.start() - 180), min(len(text), match.end() + 80)
        window = text[start:end]
        if _WARNING.search(window):
            continue
        nearby = set(re.findall(r"(?<!\d)(?:\d{10}|\d{12})(?!\d)", window)) - {inn}
        if len(nearby) >= 2:
            continue
        options = []
        for found in _QUOTED_NAME.finditer(window):
            options.append((abs(start + found.start() - match.start()), f"{found.group(1)} «{found.group(2).strip()}»", found.start(), found.end()))
        for found in _IP_NAME.finditer(window):
            options.append((abs(start + found.start() - match.start()), f"ИП {found.group(1)}", found.start(), found.end()))
        if not options:
            for found in _CAPS_NAME.finditer(window):
                words = found.group(1).split()
                if not words[-1].endswith(("ОВИЧ", "ЕВИЧ", "ЬИЧ", "ОВНА", "ЕВНА", "ИЧНА")):
                    continue
                options.append((abs(start + found.start() - match.start()), f"ИП {found.group(1).title()}", found.start(), found.end()))
        for distance, name, rel_start, rel_end in options:
            name_at, number_at = start + rel_start, match.start()
            between = text[min(name_at + (rel_end - rel_start), number_at):max(name_at, number_at)]
            if re.search(r"(?<!\d)\d{10,12}(?!\d)", between):
                continue
            cleaned = _clean_name(name)
            if cleaned and distance < best_distance:
                best, best_distance = cleaned, distance
    return best or None


def passage_around(text: str, inn: str, limit: int = 280) -> str:
    if not text:
        return ""
    match = re.search(rf"(?<!\d){re.escape(inn)}(?!\d)", text)
    if not match:
        return ""
    start, end = max(0, match.start() - 120), min(len(text), match.end() + 120)
    passage = _WS.sub(" ", text[start:end]).strip()
    return passage[:limit]


def scrub(text: str, secret: str | None) -> str:
    if not text:
        return ""
    if secret:
        text = text.replace(secret, "[REDACTED]")
    return text[:500]


def _host_class(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    for cls, hosts in _EXTRA_HOSTS.items():
        if any(host == item or host.endswith("." + item) for item in hosts):
            return cls
    return classify_host(host) or ""


def judge_page(inn: str, text: str, *, host_class: str = "", http_status=None, error: str = "",
               snippet_only: bool = False, registry_name: str = "", registry_ogrn: str = "", registry_kpp: str = "") -> dict:
    """Candidate state from visible page text. Snippets and names alone cannot verify a website."""
    text = text or ""
    if snippet_only:
        if host_class:
            return {"verification_status": "REJECTED", "identity_method": "", "reason": f"NOT_AN_OFFICIAL_WEBSITE:{host_class}",
                    "evidence_passage": "", "legal_or_business_name": ""}
        status = "CANDIDATE" if exact_inn_in_text(text, inn) or not _INN_LABEL.search(text) else "REJECTED"
        reason = "SNIPPET_WITHOUT_PAGE_EVIDENCE" if status == "CANDIDATE" else "SNIPPET_CONFLICTING_INN"
        if _INN_LABEL.search(text) and not exact_inn_in_text(text, inn):
            status, reason = "REJECTED", "SNIPPET_CONFLICTING_INN"
        return {"verification_status": status, "identity_method": "", "reason": reason,
                "evidence_passage": passage_around(text, inn), "legal_or_business_name": ""}
    if error or (http_status is not None and int(http_status) >= 400):
        reason = "RATE_LIMITED" if http_status in (429, 503) or "429" in error or "503" in error else "HTTP_ERROR"
        if error.startswith("robots"):
            reason = "ROBOTS_DISALLOW"
        return {"verification_status": "CANDIDATE", "identity_method": "", "reason": reason,
                "evidence_passage": "", "legal_or_business_name": ""}
    self_ok, warning_only = _self_identified(inn, [text])
    others = {match.group(1) for match in _INN_LABEL.finditer(text)} - {inn}
    name = extract_legal_name(text, inn) if self_ok else ""
    passage = passage_around(text, inn)
    if host_class:
        if self_ok:
            return {"verification_status": "REJECTED", "identity_method": "EXACT_INN_ON_REGISTRY_OR_DIRECTORY",
                    "reason": f"NOT_AN_OFFICIAL_WEBSITE:{host_class}", "evidence_passage": passage,
                    "legal_or_business_name": name}
        return {"verification_status": "REJECTED", "identity_method": "", "reason": f"NOT_AN_OFFICIAL_WEBSITE:{host_class}",
                "evidence_passage": passage, "legal_or_business_name": ""}
    if len(others) >= 3:
        return {"verification_status": "REJECTED", "identity_method": "", "reason": "DIRECTORY_LIKE",
                "evidence_passage": passage, "legal_or_business_name": ""}
    if warning_only and not self_ok:
        return {"verification_status": "REJECTED", "identity_method": "", "reason": "INN_ONLY_IN_WARNING",
                "evidence_passage": passage, "legal_or_business_name": ""}
    if self_ok and others:
        return {"verification_status": "AMBIGUOUS", "identity_method": "EXACT_INN", "reason": "CONFLICTING_INN_ON_PAGE",
                "evidence_passage": passage, "legal_or_business_name": name}
    if self_ok:
        return {"verification_status": "VERIFIED", "identity_method": "EXACT_INN", "reason": "",
                "evidence_passage": passage, "legal_or_business_name": name}
    if others:
        return {"verification_status": "REJECTED", "identity_method": "", "reason": "CONFLICTING_INN",
                "evidence_passage": "", "legal_or_business_name": ""}
    linked_ogrn = bool(registry_ogrn) and bool(re.search(rf"(?<!\d){re.escape(registry_ogrn)}(?!\d)", text))
    linked_kpp = bool(registry_kpp) and bool(re.search(rf"(?<![\dA-Z]){re.escape(registry_kpp)}(?![\dA-Z])", text))
    same_name = name_on_page(registry_name, text)
    if same_name and (linked_ogrn or linked_kpp):
        method = "REGISTRY_LINKED_OGRN" if linked_ogrn else "REGISTRY_LINKED_KPP"
        return {"verification_status": "VERIFIED", "identity_method": method, "reason": "",
                "evidence_passage": passage_around(text, registry_ogrn or registry_kpp),
                "legal_or_business_name": registry_name}
    if same_name:
        return {"verification_status": "CANDIDATE", "identity_method": "", "reason": "NAME_WITHOUT_INN",
                "evidence_passage": "", "legal_or_business_name": ""}
    registry_core = normalize_legal_name(registry_name)
    page_folded = _fold(text)
    if registry_core and any(re.search(rf"(?<![\w-]){re.escape(part)}(?![\w])", page_folded)
                             for part in registry_core.split() if len(part) >= 5) and not same_name:
        return {"verification_status": "REJECTED", "identity_method": "", "reason": "SIMILAR_NAME_ONLY",
                "evidence_passage": "", "legal_or_business_name": ""}
    return {"verification_status": "REJECTED", "identity_method": "", "reason": "MISSING_IDENTITY",
            "evidence_passage": "", "legal_or_business_name": ""}


def brave_url(query: str, config) -> str:
    brave = config["brave"]
    params = {"q": query, "count": brave["count"], "country": brave["country"], "search_lang": brave["search_lang"]}
    return f"{BraveSearchApi.URL}?{urlencode(params)}"


def parse_search_payload(payload: dict, query: str) -> list[dict]:
    """Reuse the production Brave parser. Titles and snippets stay untrusted text."""
    hits = []
    for hit in BraveSearchApi.parse(payload, query):
        hits.append({"query": query, "position": hit.rank, "url": hit.url, "title": hit.title, "snippet": hit.snippet,
                     "provider": hit.provider})
    return hits


def blocked_collection() -> dict:
    return {"blocked": True, "blocker": BLOCKER, "api_calls": 0, "http_fetches": 0, "errors": []}


def render_blocked(suppliers, config=None) -> dict[str, bytes]:
    """Honest Gate 4 outputs when live discovery cannot start. No invented URLs or page text."""
    identity = io.StringIO(newline="")
    writer = csv.DictWriter(identity, fieldnames=SUPPLIER_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in suppliers:
        writer.writerow({
            "rank": row["rank"], "supplier_node_id": row["supplier_node_id"], "inn": row["inn"],
            "entity_type": row["entity_type"], "legal_or_business_name": "", "name_source_url": "",
            "candidate_websites": "", "verified_website": "", "evidence_passage": "", "evidence_url": "",
            "verification_method": "", "outcome": "UNRESOLVED",
            "unresolved_reason": "LIVE_DISCOVERY_BLOCKED_NO_API_KEY",
        })
    candidates = io.StringIO(newline="")
    csv.DictWriter(candidates, fieldnames=CANDIDATE_COLUMNS, lineterminator="\n").writeheader()
    manifest = {
        "gate": 4, "category": "26.20", "live_discovery": "blocked", "blocker": BLOCKER,
        "api_calls": 0, "http_fetches": 0, "suppliers_investigated": 10,
        "candidate_websites_discovered": 0, "verified_supplier_identities": 0,
        "verified_official_websites": 0, "ambiguous_candidates": 0, "rejected_candidates": 0,
        "unresolved_suppliers": 10, "search_result_count": 0,
        "frozen_csv_sha256": (config or {}).get("frozen", {}).get("csv_sha256", ""),
        "frozen_manifest_sha256": (config or {}).get("frozen", {}).get("manifest_sha256", ""),
        "source_graph_sha256": (config or {}).get("frozen", {}).get("graph_sha256", ""),
        "source_graph_manifest_sha256": (config or {}).get("frozen", {}).get("graph_manifest_sha256", ""),
        "source_commit": (config or {}).get("frozen", {}).get("source_commit", ""),
        "reused_components": [
            "app.enrichment.discovery.BraveSearchApi.parse",
            "app.enrichment.discovery.classify_host",
            "app.enrichment.providers.HttpFetcher",
            "app.enrichment.providers._self_identified",
            "app.shared.normalize.normalize_inn",
        ],
        "reproducibility": {
            "network_collection": "not run",
            "synthetic_results": False,
            "offline_judgement": "Deterministic given cached search hits and page snapshots.",
            "credentials": "BRAVE_SEARCH_API_KEY is read from the environment and is not written to outputs.",
        },
        "known_limitations": [
            "No official website can be verified until live Brave search and page retrieval have run.",
            "Checksum-valid INNs in the frozen sample are not by themselves business-identity verification.",
            "Registry and directory pages cannot become the verified company website.",
            "Q4 and Q5 are not answered in this gate.",
        ],
    }
    # The frozen hash is filled by the caller when the file is the committed sample; tests may pass suppliers only.
    return {
        "supplier_identity_results.csv": identity.getvalue().encode("utf-8"),
        "candidate_websites.csv": candidates.getvalue().encode("utf-8"),
        "search_results.jsonl": b"",
        "identity_evidence.jsonl": b"",
        "discovery_manifest.json": (json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"),
        "collection.json": (json.dumps(blocked_collection(), indent=2, sort_keys=True) + "\n").encode("utf-8"),
        "snapshots/pages.jsonl": b"",
    }


def write_bundle(directory: Path, files: dict[str, bytes]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "snapshots").mkdir(exist_ok=True)
    keep = directory / "snapshots" / ".gitkeep"
    if not keep.exists():
        keep.write_text("", encoding="utf-8")
    for name, payload in files.items():
        target = directory / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)


def summarize(candidates: list[dict], suppliers: list[dict]) -> dict:
    official = [row for row in candidates if not row.get("host_class") and row["verification_status"] in {"CANDIDATE", "AMBIGUOUS", "VERIFIED"}]
    return {
        "suppliers_investigated": len(suppliers),
        "candidate_websites_discovered": len({row["candidate_url"] for row in official}),
        "verified_supplier_identities": sum(1 for row in suppliers if row.get("legal_or_business_name")),
        "verified_official_websites": sum(1 for row in suppliers if row["outcome"] == "VERIFIED_WEBSITE"),
        "ambiguous_candidates": sum(1 for row in candidates if row["verification_status"] == "AMBIGUOUS"),
        "rejected_candidates": sum(1 for row in candidates if row["verification_status"] == "REJECTED"),
        "unresolved_suppliers": sum(1 for row in suppliers if row["outcome"] == "UNRESOLVED"),
    }


_OGRN = re.compile(r"ОГРН(?:ИП)?\D{0,12}(\d{13}|\d{15})")
_KPP = re.compile(r"КПП\D{0,8}(\d{9})")


def registry_identifiers(text: str, inn: str) -> dict:
    """OGRN/KPP printed beside an exact INN. They can link a later page; they are not a website."""
    if not exact_inn_in_text(text, inn):
        return {"legal_or_business_name": "", "ogrn": "", "kpp": ""}
    return {"legal_or_business_name": extract_legal_name(text, inn) or "",
            "ogrn": (_OGRN.search(text).group(1) if _OGRN.search(text) else ""),
            "kpp": (_KPP.search(text).group(1) if _KPP.search(text) else "")}


def fetch_page(fetcher, url: str, secret: str = "") -> dict:
    try:
        final, body = fetcher.get(url, robots=True)
    except Exception as exc:
        message = scrub(str(exc), secret)
        status = 429 if "429" in message else 503 if "503" in message else 0
        error = "robots.txt disallows" if "robots" in message.lower() else message or type(exc).__name__
        return {"requested_url": url, "final_url": url, "http_status": status, "text": "", "error": error,
                "content_sha256": "", "retrieval_timestamp_utc": ""}
    text = html_to_text(body)
    raw = text.encode("utf-8")
    return {"requested_url": url, "final_url": str(final), "http_status": 200, "text": text, "html": body, "error": "",
            "content_sha256": sha256(raw), "retrieval_timestamp_utc": ""}


def _stamp(page: dict, when: str) -> dict:
    page = dict(page)
    page["retrieval_timestamp_utc"] = page.get("retrieval_timestamp_utc") or when
    return page


def collect(config, suppliers, env, fetcher, clock) -> tuple[list[dict], list[dict], dict]:
    """Live Brave collection. Returns immediately, with no hits, when the credential is absent."""
    configure_hosts(config)
    secret = env.get(config["brave"]["env_var"]) or ""
    if not secret:
        return [], [], blocked_collection()
    hits, errors = [], []
    calls = fetches = 0
    budget = int(config["brave"]["max_queries"])

    def run_query(supplier, query):
        nonlocal calls
        if calls >= budget:
            if not errors or errors[-1] != "QUERY_BUDGET_EXHAUSTED":
                errors.append("QUERY_BUDGET_EXHAUSTED")
            return []
        calls += 1
        print(f"search {calls} inn={supplier['inn']} query={query}", file=sys.stderr, flush=True)
        try:
            payload = fetcher.request_json(brave_url(query, config),
                                            {"Accept": "application/json", "X-Subscription-Token": secret})
            parsed = parse_search_payload(payload, query)
        except Exception as exc:
            errors.append(scrub(f"{supplier['inn']}: {type(exc).__name__}: {exc}", secret))
            return []
        stamp = clock()
        for item in parsed:
            item.update({"rank": str(supplier["rank"]), "supplier_node_id": supplier["supplier_node_id"],
                         "inn": supplier["inn"], "retrieved_at": stamp})
            hits.append(item)
        return parsed

    for supplier in suppliers:
        hinted = ""
        for query in inn_queries(supplier["inn"], config):
            for item in run_query(supplier, query):
                blob = f"{item['title']} {item['snippet']}"
                if not hinted and _host_class(item["url"]) and exact_inn_in_text(blob, supplier["inn"]):
                    hinted = extract_legal_name(blob, supplier["inn"]) or ""
            if errors and errors[-1] == "QUERY_BUDGET_EXHAUSTED":
                break
        if hinted:
            for query in name_queries(supplier["inn"], hinted, config):
                run_query(supplier, query)
    pages = []
    chosen = _pages_to_fetch(hits, config)
    when = clock()
    extra = int(config["fetch"]["extra_pages"])
    for url in chosen:
        page, used = _fetch_site(fetcher, url, secret, when, extra)
        fetches += used
        pages.append(page)
    return hits, pages, {"blocked": False, "blocker": "", "api_calls": calls, "http_fetches": fetches, "errors": errors}


def _fetch_site(fetcher, url, secret, when, extra: int) -> tuple[dict, int]:
    """Result page plus a bounded set of same-host requisites, contact and about links."""
    from urllib.parse import urljoin
    print(f"fetch {url}", file=sys.stderr, flush=True)
    page = _stamp(fetch_page(fetcher, url, secret), when)
    html = page.pop("html", "")
    used = 1
    if not page["text"] or page["error"]:
        return page, used
    links = contact_links(page["final_url"], html, extra) or [urljoin(page["final_url"], path) for path in FALLBACK_CONTACT_PATHS[:extra]]
    chunks = [page["text"]]
    for link in links:
        nxt = fetch_page(fetcher, link, secret)
        used += 1
        nxt.pop("html", None)
        if nxt["text"] and _host_class(nxt["final_url"]) == _host_class(page["final_url"]):
            chunks.append(nxt["text"])
    page["text"] = "\n".join(chunks)
    page["content_sha256"] = sha256(page["text"].encode("utf-8"))
    page["retrieval_timestamp_utc"] = when
    return page, used


def _pages_to_fetch(hits: list[dict], config) -> list[str]:
    fetch = config["fetch"]
    chosen, seen = [], set()
    by_supplier: dict[str, list[dict]] = {}
    for hit in hits:
        by_supplier.setdefault(hit["supplier_node_id"], []).append(hit)
    for group in by_supplier.values():
        official = [hit for hit in group if not _host_class(hit["url"])]
        official.sort(key=lambda hit: (exact_inn_in_text(f"{hit['title']} {hit['snippet']}", hit["inn"]) is False, hit["position"], hit["url"]))
        registries = [hit for hit in group if _host_class(hit["url"]) and exact_inn_in_text(f"{hit['title']} {hit['snippet']}", hit["inn"])]
        registries.sort(key=lambda hit: (hit["position"], hit["url"]))
        for hit in official[:int(fetch["max_official_candidates_per_supplier"])] + registries[:int(fetch["max_registry_pages_per_supplier"])]:
            if hit["url"] not in seen:
                seen.add(hit["url"])
                chosen.append(hit["url"])
    return chosen


def judge_records(suppliers, hits, pages) -> tuple[list[dict], list[dict], list[dict]]:
    """Offline, deterministic judgement. Page text overrides a search snippet."""
    by_url = {page["requested_url"]: page for page in pages}
    registry: dict[str, dict] = {}
    prepared = []
    for hit in hits:
        page = by_url.get(hit["url"])
        final = (page or {}).get("final_url") or hit["url"]
        host_class = _host_class(final)
        visible = (page or {}).get("text") or ""
        if page and host_class and exact_inn_in_text(visible, hit["inn"]):
            found = registry_identifiers(visible, hit["inn"])
            current = registry.setdefault(hit["supplier_node_id"], {"legal_or_business_name": "", "ogrn": "", "kpp": "", "url": final})
            for key in ("legal_or_business_name", "ogrn", "kpp"):
                if found[key] and not current[key]:
                    current[key] = found[key]
                    current["url"] = final
        prepared.append((hit, page, final, host_class))
    candidates = []
    for hit, page, final, host_class in prepared:
        link = registry.get(hit["supplier_node_id"], {})
        if page:
            judged = judge_page(hit["inn"], page.get("text") or "", host_class=host_class,
                                http_status=page.get("http_status"), error=page.get("error") or "",
                                registry_name=link.get("legal_or_business_name", ""),
                                registry_ogrn=link.get("ogrn", ""), registry_kpp=link.get("kpp", ""))
            status, digest, stamp = page.get("http_status", ""), page.get("content_sha256", ""), page.get("retrieval_timestamp_utc", "")
            evidence_url = final if judged["evidence_passage"] else ""
        else:
            judged = judge_page(hit["inn"], f"{hit.get('title', '')} {hit.get('snippet', '')}", host_class=_host_class(hit["url"]),
                                snippet_only=True)
            status, digest, stamp, evidence_url = "", "", hit.get("retrieved_at", ""), ""
            host_class = _host_class(hit["url"])
        candidates.append({
            "rank": str(hit["rank"]), "supplier_node_id": hit["supplier_node_id"], "inn": hit["inn"],
            "search_query": hit.get("query", ""), "search_position": hit.get("position", ""),
            "result_url": hit["url"], "result_title": hit.get("title", ""), "candidate_url": hit["url"],
            "final_url": final, "host_class": host_class, "legal_or_business_name": judged["legal_or_business_name"],
            "retrieval_timestamp_utc": stamp, "http_status": status, "identity_method": judged["identity_method"],
            "evidence_passage": judged["evidence_passage"], "evidence_url": evidence_url, "content_sha256": digest,
            "verification_status": judged["verification_status"], "reason": judged["reason"],
        })
    candidates.sort(key=lambda row: (int(row["rank"]), str(row["search_query"]), int(row["search_position"] or 0), row["candidate_url"]))
    identity_rows, evidence = [], []
    for supplier in suppliers:
        own = [row for row in candidates if row["supplier_node_id"] == supplier["supplier_node_id"]]
        verified = [row for row in own if row["verification_status"] == "VERIFIED" and not row["host_class"]]
        possible = [row for row in own if row["verification_status"] in {"CANDIDATE", "AMBIGUOUS", "VERIFIED"} and not row["host_class"]]
        named_site = next((row for row in verified if row["legal_or_business_name"]), None)
        named_registry = next((row for row in own if row["host_class"] and row["legal_or_business_name"]), None)
        named = named_site or named_registry
        shown = verified[0] if verified else named
        outcome = "VERIFIED_WEBSITE" if verified else "UNRESOLVED"
        reason = "" if verified else ("NO_VERIFIED_OFFICIAL_WEBSITE" if own else "NO_SEARCH_RESULTS")
        identity_rows.append({
            "rank": supplier["rank"], "supplier_node_id": supplier["supplier_node_id"], "inn": supplier["inn"],
            "entity_type": supplier.get("entity_type", ""),
            "legal_or_business_name": named["legal_or_business_name"] if named else "",
            "name_source_url": (named["evidence_url"] or named["final_url"]) if named else "",
            "candidate_websites": " | ".join(dict.fromkeys(row["final_url"] for row in possible)),
            "verified_website": " | ".join(dict.fromkeys(row["final_url"] for row in verified)),
            "evidence_passage": shown["evidence_passage"] if shown else "",
            "evidence_url": shown["evidence_url"] if shown else "",
            "verification_method": shown["identity_method"] if shown else "",
            "outcome": outcome, "unresolved_reason": reason,
        })
        if shown and shown["evidence_passage"]:
            evidence.append({"rank": supplier["rank"], "supplier_node_id": supplier["supplier_node_id"], "inn": supplier["inn"],
                             "source_url": shown["evidence_url"], "content_sha256": shown["content_sha256"],
                             "verification_status": shown["verification_status"], "identity_method": shown["identity_method"],
                             "passage": shown["evidence_passage"], "reason": shown["reason"]})
    return candidates, identity_rows, evidence


def render_judgement(suppliers, hits, pages, collection, config) -> dict[str, bytes]:
    configure_hosts(config)
    if collection.get("blocked"):
        return render_blocked(suppliers, config)
    candidates, identity_rows, evidence = judge_records(suppliers, hits, pages)
    counts = summarize(candidates, identity_rows)
    candidate_buf, identity_buf = io.StringIO(newline=""), io.StringIO(newline="")
    candidate_writer = csv.DictWriter(candidate_buf, fieldnames=CANDIDATE_COLUMNS, lineterminator="\n", extrasaction="ignore")
    identity_writer = csv.DictWriter(identity_buf, fieldnames=SUPPLIER_COLUMNS, lineterminator="\n", extrasaction="ignore")
    candidate_writer.writeheader()
    identity_writer.writeheader()
    candidate_writer.writerows(candidates)
    identity_writer.writerows(identity_rows)
    search = "".join(canonical_json({key: hit[key] for key in ("rank", "supplier_node_id", "inn", "query", "position", "url", "title", "snippet", "provider", "retrieved_at")}) + "\n" for hit in hits)
    evidence_raw = "".join(canonical_json(item) + "\n" for item in evidence)
    frozen = config["frozen"]
    manifest = {"gate": 4, "category": "26.20", "live_discovery": "completed", "blocker": "",
                "api_calls": collection["api_calls"], "http_fetches": collection["http_fetches"],
                "collection_errors": collection.get("errors", []), "search_result_count": len(hits),
                **counts, "frozen_csv_sha256": frozen["csv_sha256"], "frozen_manifest_sha256": frozen["manifest_sha256"],
                "source_graph_sha256": frozen["graph_sha256"], "source_graph_manifest_sha256": frozen["graph_manifest_sha256"],
                "source_commit": frozen["source_commit"], "synthetic_results": False}
    files = {"supplier_identity_results.csv": identity_buf.getvalue().encode("utf-8"),
             "candidate_websites.csv": candidate_buf.getvalue().encode("utf-8"),
             "search_results.jsonl": search.encode("utf-8"),
             "identity_evidence.jsonl": evidence_raw.encode("utf-8"),
             "discovery_manifest.json": (json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"),
             "collection.json": (json.dumps({key: value for key, value in collection.items() if key != "secret"}, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")}
    lines = []
    for page in pages:
        record = {key: page.get(key, "") for key in ("requested_url", "final_url", "http_status", "error", "content_sha256", "retrieval_timestamp_utc", "text")}
        lines.append(canonical_json(record) + "\n")
        if record["content_sha256"] and record["text"]:
            files[f"snapshots/{record['content_sha256']}.txt"] = record["text"].encode("utf-8")
    files["snapshots/pages.jsonl"] = "".join(lines).encode("utf-8")
    return files
