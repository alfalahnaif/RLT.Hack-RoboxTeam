#!/usr/bin/env python3
"""Judge cached Gate 4 search hits and page snapshots without using the network."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from discovery_lib import CONFIG_PATH, WEB, load_config, load_frozen_suppliers, render_judgement, write_bundle


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--web-dir", type=Path, default=WEB)
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        suppliers = load_frozen_suppliers(config)
        web = args.web_dir
        collection = json.loads((web / "collection.json").read_text(encoding="utf-8"))
        hits = load_jsonl(web / "search_results.jsonl")
        pages = load_jsonl(web / "snapshots" / "pages.jsonl")
        write_bundle(web, render_judgement(suppliers, hits, pages, collection, config))
    except Exception as exc:
        print(f"Identity verification failed: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
