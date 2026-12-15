"""Synthetic taxonomy checks. A similar code is not a code the website published."""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
import entity_linking_lib as linking
import extraction_lib as extraction


def test_cartridge_does_not_receive_a_26_20_code():
    config = extraction.load_config()
    claim = {"label": "картридж", "fact_id": "x", "supplier_node_id": "n", "inn": "1", "passage_id": "p",
             "source_url": "https://example.test", "span": "картридж", "split": "development"}
    linked = linking.link_claim(claim, config, [])
    assert linked["decision"] == "UNRESOLVED"
    assert linked["code"] == ""
    assert linked["fact_state"] != "STATED"


def test_semantic_model_is_not_claimed_when_unavailable():
    config = extraction.load_config()
    result = linking.link_mention("принтер", config)
    assert result["semantic_executed"] is False
    assert "not executed" in result["semantic_blocker"]


def test_printer_link_stays_inferred():
    config = extraction.load_config()
    result = linking.link_mention("принтер", config)
    assert result["code"].startswith("26.20")
    assert result["fact_state"] == "INFERRED"
