#!/usr/bin/env python3
"""Collect Gate 4B identity pages and website candidates.

This is the only Gate 4B network stage. Without BRAVE_SEARCH_API_KEY it reports
the blocker and leaves a completed collection in place.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from discovery_v2_lib import (
    BLOCKER, CONFIG_PATH, WEB, collect, collection_succeeded, load_config, load_frozen_suppliers,
    load_gate4_manifest, render, write_bundle,
)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--output-dir", type=Path, default=WEB)
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        suppliers = load_frozen_suppliers(config)
        if not os.environ.get(config["brave"]["env_var"]):
            print(BLOCKER, file=sys.stderr)
            if collection_succeeded(args.output_dir):
                return 2
            write_bundle(args.output_dir, render(suppliers, collect(config, suppliers, os.environ, None, lambda: ""), config, load_gate4_manifest()))
            return 2
        from app.enrichment.providers import HttpFetcher
        brave = config["brave"]
        fetcher = HttpFetcher(timeout=float(brave["timeout_seconds"]), min_interval=float(brave["min_interval_seconds"]))
        try:
            collected = collect(config, suppliers, os.environ, fetcher,
                                lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
            if collected.get("blocked") and collection_succeeded(args.output_dir):
                print(collected["blocker"], file=sys.stderr)
                return 2
            write_bundle(args.output_dir, render(suppliers, collected, config, load_gate4_manifest()))
        finally:
            fetcher.close()
    except Exception as exc:
        print(f"Website recovery failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
