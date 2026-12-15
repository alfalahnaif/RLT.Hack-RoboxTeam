#!/usr/bin/env python3
"""Judge the cached Gate 4B collection without using the network."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from discovery_v2_lib import CONFIG_PATH, WEB, load_cached, load_config, load_frozen_suppliers, load_gate4_manifest, render, write_bundle


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    parser.add_argument("--web-dir", type=Path, default=WEB)
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        suppliers = load_frozen_suppliers(config)
        collected = load_cached(args.web_dir)
        write_bundle(args.web_dir, render(suppliers, collected, config, load_gate4_manifest()))
    except Exception as exc:
        print(f"Identity verification failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
