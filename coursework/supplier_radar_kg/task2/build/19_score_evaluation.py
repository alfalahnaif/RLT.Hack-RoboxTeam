#!/usr/bin/env python3
"""Score only validated, frozen human gold; preserve the original Gate 8A package."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scientific_evaluation import main
if __name__ == "__main__":
    raise SystemExit(main())
