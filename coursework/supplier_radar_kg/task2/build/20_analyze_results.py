#!/usr/bin/env python3
"""Reproduce scored error records from validated frozen human gold, without editing v2."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scientific_evaluation import main
if __name__ == "__main__":
    raise SystemExit(main())
