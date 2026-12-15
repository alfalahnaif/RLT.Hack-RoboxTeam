"""Local annotation state for Gate 8. This module does not read model predictions."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
TASK2 = APP_DIR.parents[1]
V2 = TASK2 / "evaluation" / "v2"
WORK = TASK2 / "evaluation" / "annotation_workspace"
BLIND = V2 / "blind_annotation_template.jsonl"
GUIDELINES = V2 / "annotation_guidelines.md"
SOURCE_REVIEW = V2 / "source_review_results.csv"
IDENTITY = TASK2 / "data" / "identity_final" / "supplier_outcomes.csv"
GRAPH_CODES = TASK2.parent / "task1" / "graph" / "nodes_okpd2_categories.csv"
TAXONOMY_INDEX = TASK2.parents[2] / "data" / "seed" / "okpd2_category_index.json"
GOLD_PACKAGE = V2 / "gold_annotations.jsonl"

ROLES = ("MANUFACTURER", "DISTRIBUTOR", "GENERAL_SUPPLIER")
RELATIONS = (
    "SELLS_PRODUCT", "SUPPLIES_PRODUCT", "OFFERS_PRODUCT", "MANUFACTURES_PRODUCT",
    "DISTRIBUTES_PRODUCT", "SERVICES_PRODUCT", "REFILLS_PRODUCT", "MENTIONS_PRODUCT",
)
EVIDENCE_STATES = ("positive", "ambiguous", "out_of_scope")
WORK_STATUSES = ("unannotated", "with_facts", "no_relevant_facts", "needs_review")
CATEGORY_DECISIONS = ("", "confident", "broad", "ambiguous", "unresolved", "out_of_scope")
REVIEW_DECISIONS = ("", "ACCEPTED", "REJECTED", "NEEDS_REVIEW", "SOURCE_UNAVAILABLE")
FORBIDDEN_PASSAGE_KEYS = {
    "relevant", "decision", "cosine", "e5", "e5_top", "prediction", "predictions",
    "method", "fact_state", "code", "okpd2_code", "label", "relation",
}


class GoldExportBlocked(RuntimeError):
    """Gold cannot be frozen until a person has completed every passage and confirms it."""


class AnnotationLoss(RuntimeError):
    """A save would drop annotations that were already stored."""


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_blind_passages(path: Path = BLIND) -> list[dict]:
    rows = _read_jsonl(path)
    for row in rows:
        leaked = FORBIDDEN_PASSAGE_KEYS & set(row)
        if leaked:
            raise ValueError(f"Blind passage contains model fields: {sorted(leaked)}")
        if row.get("facts"):
            raise ValueError("Blind passage already contains facts")
        if row.get("annotation_status") != "unannotated":
            raise ValueError("Blind passage is not unannotated")
    rows.sort(key=lambda row: row["passage_id"])
    return rows


def supplier_names(path: Path = IDENTITY) -> dict[str, str]:
    names = {}
    for row in csv.DictReader(path.open(encoding="utf-8")):
        names[row["inn"]] = row.get("legal_or_business_name") or ""
    return names


def load_taxonomy(graph_path: Path = GRAPH_CODES, index_path: Path = TAXONOMY_INDEX) -> list[dict]:
    allowed = set()
    for row in csv.DictReader(graph_path.open(encoding="utf-8")):
        code = str(row["okpd2_code"])
        if code.startswith("26.20"):
            allowed.add(code)
    index = json.loads(index_path.read_text(encoding="utf-8"))
    by_code = {row["code"]: row for row in index["codes"]}
    catalog = []
    for code in sorted(allowed):
        item = by_code.get(code)
        if not item or not item.get("name"):
            continue
        parent = item.get("parent") or ""
        parent_name = (by_code.get(parent) or {}).get("name") or ""
        phrases = [phrase.get("text") or "" for phrase in (item.get("phrases") or []) if phrase.get("text")]
        catalog.append({
            "code": code,
            "name": item["name"],
            "parent": parent,
            "parent_name": parent_name,
            "historical_phrases": phrases,
            "historical_phrases_are_official_notes": False,
        })
    return catalog


def search_taxonomy(catalog: list[dict], query: str) -> list[dict]:
    needle = (query or "").casefold().strip()
    if not needle:
        return list(catalog)
    found = [row for row in catalog if needle in row["code"].casefold() or needle in row["name"].casefold()]
    return sorted(found, key=lambda row: row["code"])


def locate_span(text: str, span: str) -> list[dict]:
    if not span:
        return []
    found = []
    start = 0
    while True:
        index = text.find(span, start)
        if index < 0:
            break
        found.append({"start": index, "end": index + len(span), "span": span})
        start = index + 1
    return found


def empty_session(passages: list[dict], annotator: str = "") -> dict:
    return {
        "annotator": annotator,
        "passages": {
            row["passage_id"]: {
                "work_status": "unannotated",
                "annotator": "",
                "annotation_date": "",
                "reviewer_notes": "",
                "translation_note": "",
                "facts": [],
            }
            for row in passages
        },
        "source_review": {},
    }


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def save_session(path: Path, session: dict, allow_shrink: bool = False) -> Path:
    previous = load_session(path, passages=None) if path.exists() else None
    if previous and not allow_shrink:
        _guard_against_loss(previous, session)
    text = json.dumps(session, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    backup_dir = path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    if path.exists():
        (backup_dir / f"session-previous-{_now()}.json").write_bytes(path.read_bytes())
    atomic_write(path, text)
    (backup_dir / f"session-{_now()}.json").write_text(text, encoding="utf-8")
    return path


def _guard_against_loss(previous: dict, session: dict) -> None:
    old_rows = previous.get("passages") or {}
    new_rows = session.get("passages") or {}
    for passage_id, old in old_rows.items():
        if passage_id not in new_rows:
            raise AnnotationLoss(f"Passage {passage_id} would disappear")
        old_facts = old.get("facts") or []
        new_facts = new_rows[passage_id].get("facts") or []
        if old_facts and len(new_facts) < len(old_facts):
            raise AnnotationLoss(f"Facts would be deleted from {passage_id}")


def load_session(path: Path, passages: list[dict] | None) -> dict:
    if not path.exists():
        if passages is None:
            return {"annotator": "", "passages": {}, "source_review": {}}
        return empty_session(passages)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        backup = _latest_backup(path)
        if backup is None:
            raise
        data = json.loads(backup.read_text(encoding="utf-8"))
    if passages is None:
        return data
    base = empty_session(passages, data.get("annotator") or "")
    for passage_id, row in (data.get("passages") or {}).items():
        if passage_id in base["passages"]:
            base["passages"][passage_id] = row
    base["source_review"] = data.get("source_review") or {}
    return base


def _latest_backup(path: Path) -> Path | None:
    folder = path.parent / "backups"
    if not folder.exists():
        return None
    backups = sorted(folder.glob("session-*.json"))
    return backups[-1] if backups else None


def progress(session: dict) -> dict:
    rows = list((session.get("passages") or {}).values())
    completed = [row for row in rows if row.get("work_status") in {"with_facts", "no_relevant_facts"}]
    explicit_negative = [row for row in rows if row.get("work_status") == "no_relevant_facts"]
    needs_review = [row for row in rows if row.get("work_status") == "needs_review"]
    facts = [fact for row in rows for fact in (row.get("facts") or [])]
    positive = [fact for fact in facts if fact.get("evidence_state") == "positive"]
    uncertain = [fact for fact in facts if fact.get("evidence_state") == "ambiguous" or fact.get("category_decision") in {"ambiguous", "unresolved"}]
    total = len(rows)
    return {
        "passages": total,
        "completed_passages": len(completed),
        "remaining_passages": total - len(completed),
        "completion_percentage": (100 * len(completed) / total) if total else 0,
        "positive_annotations": len(positive),
        "explicit_negative_annotations": len(explicit_negative),
        "uncertain_annotations": len(uncertain) + len(needs_review),
        "status": "READY" if total and len(completed) == total else "AWAITING_HUMAN_ANNOTATION",
    }


def _fact_errors(passage: dict, fact: dict, text: str, codes: set[str]) -> list[str]:
    errors = []
    passage_id = passage["passage_id"]
    start, end = fact.get("start"), fact.get("end")
    if type(start) is not int or type(end) is not int or not (0 <= start < end <= len(text)) or not fact.get("span") or text[start:end] != fact.get("span"):
        errors.append(f"{passage_id}: span does not match the Russian text")
    if fact.get("fact_type") not in {"role", "product"}:
        errors.append(f"{passage_id}: fact type is missing")
    if fact.get("fact_type") == "role" and not fact.get("role_label"):
        errors.append(f"{passage_id}: role label is missing")
    if fact.get("fact_type") == "product" and not (fact.get("normalized_concept") or "").strip():
        errors.append(f"{passage_id}: product concept is missing")
    if fact.get("role_label") and fact["role_label"] not in ROLES:
        errors.append(f"{passage_id}: role is not allowed")
    if fact.get("relation") and fact["relation"] not in RELATIONS:
        errors.append(f"{passage_id}: relation is not allowed")
    if fact.get("evidence_state") not in EVIDENCE_STATES:
        errors.append(f"{passage_id}: evidence state is missing")
    if fact.get("supplier_node_id") != passage["supplier_node_id"]:
        errors.append(f"{passage_id}: supplier does not match the passage")
    code = fact.get("okpd2_code") or ""
    decision = fact.get("category_decision") or ""
    if decision not in CATEGORY_DECISIONS:
        errors.append(f"{passage_id}: category decision is not allowed")
    if decision in {"confident", "broad"} and code not in codes:
        errors.append(f"{passage_id}: category code is not in the approved taxonomy")
    if decision in {"", "ambiguous", "unresolved", "out_of_scope"} and code:
        errors.append(f"{passage_id}: a code was stored without a confident or broad decision")
    return errors


def validate_session(session: dict, passages: list[dict], catalog: list[dict]) -> list[str]:
    by_id = {row["passage_id"]: row for row in passages}
    codes = {row["code"] for row in catalog}
    errors = []
    if set(session.get("passages") or {}) != set(by_id):
        errors.append("The session must contain exactly the expected passage IDs")
    seen = set()
    for passage_id, stored in (session.get("passages") or {}).items():
        passage = by_id.get(passage_id)
        if passage is None:
            errors.append(f"Unknown passage {passage_id}")
            continue
        status = stored.get("work_status")
        if status not in WORK_STATUSES:
            errors.append(f"{passage_id}: status is not allowed")
            continue
        facts = stored.get("facts") or []
        if status == "with_facts" and not facts:
            errors.append(f"{passage_id}: annotated with facts, but no fact was saved")
        if status == "no_relevant_facts" and facts:
            errors.append(f"{passage_id}: explicit negative passage still contains facts")
        if status in {"with_facts", "no_relevant_facts", "needs_review"}:
            if not stored.get("annotator") or not stored.get("annotation_date"):
                errors.append(f"{passage_id}: annotator and date are required")
        for fact in facts:
            errors.extend(_fact_errors(passage, fact, passage["russian_text"], codes))
            key = (passage_id, fact.get("start"), fact.get("end"), fact.get("role_label") or "",
                   fact.get("relation") or "", fact.get("normalized_concept") or "", fact.get("okpd2_code") or "")
            if key in seen:
                errors.append(f"{passage_id}: duplicate fact")
            seen.add(key)
    return errors


def export_passages(session: dict, passages: list[dict]) -> list[dict]:
    stored = session.get("passages") or {}
    exported = []
    for passage in passages:
        row = stored.get(passage["passage_id"]) or {}
        work_status = row.get("work_status") or "unannotated"
        annotation_status = "completed" if work_status in {"with_facts", "no_relevant_facts"} else "unannotated"
        facts = []
        if work_status == "with_facts":
            for fact in row.get("facts") or []:
                facts.append({
                    "span": fact.get("span", ""),
                    "start": fact.get("start"),
                    "end": fact.get("end"),
                    "fact_type": fact.get("fact_type", ""),
                    "role_label": fact.get("role_label", ""),
                    "normalized_concept": fact.get("normalized_concept", ""),
                    "relation": fact.get("relation", ""),
                    "supplier_node_id": fact.get("supplier_node_id", ""),
                    "okpd2_code": fact.get("okpd2_code", ""),
                    "evidence_state": fact.get("evidence_state", ""),
                    "uncertainty": fact.get("uncertainty", ""),
                    "category_decision": fact.get("category_decision", ""),
                })
        exported.append({
            "passage_id": passage["passage_id"],
            "supplier_node_id": passage["supplier_node_id"],
            "inn": passage["inn"],
            "source_url": passage["source_url"],
            "page_title": passage["page_title"],
            "russian_text": passage["russian_text"],
            "annotation_status": annotation_status,
            "work_status": work_status,
            "annotator": row.get("annotator", ""),
            "annotation_date": row.get("annotation_date", ""),
            "reviewer_notes": row.get("reviewer_notes", ""),
            "facts": facts,
        })
    return exported


def export_gold(session: dict, passages: list[dict], catalog: list[dict], confirm: bool) -> list[dict]:
    if not confirm:
        raise GoldExportBlocked("Gold export requires an explicit confirmation")
    errors = validate_session(session, passages, catalog)
    if errors:
        raise GoldExportBlocked("; ".join(errors[:5]))
    rows = export_passages(session, passages)
    if any(row["annotation_status"] != "completed" for row in rows):
        raise GoldExportBlocked("Incomplete annotation cannot be exported as gold")
    if len(rows) != len(passages):
        raise GoldExportBlocked("The export does not cover every passage")
    return rows


def write_jsonl(path: Path, rows: list[dict]) -> None:
    atomic_write(path, "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows))


def freeze_gold(session: dict, passages: list[dict], catalog: list[dict], directory: Path, confirm: bool) -> Path:
    rows = export_gold(session, passages, catalog, confirm)
    path = directory / "gold_annotations.jsonl"
    text = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
    if path.exists() and path.read_text(encoding="utf-8") != text:
        raise GoldExportBlocked("Gold is already frozen. Keep that version and use a new reviewed workspace version.")
    atomic_write(path, text)
    atomic_write(directory / "gold_manifest.json", json.dumps({
        "status": "HUMAN_GOLD_FROZEN", "gold_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "passage_ids": sorted(row["passage_id"] for row in rows), "passages": len(rows),
        "human_confirmation": True,
    }, indent=2, sort_keys=True) + "\n")
    return path


def gold_is_frozen(directory: Path, passages: list[dict], catalog: list[dict]) -> bool:
    try:
        path = directory / "gold_annotations.jsonl"
        manifest = json.loads((directory / "gold_manifest.json").read_text())
        rows = _read_jsonl(path)
        originals = {row["passage_id"]: row for row in passages}
        if (manifest.get("status") != "HUMAN_GOLD_FROZEN" or not manifest.get("human_confirmation")
                or manifest.get("gold_sha256") != hashlib.sha256(path.read_bytes()).hexdigest()
                or len(rows) != len(originals) or {r["passage_id"] for r in rows} != set(originals)):
            return False
        session = empty_session(passages)
        for row in rows:
            original = originals[row["passage_id"]]
            if any(row.get(key) != original.get(key) for key in ["russian_text", "supplier_node_id", "inn", "source_url"]):
                return False
            if row.get("annotation_status") != "completed":
                return False
            session["passages"][row["passage_id"]].update(row, work_status="with_facts" if row.get("facts") else "no_relevant_facts")
        return not validate_session(session, passages, catalog)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def load_source_review(path: Path = SOURCE_REVIEW) -> list[dict]:
    return list(csv.DictReader(path.open(encoding="utf-8")))


def visible_source_reviews(rows: list[dict], evaluation_ids: set[str], blind_complete: bool) -> tuple[list[dict], list[dict]]:
    if blind_complete:
        return list(rows), []
    visible, hidden = [], []
    for row in rows:
        if row.get("passage_id") and row["passage_id"] in evaluation_ids:
            hidden.append(row)
        else:
            visible.append(row)
    return visible, hidden


def apply_source_decision(session: dict, fact_id: str, decision: str, reviewer: str, review_date: str, notes: str) -> dict:
    if decision not in REVIEW_DECISIONS:
        raise ValueError("Review decision is not allowed")
    updated = json.loads(json.dumps(session))
    updated.setdefault("source_review", {})
    if not decision:
        updated["source_review"].pop(fact_id, None)
        return updated
    updated["source_review"][fact_id] = {
        "review_decision": decision,
        "reviewer": reviewer,
        "review_date": review_date,
        "notes": notes,
    }
    return updated


def export_source_review(rows: list[dict], session: dict, evaluation_ids: set[str], blind_complete: bool) -> list[dict]:
    visible, _hidden = visible_source_reviews(rows, evaluation_ids, blind_complete)
    decisions = session.get("source_review") or {}
    exported = []
    for row in visible:
        saved = decisions.get(row.get("fact_id"), {})
        copied = dict(row)
        copied["reviewer"] = saved.get("reviewer", "")
        copied["review_date"] = saved.get("review_date", "")
        copied["review_decision"] = saved.get("review_decision", "")
        if saved.get("notes"):
            copied["notes"] = saved["notes"]
        exported.append(copied)
    return exported
