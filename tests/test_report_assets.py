import json

import pytest

from firstfault import analyze, gate, harness, report_assets
from firstfault.charts import load_results


def test_report_tables_match_rescored_gate_predictions(tmp_path):
    pytest.importorskip("sklearn")
    gate_dir, out = tmp_path / "gate", tmp_path / "report"
    gate.run(14, 388, str(gate_dir))
    assert report_assets.main(["--gate", str(gate_dir), "--out", str(out), "--no-figures"]) == 0
    _, values, counts = load_results(gate_dir)
    baselines = (out / "tables" / "baselines.tex").read_text(encoding="utf-8")
    oracle = " & ".join(f"{100 * sum(values[('Structure oracle', v)]) / counts[v]:.0f}" for v in gate.VARIANTS)
    assert f"Structure oracle & {oracle} \\\\" in baselines
    benchmark = (out / "tables" / "benchmark.tex").read_text(encoding="utf-8")
    assert f"\\textbf{{Total}} & {sum(counts.values())}" in benchmark
    assert "Placeholder" in (out / "tables" / "models.tex").read_text(encoding="utf-8")
    assert (out / "main.tex").exists() and (out / "prompts" / "P2.md").exists()


def test_model_tables_come_from_analysis_results(tmp_path):
    pytest.importorskip("sklearn")
    gate_dir, run, ana, out = (tmp_path / d for d in ("gate", "run", "analysis", "report"))
    gate.run(14, 388, str(gate_dir))
    assert harness.main(["--split", "dev", "--n-base", "2", "--model", "mock", "--formats", "F2",
                         "--prompts", "P1", "P2", "--out", str(run)]) == 0
    assert analyze.main([str(run), "--out", str(ana)]) == 0
    assert report_assets.main(["--gate", str(gate_dir), "--analysis", str(ana), "--out", str(out),
                               "--no-figures", "--example-runs", str(run), "--preliminary", "Dev only."]) == 0
    example = (out / "tables" / "example.tex").read_text(encoding="utf-8")
    assert "tab:example" in example and "gold" in example and "Dev only." in example
    res = json.loads((ana / "results.json").read_text(encoding="utf-8"))
    models = (out / "tables" / "models.tex").read_text(encoding="utf-8")
    orig = res["configs"]["dev|mock|F2|P1|0"]["original"]["joint"]
    assert f"mock, P1 (dev) & {orig:.0f}\\,{{\\scriptsize[" in models
    lo, hi = res["configs"]["dev|mock|F2|P1|0"]["original"]["joint_ci"]
    assert f"[{lo:.0f}, {hi:.0f}]" in models
    comparisons = (out / "tables" / "comparisons.tex").read_text(encoding="utf-8")
    c = res["comparisons"]["dev|mock|3. original vs red herring (F2, P1)"]
    assert f"3. original vs red herring & H3 & {c['n']} & {c['a']:.0f} & {c['b']:.0f} &" in comparisons
    full = (out / "tables" / "full.tex").read_text(encoding="utf-8")
    assert f"mock, F2, P1 (dev) & {orig:.0f} &" in full
    assert "Placeholder" not in models
    behavior = (out / "tables" / "behavior.tex").read_text(encoding="utf-8")
    flip = res["configs"]["dev|mock|F2|P1|0"]["red_herring"]["flip"]
    invalid = res["summary"]["dev|mock|F2|P1|0"]["invalid"]
    row = next(line for line in behavior.splitlines() if line.startswith("mock, P1 (dev) & "))
    cells = row.rstrip(" \\").split(" & ")
    assert cells[4] == f"{flip:.0f}" and cells[-1] == f"{invalid:.0f}"
    line = (out / "tables" / "line.tex").read_text(encoding="utf-8")
    row = next(r for r in line.splitlines() if r.startswith("mock, P1 (dev) & ")).rstrip(" \\").split(" & ")
    assert row[1] == f"{res['configs']['dev|mock|F2|P1|0']['original']['line']:.0f}"
    ct = res["summary"]["dev|mock|F2|P1|0"]["said_cant_tell"]["cant_tell"]
    assert row[-1] == (f"{ct['k']}/{ct['n']}" if ct["n"] else "--")
    outcomes = (out / "tables" / "outcomes.tex").read_text(encoding="utf-8")
    o = res["configs"]["dev|mock|F2|P1|0"]["original"]["outcomes"]
    assert "tab:outcomes" in outcomes and f"Original & {o['right']:.0f} & {o['event_only']:.0f} &" in outcomes
    assert "tab:ess" in (out / "tables" / "ess.tex").read_text(encoding="utf-8")


def test_paper_figures_draw_from_analysis_results(tmp_path):
    pytest.importorskip("matplotlib")
    from firstfault import paper_figures
    run, ana, figs = tmp_path / "run", tmp_path / "analysis", tmp_path / "figures"
    assert harness.main(["--split", "dev", "--n-base", "2", "--model", "mock", "--formats", "F2",
                         "--prompts", "P1", "P2", "--out", str(run)]) == 0
    assert analyze.main([str(run), "--out", str(ana)]) == 0
    assert paper_figures.main(["--analysis", str(ana), "--out", str(figs)]) == 0
    for name in ("accuracy", "analysis", "landscape"):
        assert (figs / f"{name}.pdf").read_bytes().startswith(b"%PDF")
