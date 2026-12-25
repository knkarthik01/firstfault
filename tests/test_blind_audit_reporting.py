"""Synthetic fixtures for the report code only, not research observations."""
import importlib.util
from pathlib import Path

import pytest

from firstfault import generator as G

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/analyze_blind_audit.py"
spec = importlib.util.spec_from_file_location("blind_audit_reporting", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_kappa():
    assert mod.kappa(["a", "b"], ["a", "b"]) == 1
    assert mod.kappa(["a", "b"], ["b", "a"]) == -1
    assert mod.kappa(["a"], ["a"]) is None
    assert mod.kappa([], []) is None


def test_empty_and_duplicate_reviews():
    items = G.build(G.TEST_TEMPLATES, 12, 388, "test")
    result = mod.analyze(items, [])
    assert result["status"] == "no human reviews"
    assert result["reviewers"] == {}
    inc = mod.audit.sample(items, 50, 388)[0]
    g = inc.meta["gold"]
    row = {
        "reviewer": "TEST_FIXTURE",
        "item": "A01",
        "incident_id": inc.incident_id,
        "dataset_sha256": G.dataset_hash(items),
        "revealed": True,
        "blind_first_fault": g["first_fault"][0],
        "blind_cause": g["cause"],
        "answers": {q: "?" for q in mod.QUESTIONS},
    }
    result = mod.analyze(items, [row, {**row, "reviewer": "TEST_FIXTURE_2"}])
    assert result["reviewers"]["TEST_FIXTURE"]["joint_match"] == 1
    assert result["pairs"][0]["same_diagnosis"] == 1
    with pytest.raises(ValueError, match="duplicate"):
        mod.analyze(items, [row, row])
    with pytest.raises(ValueError, match="dataset"):
        mod.analyze(items, [{**row, "dataset_sha256": "other"}])
