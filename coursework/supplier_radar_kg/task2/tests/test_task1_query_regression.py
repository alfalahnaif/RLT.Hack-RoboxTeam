"""Q1–Q3 recomputed from the frozen graph must match the saved files byte for byte."""
from __future__ import annotations

from pathlib import Path
import sys

TASK1 = Path(__file__).resolve().parents[2] / "task1"
sys.path.insert(0, str(TASK1 / "demo"))
from data_loader import load_graph, sha256
from query_engine import QueryEngine, csv_bytes

FROZEN = {"q1": "d5c0534b8c910c4bea181df4f200af9a3a581ab1e438ca7828d923b56b519646",
          "q2": "a80d250405f2ce6e30474555953f7a0bd434da21dcdb45ab01673ad6038e64cb",
          "q3": "e53b4e89ab3fa2fd3d275e11f6f2be72f989aa08333e76c9d88bdde8b20764d3"}


def test_q1_q3_match_the_frozen_results():
    engine = QueryEngine(load_graph())
    frames = {"q1": engine.suppliers_by_category(), "q2": engine.supplier_customer_category(), "q3": engine.repeated_supplier_evidence()}
    for name, frame in frames.items():
        digest = sha256(csv_bytes(frame))
        saved = sha256((TASK1 / "results" / f"{name}_results.csv").read_bytes())
        assert digest == saved == FROZEN[name]
