"""Offline fixtures only: never call a paid endpoint."""
import importlib.util
import json
from pathlib import Path

import pytest
from firstfault import kc, harness

spec = importlib.util.spec_from_file_location(
    "run_frontier_bedrock", Path(__file__).resolve().parents[1] / "scripts/run_frontier_bedrock.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def make_dirs(tmp_path):
    for label in mod.MODELS:
        (tmp_path / label).mkdir()
    return tmp_path


def fixture_reply(*unused):
    return '{"first_fault":"none","cause":"no_fault","evidence":[]}', {
        "prompt_tokens": 200, "completion_tokens": 500
    }, "stop", "FIXTURE", "FIXTURE_MODEL"


def test_budget_and_failed_usage():
    label = next(iter(mod.MODELS))
    assert mod.charge(label, {"prompt_tokens": 100, "completion_tokens": 100}) == 468
    assert mod.reserve(label, "a", "b") > mod.charge(label, {"prompt_tokens": 100, "completion_tokens": 100})
    with pytest.raises(ValueError):
        mod.charge(label, {})
    with pytest.raises(ValueError):
        mod.charge(label, {"prompt_tokens": 100, "completion_tokens": mod.CAP + 1})


def test_matched_group_journal_and_resume(tmp_path):
    root = make_dirs(tmp_path)
    items = kc.build(2)
    smoke = mod.dev_items()
    meta = mod.plan(items, smoke, "FIXTURE")
    status, spent = mod.run(root, items, smoke, meta, "not-a-real-token", call=fixture_reply)
    assert status == "complete"
    reserves, settles, total = mod.read_ledger(root / "ledger.jsonl")
    assert len(reserves) == len(settles) == 14 and total == spent
    for label in mod.MODELS:
        rows = [json.loads(l) for l in (root / label / "outputs.jsonl").read_text().splitlines()]
        assert len(rows) == 6
        assert all(r["split"] == "kc" and r["model"] == label for r in rows)
        for row in rows:
            inc = next(i for i in items if i.incident_id == row["incident_id"])
            assert row["user_sha256"] == harness.sha(harness.build_prompt(inc, "F2", "P1")[1])
    def never(*unused):
        pytest.fail("completed calls must never be repeated")
    assert mod.run(root, items, smoke, meta, "fixture", call=never) == ("complete", spent)


def test_group_budget_stops_before_call(tmp_path, monkeypatch):
    root = make_dirs(tmp_path)
    items = kc.build(1)
    smoke = mod.dev_items()
    monkeypatch.setattr(mod, "BUDGET", 1)
    def never(*unused):
        pytest.fail("must not spend over budget")
    assert mod.run(root, items, smoke, mod.plan(items, smoke, "fixture"), "fixture", call=never) == ("budget_ceiling", 0)
    assert not (root / "ledger.jsonl").exists()


def test_ambiguous_failure_reserves_and_stops(tmp_path):
    root = make_dirs(tmp_path)
    items = kc.build(1)
    smoke = mod.dev_items()
    def failure(*unused):
        raise TimeoutError("fixture confidential error")
    status, spent = mod.run(root, items, smoke, mod.plan(items, smoke, "fixture"), "fixture", call=failure)
    assert status == "api_failure"
    r, s, total = mod.read_ledger(root / "ledger.jsonl")
    assert len(r) == len(s) == 1
    assert total == spent == next(iter(r.values()))["reserved_microusd"]
    assert "confidential error" not in (root / "ledger.jsonl").read_text()
    with pytest.raises(ValueError, match="Prior API failure"):
        mod.run(root, items, smoke, mod.plan(items, smoke, "fixture"), "fixture", call=fixture_reply)
