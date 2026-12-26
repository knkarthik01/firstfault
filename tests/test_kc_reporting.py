import json

import pytest

from firstfault import kc, harness


def test_kc_pair_denominators():
    items = kc.build(2, 388)
    by_id = {i.incident_id: i for i in items}
    # One full correct pair and a different base with only its original.
    selected = items[:2] + [items[3]]
    answers = {i.incident_id: {"joint": True, "strict": True, "valid": True,
                               "uid": next(iter(kc.gold_uids(i))), "cause": True}
               for i in selected}
    result = kc.summarize(answers, by_id)
    assert result["paired_counts"]["cause_swap"]["n"] == 1
    assert result["paired_counts"]["cause_swap"]["correct"] == 1
    assert result["paired_counts"]["alive_swap"]["n"] == 0
    assert result["paired_counts"]["alive_swap"]["ci95"] is None


def test_kc_rejects_wrong_dataset_and_duplicate_successes(tmp_path):
    run = tmp_path / "run"
    assert harness.main(["--split", "kc", "--n-base", "1", "--model", "mock", "--out", str(run)]) == 0
    with pytest.raises(ValueError, match="requested kc dataset"):
        kc.models_report([run], "wrong")
    lines = (run / "outputs.jsonl").read_text().splitlines()
    table, results = kc.models_report([run])
    report = next(iter(results.values()))
    assert report["planned_items"] == report["observed_items"] == 3
    assert report["paired_counts"]["cause_swap"]["n"] == 1
    (run / "outputs.jsonl").write_text("\n".join(lines + [lines[0]]) + "\n")
    with pytest.raises(ValueError, match="duplicate successful"):
        kc.models_report([run])


def test_kc_reports_zero_observed_configs_and_rejects_wrong_prompt(tmp_path):
    run = tmp_path / "run"
    assert harness.main(["--split", "kc", "--n-base", "1", "--model", "mock", "--out", str(run)]) == 0
    outputs = run / "outputs.jsonl"
    original = outputs.read_text()
    outputs.unlink()
    _, result = kc.models_report([run])
    row = next(iter(result.values()))
    assert row["planned_items"] == 3 and row["observed_items"] == 0
    rows = [json.loads(line) for line in original.splitlines()]
    rows[0]["user_sha256"] = "tampered"
    outputs.write_text("".join(json.dumps(r) + "\n" for r in rows))
    with pytest.raises(ValueError, match="prompt hash mismatch"):
        kc.models_report([run])
