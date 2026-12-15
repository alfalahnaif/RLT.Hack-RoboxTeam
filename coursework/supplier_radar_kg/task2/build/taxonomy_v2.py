"""26.20 taxonomy rows for Gate 6B.

Official titles stay separate from historical procurement phrases.
A historical phrase is evidence of how past lots were coded, not an official note.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from extraction_lib import normalize_text, sha256

TASK2 = Path(__file__).resolve().parents[1]
GRAPH = TASK2.parent / "task1" / "graph" / "nodes_okpd2_categories.csv"
INDEX = TASK2.parents[2] / "data" / "seed" / "okpd2_category_index.json"


def load_taxonomy() -> list[dict]:
    allowed = set()
    for row in csv.DictReader(GRAPH.open(encoding="utf-8")):
        if str(row["okpd2_code"]).startswith("26.20"):
            allowed.add(row["okpd2_code"])
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    by_code = {row["code"]: row for row in index["codes"]}
    rows = []
    for code in sorted(allowed):
        item = by_code.get(code)
        if not item or not item.get("name"):
            continue
        parents = []
        parent = item.get("parent")
        while parent and parent in by_code:
            parents.append({"code": parent, "name": by_code[parent].get("name") or ""})
            parent = by_code[parent].get("parent")
        phrases = item.get("phrases") or []
        historical = [phrase.get("text") or "" for phrase in phrases if phrase.get("text")]
        lexemes = sorted({token for phrase in phrases for token in (phrase.get("lexemes") or [])})
        official_lemmas = set((item.get("phrase_lemmas") or "").split())
        rows.append({
            "code": code,
            "name": item["name"],
            "parent": item.get("parent") or "",
            "parents": parents,
            "official_text": _official_text(code, item["name"], parents),
            "historical_phrases": historical,
            "enriched_text": _enriched_text(code, item["name"], parents, historical),
            "official_lemmas": official_lemmas,
            "historical_lexemes": set(lexemes),
            "normalized": item.get("normalized_name") or normalize_text(item["name"]),
        })
    if not rows:
        raise ValueError("No named 26.20 codes were found in the frozen graph")
    return rows


def _official_text(code: str, name: str, parents: list[dict]) -> str:
    parent = next((row["name"] for row in parents if row["name"]), "")
    return f"{name}. {parent}" if parent else name


def _enriched_text(code: str, name: str, parents: list[dict], phrases: list[str]) -> str:
    official = _official_text(code, name, parents)
    if not phrases:
        return official
    return official + ". " + "; ".join(phrases[:3])


def taxonomy_manifest(rows: list[dict]) -> dict:
    official = [{"code": row["code"], "name": row["name"], "parent": row["parent"]} for row in rows]
    return {
        "index_path": str(INDEX.relative_to(TASK2.parents[2])),
        "index_sha256": sha256(INDEX.read_bytes()),
        "graph_codes_path": str(GRAPH.relative_to(TASK2.parents[2])),
        "graph_codes_sha256": sha256(GRAPH.read_bytes()),
        "linked_codes": len(rows),
        "official_subset_sha256": sha256(json.dumps(official, ensure_ascii=False, sort_keys=True).encode()),
        "historical_phrases_are_official_notes": False,
        "official_explanatory_notes_in_index": False,
        "note": "The seed index stores official titles and observed procurement phrases. It does not store OKPD2 inclusion or exclusion notes.",
    }
