#!/usr/bin/env python3
"""Fetch the fixed identity-review URLs and judge them offline from that text.

This does not search the web and does not rewrite Gate 4 or Gate 4B.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from discovery_v2_lib import load_frozen_suppliers, load_config, write_bundle
from identity_review_lib import (
    FINAL, GATE4_MANIFEST, GATE4B_MANIFEST, collect_leads, load_baseline, load_json, render_review, review,
)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=FINAL)
    args = parser.parse_args(argv)
    try:
        suppliers = load_frozen_suppliers(load_config())
        from app.enrichment.providers import HttpFetcher
        fetcher = HttpFetcher(timeout=20, min_interval=1.0)
        try:
            pages = collect_leads(suppliers, fetcher, lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        finally:
            fetcher.close()
        judged = review(suppliers, load_baseline(), pages)
        write_bundle(args.output_dir, render_review(suppliers, pages, judged, load_json(GATE4_MANIFEST), load_json(GATE4B_MANIFEST)))
    except Exception as exc:
        print(f"Identity review failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
