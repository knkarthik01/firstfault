import json

from firstfault import harness, show
from firstfault.analyze import load_run


def test_show_marks_changes_against_the_original_and_scores_like_the_analysis(tmp_path, capsys):
    out = tmp_path / "run"
    assert harness.main(["--split", "dev", "--n-base", "4", "--model", "mock", "--formats", "F2",
                         "--prompts", "P1", "--out", str(out), "--workers", "2"]) == 0
    _, by_id, rows = load_run(out)
    variants = {}
    for i in by_id.values():
        variants.setdefault(i.meta["base_id"], set()).add(i.meta["variant"])
    base = next(b for b, v in sorted(variants.items()) if {"red_herring", "missing_evidence"} <= v)
    assert show.main([base, "--runs", str(out), "--variants", "original", "red_herring", "missing_evidence"]) == 0
    text = capsys.readouterr().out
    original, herring, missing = text.split("\n\n" + base + " - ")[0], *text.split("\n\n" + base + " - ")[1:]
    assert "gold: first fault" in original and "\n+ " not in original
    assert "\n+ [" in "\n" + herring                         # the added line is marked
    assert "\n- deleted:" in "\n" + missing                  # the deleted evidence is shown and marked
    # Verdicts agree with the analysis's scores for the same replies.
    for variant, block in (("original", original), ("red_herring", herring)):
        inc = by_id[f"{base}-{variant}"]
        row = next(r for r in rows if r["incident_id"] == inc.incident_id)
        expected = "right" if row["scores"]["joint"] else ("invalid" if not row["scores"]["valid"] else "wrong")
        assert expected in block.split("replies (P1):")[1]


def test_show_refuses_an_unknown_incident(tmp_path, capsys):
    out = tmp_path / "run"
    out.mkdir()
    (out / "incidents.jsonl").write_text(json.dumps({"incident_id": "x", "events": [], "meta": {}}) + "\n",
                                         encoding="utf-8")
    try:
        show.main(["dev-9999-none", "--runs", str(out)])
    except SystemExit as e:
        assert e.code == 2
    else:
        raise AssertionError("expected a usage error")
