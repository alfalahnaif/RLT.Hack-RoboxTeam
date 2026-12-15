#!/usr/bin/env python3
"""Collect Brave search hits and public pages for the frozen Top 10.

This is the only network stage. Without BRAVE_SEARCH_API_KEY it writes an
explicit blocker and does not invent results.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from discovery_lib import (BLOCKER, CONFIG_PATH, WEB, collect, load_config, load_frozen_suppliers,
                           render_blocked, render_judgement, write_bundle)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--output-dir", type=Path, default=WEB)
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        suppliers = load_frozen_suppliers(config)
        if not os.environ.get(config["brave"]["env_var"]):
            write_bundle(args.output_dir, render_blocked(suppliers, config))
            print(BLOCKER, file=sys.stderr)
            return 2
        from app.enrichment.providers import HttpFetcher
        brave = config["brave"]
        fetcher = HttpFetcher(timeout=float(brave["timeout_seconds"]), min_interval=float(brave["min_interval_seconds"]))
        try:
            hits, pages, collection = collect(
                config, suppliers, os.environ, fetcher,
                lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
            write_bundle(args.output_dir, render_judgement(suppliers, hits, pages, collection, config))
        finally:
            fetcher.close()
    except Exception as exc:
        print(f"Website discovery failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
