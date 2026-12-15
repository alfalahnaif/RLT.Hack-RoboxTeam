#!/usr/bin/env python3
"""Collect Gate 5 passages from verified company websites only."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from corpus_lib import CORPUS, EVAL, assert_only_verified, build_passages, collect_pages, render_corpus, split_passages, verified_suppliers
from discovery_v2_lib import write_bundle
from identity_review_lib import FINAL


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outcomes", type=Path, default=FINAL / "supplier_outcomes.csv")
    parser.add_argument("--corpus-dir", type=Path, default=CORPUS)
    parser.add_argument("--evaluation-dir", type=Path, default=EVAL)
    args = parser.parse_args(argv)
    try:
        rows = list(csv.DictReader(args.outcomes.open(encoding="utf-8")))
        chosen = verified_suppliers(rows)
        from app.enrichment.providers import HttpFetcher
        fetcher = HttpFetcher(timeout=20, min_interval=1.0)
        try:
            pages = collect_pages(chosen, fetcher, lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        finally:
            fetcher.close()
        assert_only_verified(pages, {row["inn"] for row in chosen})
        passages = build_passages(pages)
        rendered = render_corpus(pages, passages, split_passages(passages))
        write_bundle(args.corpus_dir, {name: rendered[name] for name in ("pages.jsonl", "passages.jsonl", "corpus_manifest.json", "corpus_statistics.json")})
        write_bundle(args.evaluation_dir, {name: rendered[name] for name in ("annotation_template.csv", "split_manifest.json")})
    except Exception as exc:
        print(f"Corpus build failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
