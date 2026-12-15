"""Actual multilingual-e5-small inference. Skipped unless RUN_E5=1."""
from __future__ import annotations

import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
import semantic_encoder

pytestmark = pytest.mark.skipif(os.environ.get("RUN_E5") != "1", reason="Set RUN_E5=1 to load multilingual-e5-small")


def test_real_model_encodes_russian_with_dimension_384():
    result = semantic_encoder.smoke_test()
    assert result["executed"] is True
    assert result["dimension"] == 384
    assert result["device"] == "cpu"
    assert result["revision"] == semantic_encoder.REVISION
    assert 0.99 <= result["norm"] <= 1.01
