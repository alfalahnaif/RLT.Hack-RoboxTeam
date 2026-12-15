"""Gate 4B identity resolution and website recovery.

Live search and offline judgement are separate. Review seeds are fetched leads,
not accepted identities. A missing credential does not invent evidence and does
not replace a completed collection.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlencode, urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.enrichment.discovery import BraveSearchApi, classify_host  # noqa: E402
from app.enrichment.providers import (  # noqa: E402
    _INN_LABEL, _WARNING, _WS, contact_links, html_to_text, host_of, registrable_domain,
)
from discovery_lib import (  # noqa: E402
    exact_inn_in_text, extract_legal_name, load_frozen_suppliers, name_on_page, normalize_legal_name, scrub, sha256,
)

TASK2 = Path(__file__).resolve().parents[1]
CONFIG_PATH = TASK2 / "config" / "discovery_v2.yaml"
WEB = TASK2 / "data" / "web_v2"
GATE4_MANIFEST = TASK2 / "data" / "web" / "discovery_manifest.json"
BLOCKER = "BRAVE_SEARCH_API_KEY is not set. Live search and page retrieval were not run."
SEED_CHANNEL = "INDEPENDENT_REVIEW_SEED"
BRAVE_CHANNEL = "BRAVE_SEARCH"
REGISTRY_CHANNEL = "REGISTRY_EXPLICIT_LINK"

LEGAL_COLUMNS = [
    "rank", "supplier_node_id", "inn", "identity_status", "legal_or_business_name", "ogrn", "ogrn_kind",
    "kpp", "explicit_websites", "source_urls", "evidence_passage",
]
CANDIDATE_COLUMNS = [
    "rank", "supplier_node_id", "inn", "domain", "requested_url", "final_url", "discovery_channels",
    "verification_status", "verification_method", "evidence_passage", "evidence_url", "reason",
]
SUPPLIER_COLUMNS = [
    "rank", "inn", "supplier_node_id", "distinct_relevant_lot_count", "legal_or_business_name",
    "candidate_domains", "verified_website", "identity_evidence", "evidence_urls", "verification_method",
    "outcome", "unresolved_reason",
]
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_OGRN_NUMBER = re.compile(r"(?<!\d)(\d{15}|\d{13})(?!\d)")
_KPP = re.compile(r"КПП\D{0,8}(\d{9})(?!\d)")
_URL = re.compile(r"https?://[^\s<>\"']+", re.I)
_BARE_DOMAIN = re.compile(r"(?<![\w./-])((?:[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?\.)+[a-z]{2,})(?![\w.-])", re.I)
_OPERATOR = re.compile(r"реквизит|огрн|общество с ограниченной|индивидуальный предприниматель|\bооо\b|\bип\b", re.I)
_THIRD_PARTY = re.compile(r"партн[её]р|клиент|заказчик|покупател|изготовител|производител(?!ь)", re.I)
_SITE_LABEL = re.compile(r"сайт|website|web-site|www\.", re.I)
_BAD_NAME = re.compile(r"присвоен|аккредитац|дата начала|реквизит|организац", re.I)
_PATRONYMIC = re.compile(r"(?:ович|евич|ьич|овна|евна|ична)$", re.I)


class DiscoveryError(ValueError):
    """Frozen inputs or cached evidence cannot support this gate."""


def require(condition, message):
    if not condition:
        raise DiscoveryError(message)


def canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load_config(path=CONFIG_PATH) -> dict:
    import yaml
    config = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    require(str(config.get("gate")) == "4b" and config.get("sample_size") == 10, "Unexpected Gate 4B configuration")
    require(all("{inn}" not in item for item in config["queries"]["name"]), "Name queries must not require an INN")
    return config


def host_class(url: str, config) -> str:
    host = host_of(url or "")
    for cls, hosts in (config.get("extra_hosts") or {}).items():
        if any(host == item or host.endswith("." + item) for item in hosts):
            return cls
    return classify_host(host) or ""


def ogrn_checksum_ok(number: str) -> bool:
    """13-digit OGRN or 15-digit OGRNIP. A 13-digit prefix of an OGRNIP is not an OGRN."""
    if not isinstance(number, str) or not number.isdigit():
        return False
    if len(number) == 13:
        return int(number[:-1]) % 11 % 10 == int(number[-1])
    if len(number) == 15:
        return int(number[:-1]) % 13 % 10 == int(number[-1])
    return False


def ogrn_kind(number: str) -> str:
    if len(number) == 15 and ogrn_checksum_ok(number):
        return "OGRNIP"
    if len(number) == 13 and ogrn_checksum_ok(number):
        return "OGRN"
    return ""


def normalize_url(url: str) -> str:
    parts = urlsplit((url or "").strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    if not host:
        return ""
    path = parts.path.rstrip("/") or "/"
    scheme = parts.scheme or "https"
    return f"{scheme}://{host}{path}"


def domain_of(url: str) -> str:
    host = host_of(url or "")
    return registrable_domain(host) if host else ""


def name_variants(name: str) -> list[str]:
    display = " ".join((name or "").split())
    if not display:
        return []
    core = normalize_legal_name(display)
    variants = [display]
    if core and core not in {display, display.casefold()}:
        variants.append(core)
    return variants


def identity_queries(inn: str, config) -> list[str]:
    require(isinstance(inn, str) and inn.isdigit(), "Identity queries require the preserved INN string")
    return [template.format(inn=inn) for template in config["queries"]["identity"]]


def name_queries(name: str, config) -> list[str]:
    """Website queries for a name already read from a fetched record. The INN is not part of the query."""
    found = []
    for template in config["queries"]["name"]:
        for variant in name_variants(name):
            query = template.format(name=variant)
            if query not in found:
                found.append(query)
    return found[:int(config["queries"].get("name_limit", 8))]


def plan_name_queries(identity: dict, config) -> list[str]:
    if identity.get("identity_status") != "RESOLVED" or not identity.get("legal_or_business_name"):
        return []
    return name_queries(identity["legal_or_business_name"], config)


def _windows(text: str, inn: str):
    for match in re.finditer(rf"(?<!\d){re.escape(inn)}(?!\d)", text or ""):
        start, end = max(0, match.start() - 220), min(len(text), match.end() + 160)
        window = text[start:end]
        if _WARNING.search(window):
            continue
        yield match, window


def _isolated(window: str, inn: str) -> bool:
    others = set(re.findall(r"(?<!\d)(?:\d{10}|\d{12})(?!\d)", window)) - {inn}
    return len(others) < 2


def extract_ogrn(text: str, inn: str) -> str:
    """OGRN or OGRNIP in the same isolated window as the exact INN, with a valid checksum."""
    found = []
    for _match, window in _windows(text, inn):
        if not _isolated(window, inn):
            continue
        for number in _OGRN_NUMBER.findall(window):
            if ogrn_checksum_ok(number) and number not in found:
                found.append(number)
    return found[0] if len(found) == 1 else ""


def extract_kpp(text: str, inn: str) -> str:
    """KPP beside the INN. Supporting only; never sufficient for a verified website."""
    found = []
    for _match, window in _windows(text, inn):
        if not _isolated(window, inn):
            continue
        for number in _KPP.findall(window):
            if number not in found:
                found.append(number)
    return found[0] if len(found) == 1 else ""


def _candidate_link(raw: str) -> str:
    raw = raw.rstrip(".,);")
    if not raw.startswith("http"):
        raw = "https://" + raw
    host = host_of(raw)
    if not host or "." not in host:
        return ""
    return normalize_url(raw)


def explicit_websites(text: str, inn: str, config) -> list[str]:
    """Domains written in the same isolated passage as the exact INN."""
    if not extract_legal_name(text, inn):
        return []
    found = []
    for _match, window in _windows(text, inn):
        if not _isolated(window, inn):
            continue
        raws = _URL.findall(window)
        if _SITE_LABEL.search(window):
            raws += _BARE_DOMAIN.findall(window)
        for raw in raws:
            url = _candidate_link(raw)
            if not url or host_class(url, config):
                continue
            if url not in found:
                found.append(url)
    return found


def operator_inn_state(text: str, inn: str) -> str:
    """OK, CONFLICT, THIRD_PARTY, or ABSENT. A partner's INN is not the site operator."""
    state = "ABSENT"
    for match, window in _windows(text, inn):
        if not _isolated(window, inn):
            state = "CONFLICT" if state != "OK" else state
            continue
        labeled = {item for item in _INN_LABEL.findall(window)} - {inn}
        same_length = {item for item in labeled if len(item) == len(inn)}
        if same_length:
            return "CONFLICT"
        third = _THIRD_PARTY.search(window) and not _OPERATOR.search(window)
        if third:
            state = "THIRD_PARTY" if state == "ABSENT" else state
            continue
        if _OPERATOR.search(window) or extract_legal_name(window, inn):
            return "OK"
        state = "ABSENT"
        _ = match
    return state


def acceptable_legal_name(name: str) -> bool:
    """Reject registry boilerplate that merely sits next to an INN."""
    if not name or _BAD_NAME.search(name):
        return False
    folded = name.casefold()
    if folded.startswith("ип ") or folded.startswith("индивидуальный предприниматель"):
        last = name.split()[-1]
        return bool(_PATRONYMIC.search(last))
    return True


def resolve_identity(supplier: dict, pages: list[dict], config) -> dict:
    """Legal identity from fetched single-entity pages. Conflicting names stay unresolved."""
    names, ogrns, kpps, sites, sources, passage = [], [], [], [], [], ""
    for page in pages:
        if page.get("supplier_node_id") != supplier["supplier_node_id"] or page.get("error") or not page.get("text"):
            continue
        text, url = page["text"], page.get("final_url") or page.get("requested_url") or ""
        if not exact_inn_in_text(text, supplier["inn"]):
            continue
        name = extract_legal_name(text, supplier["inn"]) or ""
        if name and not acceptable_legal_name(name):
            name = ""
        ogrn = extract_ogrn(text, supplier["inn"])
        if not name and not ogrn:
            continue
        if name and name not in names:
            names.append(name)
        if ogrn and ogrn not in ogrns:
            ogrns.append(ogrn)
        kpp = extract_kpp(text, supplier["inn"])
        if kpp and kpp not in kpps:
            kpps.append(kpp)
        for site in explicit_websites(text, supplier["inn"], config):
            if site not in sites:
                sites.append(site)
        if url not in sources:
            sources.append(url)
        if name and not passage:
            passage = _WS.sub(" ", text[max(0, text.find(supplier["inn"]) - 140):text.find(supplier["inn"]) + 140]).strip()[:360]
    distinct_names = {normalize_legal_name(item) for item in names}
    if len(distinct_names) > 1 or len(ogrns) > 1:
        status, chosen, chosen_ogrn = "CONFLICTING", "", ""
    elif names:
        status, chosen, chosen_ogrn = "RESOLVED", names[0], ogrns[0] if ogrns else ""
    else:
        status, chosen, chosen_ogrn = "UNRESOLVED", "", ""
    return {
        "rank": supplier["rank"], "supplier_node_id": supplier["supplier_node_id"], "inn": supplier["inn"],
        "identity_status": status, "legal_or_business_name": chosen, "ogrn": chosen_ogrn,
        "ogrn_kind": ogrn_kind(chosen_ogrn), "kpp": kpps[0] if len(kpps) == 1 else "",
        "explicit_websites": sites if status == "RESOLVED" else [],
        "source_urls": sources, "evidence_passage": passage if status == "RESOLVED" else "",
    }


def select_urls(urls: list[str], limit: int) -> list[str]:
    """Deduplicate normalized URLs and registrable domains before applying a limit."""
    chosen, seen_url, seen_domain = [], set(), set()
    for url in urls:
        key, domain = normalize_url(url), domain_of(url)
        if not key or key in seen_url or domain in seen_domain:
            continue
        seen_url.add(key)
        seen_domain.add(domain)
        chosen.append(url)
        if len(chosen) >= limit:
            break
    return chosen


def seed_rows(config, suppliers) -> list[dict]:
    by_inn = {row["inn"]: row for row in suppliers}
    rows = []
    for seed in config.get("review_seeds") or []:
        supplier = by_inn.get(str(seed["inn"]))
        require(supplier is not None, "Review seed INN is not in the frozen sample")
        for url in seed.get("urls") or []:
            rows.append({
                "rank": supplier["rank"], "supplier_node_id": supplier["supplier_node_id"], "inn": supplier["inn"],
                "url": url, "role": seed.get("role") or "", "channel": SEED_CHANNEL,
                "unverified_hint": seed.get("hint") or "",
            })
    return rows


def _title(html: str) -> str:
    found = _TITLE.search(html or "")
    return _WS.sub(" ", found.group(1)).strip()[:180] if found else ""


def fetch_page(fetcher, url: str, secret: str = "") -> dict:
    try:
        final, body = fetcher.get(url, robots=True)
    except Exception as exc:
        message = scrub(str(exc), secret)
        lowered = message.lower()
        if "429" in message or "503" in message:
            status, error = (429 if "429" in message else 503), "RATE_LIMITED"
        elif "robots" in lowered:
            status, error = 0, "ROBOTS_DISALLOWED"
        else:
            status, error = 0, message or type(exc).__name__
        return {"requested_url": url, "final_url": url, "http_status": status, "title": "", "text": "", "html": "",
                "error": error, "content_sha256": ""}
    text = html_to_text(body)
    return {"requested_url": url, "final_url": str(final), "http_status": 200, "title": _title(body), "text": text,
            "html": body, "error": "", "content_sha256": sha256(text.encode("utf-8"))}


def page_id(record: dict) -> str:
    raw = f"{record.get('inn', '')}|{record.get('requested_url', '')}|{record.get('content_sha256', '')}|{record.get('error', '')}"
    return sha256(raw.encode("utf-8"))


def _stamp_page(supplier, requested, fetched, channel, when) -> dict:
    record = {
        "supplier_node_id": supplier["supplier_node_id"], "inn": supplier["inn"], "rank": str(supplier["rank"]),
        "discovery_channel": channel, "requested_url": requested, "final_url": fetched["final_url"],
        "title": fetched["title"], "retrieval_timestamp_utc": when, "http_status": fetched["http_status"],
        "content_sha256": fetched["content_sha256"], "text": fetched["text"], "error": fetched["error"],
        "redirect_domain_changed": bool(fetched["text"] and domain_of(requested) and domain_of(fetched["final_url"])
                                        and domain_of(requested) != domain_of(fetched["final_url"])),
    }
    record["page_id"] = page_id(record)
    record["html"] = fetched.get("html") or ""
    return record


def brave_url(query: str, config) -> str:
    brave = config["brave"]
    return BraveSearchApi.URL + "?" + urlencode({
        "q": query, "count": int(brave["count"]), "country": brave["country"], "search_lang": brave["search_lang"],
    })


def parse_hits(payload: dict, query: str) -> list[dict]:
    hits = []
    for item in BraveSearchApi.parse(payload, query):
        hits.append({"query": query, "position": item.rank, "url": item.url, "title": item.title,
                     "snippet": item.snippet, "provider": item.provider, "channel": BRAVE_CHANNEL})
    return hits


def collection_succeeded(path: Path) -> bool:
    file = Path(path) / "collection.json"
    if not file.exists():
        return False
    data = json.loads(file.read_text(encoding="utf-8"))
    return data.get("live_discovery") == "completed" and not data.get("blocked")


def collect(config, suppliers, env, fetcher, clock) -> dict:
    secret = env.get(config["brave"]["env_var"]) or ""
    if not secret:
        return {"blocked": True, "blocker": BLOCKER, "api_calls": 0, "http_fetches": 0, "errors": [BLOCKER],
                "hits": [], "pages": [], "seeds": seed_rows(config, suppliers)}
    hits, pages, errors = [], [], []
    calls = fetches = 0
    budget = int(config["brave"]["max_queries"])
    seeds = seed_rows(config, suppliers)

    def search(supplier, query, stage):
        nonlocal calls
        if calls >= budget:
            if "QUERY_BUDGET_EXHAUSTED" not in errors:
                errors.append("QUERY_BUDGET_EXHAUSTED")
            return
        calls += 1
        print(f"search {calls} stage={stage} inn={supplier['inn']}", file=sys.stderr, flush=True)
        try:
            payload = fetcher.request_json(brave_url(query, config),
                                            {"Accept": "application/json", "X-Subscription-Token": secret})
            parsed = parse_hits(payload, query)
        except Exception as exc:
            message = scrub(str(exc), secret)
            errors.append(f"{supplier['inn']}: {'RATE_LIMITED' if '429' in message or '503' in message else message}")
            return
        stamp = clock()
        for item in parsed:
            item.update({"rank": str(supplier["rank"]), "supplier_node_id": supplier["supplier_node_id"],
                         "inn": supplier["inn"], "stage": stage, "retrieved_at": stamp})
            hits.append(item)

    def retrieve(supplier, url, channel):
        nonlocal fetches
        fetches += 1
        print(f"fetch {url}", file=sys.stderr, flush=True)
        fetched = fetch_page(fetcher, url, secret)
        return _stamp_page(supplier, url, fetched, channel, clock())

    for supplier in suppliers:
        for query in identity_queries(supplier["inn"], config):
            search(supplier, query, "A")
        identity_urls = []
        for hit in hits:
            if hit["supplier_node_id"] != supplier["supplier_node_id"]:
                continue
            blob = f"{hit['title']} {hit['snippet']}"
            if host_class(hit["url"], config) and exact_inn_in_text(blob, supplier["inn"]):
                identity_urls.append(hit["url"])
        for seed in seeds:
            if seed["supplier_node_id"] == supplier["supplier_node_id"] and host_class(seed["url"], config):
                identity_urls.append(seed["url"])
        chosen_identity = select_urls(identity_urls, int(config["fetch"]["max_identity_pages"]))
        supplier_pages = []
        for url in chosen_identity:
            channel = SEED_CHANNEL if any(seed["url"] == url for seed in seeds) else BRAVE_CHANNEL
            page = retrieve(supplier, url, channel)
            pages.append(page)
            supplier_pages.append(page)
        identity = resolve_identity(supplier, supplier_pages, config)
        for query in plan_name_queries(identity, config):
            search(supplier, query, "B")
        website_urls = list(identity["explicit_websites"])
        for seed in seeds:
            if seed["supplier_node_id"] == supplier["supplier_node_id"] and not host_class(seed["url"], config):
                website_urls.append(seed["url"])
        for hit in hits:
            if hit["supplier_node_id"] == supplier["supplier_node_id"] and hit.get("stage") == "B" and not host_class(hit["url"], config):
                website_urls.append(hit["url"])
        for hit in hits:
            if hit["supplier_node_id"] == supplier["supplier_node_id"] and hit.get("stage") == "A" and not host_class(hit["url"], config):
                website_urls.append(hit["url"])
        for url in select_urls(website_urls, int(config["fetch"]["max_candidate_domains"])):
            channel = REGISTRY_CHANNEL if url in identity["explicit_websites"] else (
                SEED_CHANNEL if any(normalize_url(seed["url"]) == normalize_url(url) for seed in seeds
                                    if seed["supplier_node_id"] == supplier["supplier_node_id"]) else BRAVE_CHANNEL)
            home = retrieve(supplier, url, channel)
            pages.append(home)
            if home["error"] or home["redirect_domain_changed"]:
                continue
            priority = [seed["url"] for seed in seeds
                        if seed["supplier_node_id"] == supplier["supplier_node_id"]
                        and domain_of(seed["url"]) == domain_of(url)
                        and normalize_url(seed["url"]) != normalize_url(home["final_url"])]
            linked = contact_links(home["final_url"], home.get("html") or "", int(config["fetch"]["max_pages_per_domain"]))
            fallback = [urljoin(home["final_url"], path) for path in config["fetch"]["extra_paths"]]
            extras = priority + linked + fallback
            seen = {normalize_url(home["final_url"])}
            kept = 1
            for extra in extras:
                if kept >= int(config["fetch"]["max_pages_per_domain"]):
                    break
                if normalize_url(extra) in seen or domain_of(extra) != domain_of(home["final_url"]):
                    continue
                seen.add(normalize_url(extra))
                pages.append(retrieve(supplier, extra, channel))
                kept += 1
        for page in pages:
            page.pop("html", None)
    return {"blocked": False, "blocker": "", "api_calls": calls, "http_fetches": fetches, "errors": errors,
            "hits": hits, "pages": pages, "seeds": seeds}


def _channels_for(domain: str, supplier_id: str, hits, identity, seeds) -> list[str]:
    found = []
    for hit in hits:
        if hit["supplier_node_id"] == supplier_id and domain_of(hit["url"]) == domain and hit["channel"] not in found:
            found.append(hit["channel"])
    if any(domain_of(url) == domain for url in identity.get("explicit_websites") or []):
        if REGISTRY_CHANNEL not in found:
            found.append(REGISTRY_CHANNEL)
    if any(seed["supplier_node_id"] == supplier_id and domain_of(seed["url"]) == domain for seed in seeds):
        if SEED_CHANNEL not in found:
            found.append(SEED_CHANNEL)
    return found


def judge_domain(supplier, domain, pages, identity, config) -> dict:
    own = [page for page in pages if page.get("supplier_node_id") == supplier["supplier_node_id"]
           and not page.get("error") and domain_of(page.get("final_url") or "") == domain
           and not page.get("redirect_domain_changed") and not host_class(page.get("final_url") or "", config)]
    # host class is applied by the caller; pages on a classified host are not passed in `own` only if domain matches
    redirected = [page for page in pages if page.get("supplier_node_id") == supplier["supplier_node_id"]
                  and domain_of(page.get("requested_url") or "") == domain and page.get("redirect_domain_changed")]
    evidence = {"verification_status": "REJECTED", "verification_method": "", "evidence_passage": "",
                "evidence_url": "", "reason": "NO_OPERATOR_IDENTITY"}
    if not own and redirected:
        return {**evidence, "verification_status": "REJECTED", "reason": "REDIRECT_DOMAIN_CHANGED"}
    linked_domain = domain in {domain_of(url) for url in identity.get("explicit_websites") or []}
    name = identity.get("legal_or_business_name") or ""
    ogrn = identity.get("ogrn") or ""
    for page in own:
        text = page.get("text") or ""
        state = operator_inn_state(text, supplier["inn"])
        if state == "CONFLICT":
            return {**evidence, "verification_status": "AMBIGUOUS", "reason": "CONFLICTING_OPERATOR_IDENTIFIER",
                    "evidence_url": page["final_url"], "evidence_passage": _passage(text, supplier["inn"])}
        if state == "OK":
            return {"verification_status": "VERIFIED", "verification_method": "EXACT_OPERATOR_INN",
                    "evidence_passage": _passage(text, supplier["inn"]), "evidence_url": page["final_url"], "reason": ""}
        if state == "THIRD_PARTY":
            evidence = {**evidence, "verification_status": "REJECTED", "reason": "THIRD_PARTY_IDENTIFIER",
                        "evidence_url": page["final_url"], "evidence_passage": _passage(text, supplier["inn"])}
    for page in own:
        text = page.get("text") or ""
        other_inns = {item for item in _INN_LABEL.findall(text) if item != supplier["inn"] and len(item) == len(supplier["inn"])}
        if other_inns or operator_inn_state(text, supplier["inn"]) == "CONFLICT":
            continue
        if ogrn and exact_inn_in_text(text, ogrn) and name and _name_on(name, text):
            return {"verification_status": "VERIFIED", "verification_method": "OGRN_LINKED_TO_FROZEN_INN",
                    "evidence_passage": _passage(text, ogrn), "evidence_url": page["final_url"], "reason": ""}
    if identity.get("identity_status") == "RESOLVED" and linked_domain and name:
        for page in own:
            if _name_on(name, page.get("text") or "") and operator_inn_state(page.get("text") or "", supplier["inn"]) != "CONFLICT" and not {item for item in _INN_LABEL.findall(page.get("text") or "") if item != supplier["inn"] and len(item) == len(supplier["inn"])}:
                return {"verification_status": "VERIFIED", "verification_method": "REGISTRY_DOMAIN_CORROBORATED_BY_SITE_NAME",
                        "evidence_passage": _passage(page["text"], name.split()[-1] if name else supplier["inn"]),
                        "evidence_url": page["final_url"], "reason": ""}
    for page in own:
        text = page.get("text") or ""
        if name and _name_on(name, text):
            kpp_only = bool(identity.get("kpp")) and not ogrn and operator_inn_state(text, supplier["inn"]) != "OK"
            return {**evidence, "verification_status": "CANDIDATE",
                    "reason": "NAME_AND_KPP_ARE_SUPPORTING_ONLY" if kpp_only or (identity.get("kpp") and identity.get("kpp") in text and not ogrn) else "NAME_WITHOUT_STRONGER_EVIDENCE",
                    "evidence_url": page["final_url"], "evidence_passage": _passage(text, name.split()[-1])}
        if identity.get("kpp") and identity["kpp"] in text and not ogrn:
            return {**evidence, "verification_status": "REJECTED", "reason": "KPP_INSUFFICIENT",
                    "evidence_url": page["final_url"]}
    return evidence


def _name_on(name: str, text: str) -> bool:
    """Legal-name mention with a word boundary. A short core must sit next to its legal form."""
    if not name_on_page(name, text or ""):
        return False
    plain = _WS.sub(" ", (text or "").casefold().replace("ё", "е"))
    if len(re.findall(r"\bооо\b", plain)) >= 5:
        return False
    core = normalize_legal_name(name)
    mentions = list(re.finditer(re.escape(core), plain))
    if mentions and all("внедрен" in plain[max(0, item.start() - 48):item.start()] for item in mentions):
        return False
    if len(core) >= 8 or re.search(r"\d", core):
        return True
    return bool(re.search(r"(?:ооо|общество с ограниченной ответственностью|индивидуальный предприниматель|\bип\b).{0,50}"
                          + re.escape(core), plain))


def _passage(text: str, needle: str) -> str:
    if not text:
        return ""
    at = text.find(needle) if needle else -1
    if at < 0:
        at = 0
    return _WS.sub(" ", text[max(0, at - 140):at + 180]).strip()[:360]


def judge(suppliers, hits, pages, seeds, identities, config) -> dict:
    """Offline judgement. Each page stays attributed to its own final URL."""
    _ = config
    candidates, evidence = [], []
    for supplier in suppliers:
        identity = identities[supplier["supplier_node_id"]]
        domains = []
        for page in pages:
            if page.get("supplier_node_id") != supplier["supplier_node_id"] or page.get("error"):
                continue
            if host_class(page.get("final_url") or "", config):
                continue
            domain = domain_of(page.get("requested_url") or "")
            if domain and domain not in domains:
                domains.append(domain)
        for domain in domains:
            judged = judge_domain(supplier, domain, pages, identity, config)
            requested = next((page.get("requested_url") for page in pages
                              if page.get("supplier_node_id") == supplier["supplier_node_id"] and domain_of(page.get("requested_url") or "") == domain), "")
            final = judged["evidence_url"] or next((page.get("final_url") for page in pages
                                                    if page.get("supplier_node_id") == supplier["supplier_node_id"] and domain_of(page.get("final_url") or "") == domain), "")
            row = {
                "rank": supplier["rank"], "supplier_node_id": supplier["supplier_node_id"], "inn": supplier["inn"],
                "domain": domain, "requested_url": requested, "final_url": final,
                "discovery_channels": "|".join(_channels_for(domain, supplier["supplier_node_id"], hits, identity, seeds)),
                **judged,
            }
            candidates.append(row)
            if judged["evidence_passage"]:
                evidence.append({
                    "evidence_id": sha256(canonical_json([supplier["inn"], domain, judged["evidence_url"], judged["verification_method"], judged["evidence_passage"]]).encode())[:16],
                    "supplier_node_id": supplier["supplier_node_id"], "inn": supplier["inn"], "claim": judged["verification_method"] or judged["reason"],
                    "passage": judged["evidence_passage"], "source_url": judged["evidence_url"],
                    "verification_method": judged["verification_method"], "verification_state": judged["verification_status"],
                    "page_id": next((page["page_id"] for page in pages if page.get("final_url") == judged["evidence_url"] and page.get("inn") == supplier["inn"]), ""),
                })
    candidates.sort(key=lambda row: (int(row["rank"]), row["domain"], row["requested_url"]))
    supplier_rows = []
    for supplier in suppliers:
        identity = identities[supplier["supplier_node_id"]]
        own = [row for row in candidates if row["supplier_node_id"] == supplier["supplier_node_id"]]
        verified = [row for row in own if row["verification_status"] == "VERIFIED"]
        shown = verified[0] if verified else None
        outcome = "VERIFIED_WEBSITE" if verified else "UNRESOLVED"
        supplier_rows.append({
            "rank": supplier["rank"], "inn": supplier["inn"], "supplier_node_id": supplier["supplier_node_id"],
            "distinct_relevant_lot_count": supplier["distinct_relevant_lot_count"],
            "legal_or_business_name": identity["legal_or_business_name"],
            "candidate_domains": " | ".join(row["domain"] for row in own if row["verification_status"] in {"CANDIDATE", "AMBIGUOUS", "VERIFIED"}),
            "verified_website": " | ".join(dict.fromkeys(row["final_url"] for row in verified)),
            "identity_evidence": shown["verification_method"] if shown else identity["identity_status"],
            "evidence_urls": " | ".join(dict.fromkeys(row["evidence_url"] for row in verified if row["evidence_url"])),
            "verification_method": shown["verification_method"] if shown else "",
            "outcome": outcome,
            "unresolved_reason": "" if verified else ("CONFLICTING_LEGAL_IDENTITY" if identity["identity_status"] == "CONFLICTING" else "NO_VERIFIED_OFFICIAL_WEBSITE"),
        })
    return {"candidates": candidates, "suppliers": supplier_rows, "evidence": evidence}


def summarize(collection, identities, judged) -> dict:
    hits = collection.get("hits") or []
    pages = collection.get("pages") or []
    candidates = judged["candidates"]
    suppliers = judged["suppliers"]
    domains = {row["domain"] for row in candidates}
    seeded = {row["domain"] for row in candidates if SEED_CHANNEL in row["discovery_channels"].split("|")}
    automatic = {row["domain"] for row in candidates if BRAVE_CHANNEL in row["discovery_channels"].split("|") or REGISTRY_CHANNEL in row["discovery_channels"].split("|")}
    return {
        "suppliers_investigated": len(suppliers),
        "resolved_public_identities": sum(item["identity_status"] == "RESOLVED" for item in identities.values()),
        "unresolved_business_identities": sum(item["identity_status"] != "RESOLVED" for item in identities.values()),
        "search_hits": len(hits),
        "unique_urls": len({normalize_url(hit["url"]) for hit in hits}),
        "unique_candidate_domains": len(domains),
        "verified_official_websites": sum(row["verification_status"] == "VERIFIED" for row in candidates),
        "suppliers_with_verified_website": sum(row["outcome"] == "VERIFIED_WEBSITE" for row in suppliers),
        "ambiguous_domains": sum(row["verification_status"] == "AMBIGUOUS" for row in candidates),
        "rejected_domains": sum(row["verification_status"] == "REJECTED" for row in candidates),
        "unresolved_suppliers": sum(row["outcome"] == "UNRESOLVED" for row in suppliers),
        "automatically_discovered_domains": len(automatic - seeded),
        "independently_seeded_domains": len(seeded),
        "automatic_and_seeded_overlap": len(automatic & seeded),
        "api_calls": collection.get("api_calls", 0),
        "http_fetches": collection.get("http_fetches", 0),
        "successful_page_snapshots": sum(bool(page.get("text")) and not page.get("error") for page in pages),
        "collection_errors": collection.get("errors") or [],
        "website_verification_coverage": f"{sum(row['outcome'] == 'VERIFIED_WEBSITE' for row in suppliers)}/10",
    }


def render(suppliers, collection, config, gate4_manifest: dict | None = None) -> dict[str, bytes]:
    identities = {row["supplier_node_id"]: resolve_identity(row, collection.get("pages") or [], config) for row in suppliers}
    # Registry website links are part of identity only when that identity page was fetched.
    judged = judge(suppliers, collection.get("hits") or [], collection.get("pages") or [], collection.get("seeds") or [], identities, config)
    counts = summarize(collection, identities, judged)
    files = {}
    legal_rows = []
    for row in suppliers:
        item = dict(identities[row["supplier_node_id"]])
        item["explicit_websites"] = " | ".join(item["explicit_websites"])
        item["source_urls"] = " | ".join(item["source_urls"])
        legal_rows.append(item)
    files["legal_identities.csv"] = _csv(LEGAL_COLUMNS, legal_rows)
    files["candidate_websites.csv"] = _csv(CANDIDATE_COLUMNS, judged["candidates"])
    files["supplier_identity_results.csv"] = _csv(SUPPLIER_COLUMNS, judged["suppliers"])
    files["search_results.jsonl"] = "".join(canonical_json({key: hit[key] for key in ("rank", "supplier_node_id", "inn", "stage", "query", "position", "url", "title", "snippet", "provider", "channel", "retrieved_at") if key in hit}) + "\n" for hit in collection.get("hits") or []).encode()
    files["discovery_seeds.jsonl"] = "".join(canonical_json(row) + "\n" for row in collection.get("seeds") or []).encode()
    files["identity_evidence.jsonl"] = "".join(canonical_json(row) + "\n" for row in judged["evidence"]).encode()
    lines = []
    for page in collection.get("pages") or []:
        record = {key: page.get(key, "") for key in ("page_id", "supplier_node_id", "inn", "discovery_channel", "requested_url", "final_url", "title", "retrieval_timestamp_utc", "http_status", "content_sha256", "error", "redirect_domain_changed")}
        record["text"] = page.get("text") or ""
        lines.append(canonical_json(record) + "\n")
        if record["page_id"] and record["text"]:
            files[f"snapshots/{record['page_id']}.txt"] = record["text"].encode("utf-8")
    files["snapshots/pages.jsonl"] = "".join(lines).encode()
    manifest = {"gate": "4b", "category": "26.20", "live_discovery": "blocked" if collection.get("blocked") else "completed",
                "blocker": collection.get("blocker") or "", "synthetic_results": False,
                "config_sha256": sha256(canonical_json(config).encode()), **counts,
                "frozen_csv_sha256": config["frozen"]["csv_sha256"],
                "frozen_manifest_sha256": config["frozen"]["manifest_sha256"],
                "source_graph_sha256": config["frozen"]["graph_sha256"],
                "source_commit": config["frozen"]["source_commit"],
                "gate4_commit": config["frozen"]["gate4_commit"]}
    files["discovery_manifest.json"] = (json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    stored = {key: collection.get(key) for key in ("blocked", "blocker", "api_calls", "http_fetches", "errors")}
    stored["live_discovery"] = manifest["live_discovery"]
    files["collection.json"] = (json.dumps(stored, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    files["comparison.json"] = (json.dumps(compare(gate4_manifest or {}, manifest), indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    return files


def compare(gate4: dict, gate4b: dict) -> dict:
    return {
        "same_frozen_sample": True,
        "gate4": {"suppliers_investigated": gate4.get("suppliers_investigated", 10),
                  "search_hits": gate4.get("search_result_count", 0), "api_calls": gate4.get("api_calls", 0),
                  "http_fetches": gate4.get("http_fetches", 0),
                  "verified_official_websites": gate4.get("verified_official_websites", 0),
                  "unresolved_suppliers": gate4.get("unresolved_suppliers", 0)},
        "gate4b": {key: gate4b.get(key) for key in (
            "suppliers_investigated", "resolved_public_identities", "unresolved_business_identities",
            "search_hits", "unique_urls", "unique_candidate_domains", "verified_official_websites",
            "suppliers_with_verified_website", "ambiguous_domains", "rejected_domains", "unresolved_suppliers",
            "automatically_discovered_domains", "independently_seeded_domains", "automatic_and_seeded_overlap",
            "api_calls", "http_fetches", "successful_page_snapshots", "website_verification_coverage")},
        "notes": "Search hits, unique URLs, unique domains, and verified websites are separate counts. "
                 "Review seeds are not a held-out evaluation.",
    }


def _csv(columns, rows) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: ("" if row.get(key) is None else row.get(key)) for key in columns})
    return buf.getvalue().encode("utf-8")


def write_bundle(directory: Path, files: dict[str, bytes]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, raw in files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)


def load_gate4_manifest(path=GATE4_MANIFEST) -> dict:
    file = Path(path)
    if not file.exists():
        return {}
    return json.loads(file.read_text(encoding="utf-8"))


def load_cached(directory: Path) -> dict:
    directory = Path(directory)
    collection = json.loads((directory / "collection.json").read_text(encoding="utf-8"))
    hits = _jsonl(directory / "search_results.jsonl")
    pages = _jsonl(directory / "snapshots" / "pages.jsonl")
    seeds = _jsonl(directory / "discovery_seeds.jsonl")
    collection.update({"hits": hits, "pages": pages, "seeds": seeds})
    return collection


def _jsonl(path: Path) -> list[dict]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
