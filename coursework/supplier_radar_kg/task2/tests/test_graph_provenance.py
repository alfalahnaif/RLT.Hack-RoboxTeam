"""Provenance and frozen-file checks."""
from __future__ import annotations

import hashlib
from pathlib import Path

TASK2 = Path(__file__).resolve().parents[1]
HOLDOUT = {
    "holdout_predictions.jsonl": "d12e0bacd41ca6a104f3d7ade3e3d8e5962b9a2162f88e80c97d5fab79e6deb6",
    "holdout_category_links.jsonl": "7b6d327852dfd1694216fa9033b4c10df1be2db854113c960223409a03689de0",
}


def test_held_out_predictions_remain_frozen():
    folder = TASK2 / "data" / "extraction_v2"
    for name, digest in HOLDOUT.items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest


def test_task1_manifest_hash_is_unchanged():
    manifest = TASK2.parent / "task1" / "graph" / "graph_manifest.json"
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == "8aa3b1ea87499ccd9ab014f0569269d0890cd6f54cc09aea66f2416f01737c83"


def test_supplier_nodes_are_reused_from_the_frozen_sample():
    text = (TASK2 / "data" / "top10" / "top10_suppliers.csv").read_text(encoding="utf-8")
    assert "6b72174e-139d-5e49-ac48-334148b1d51b" in text
    assert "1efcf4ac-c05f-5be6-8bdd-dd3ce8af27fe" in text
