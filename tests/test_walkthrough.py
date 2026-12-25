import json

import pytest

from firstfault import demo, gate
from firstfault.charts import load_results


def test_demo_writes_three_dev_inputs_without_model_calls(tmp_path):
    assert demo.main(["--out", str(tmp_path)]) == 0
    walkthrough = (tmp_path / "walkthrough.md").read_text(encoding="utf-8")
    assert "synthetic, dev split" in walkthrough
    for variant in ("original", "link_swap", "red_herring"):
        text = (tmp_path / f"{variant}.txt").read_text(encoding="utf-8")
        assert "Known facts:" in text
        assert "[E" in text


def test_saved_predictions_reproduce_report_and_reject_missing_rows(tmp_path):
    pytest.importorskip("sklearn")
    report, _ = gate.run(14, 388, str(tmp_path))
    _, values, counts = load_results(tmp_path)
    # Independently re-score serialized answers and compare every reported oracle cell.
    percentages = [f"{100 * sum(values[('Structure oracle', v)]) / counts[v]:.0f}%" for v in gate.VARIANTS]
    assert "| Structure oracle | " + " | ".join(percentages) + " |" in report
    path = tmp_path / "predictions.jsonl"
    rows = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(rows[:-1]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Incomplete"):
        load_results(tmp_path)


def test_charts_reject_changed_input_hash(tmp_path):
    pytest.importorskip("sklearn")
    gate.run(14, 388, str(tmp_path))
    path = tmp_path / "incidents.jsonl"
    rows = path.read_text(encoding="utf-8").splitlines()
    row = json.loads(rows[0])
    row["events"][0]["message"] += " changed"
    rows[0] = json.dumps(row)
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="hash differs"):
        load_results(tmp_path)


def test_overview_figure_draws_from_the_example_incident(tmp_path):
    pytest.importorskip("matplotlib")
    from firstfault import overview
    out = tmp_path / "overview.svg"
    assert overview.main(["--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8").lstrip().startswith("<?xml")
