from firstfault import generator as G, task_pairs_v2 as T
from firstfault.formats import f2_timeline, f3_timeline_links
from firstfault.scoring import score


def test_task_pair_invariants_and_independent_oracle():
    items = T.build(8)
    assert len(items) == 16
    assert G.dataset_hash(items) == G.dataset_hash(T.build(8))
    assert {i.meta["template"] for i in items} == {
        "different_indices_same_stage", "same_index_different_stages"
    }
    for a, b in zip(items[::2], items[1::2]):
        T.check_pair(a, b)
        assert a.meta["variant"] == "original"
        assert b.meta["variant"] == "task_swap"
        for i in (a, b):
            assert i.meta["synthetic"]
            assert i.meta["gold"]["cause"] == "disk"
            assert len({e.attrs["uid"] for e in i.events}) == len(i.events)
            assert score(T.task_oracle(i), i)["joint"]
            assert "task_link" not in f2_timeline(i)
            assert "task_link" not in f3_timeline_links(i)
            assert "root_cause" not in f2_timeline(i)
            assert all(e.ts < 100 for e in i.events)
            f = i.meta["factors"]
            if f["same_task_index"]:
                assert f["task_x"] == f["task_y"]
                assert f["stage_x"] != f["stage_y"]
            else:
                assert f["task_x"] != f["task_y"]
                assert f["stage_x"] == f["stage_y"]


def test_manuscript_table_caption_and_reference(monkeypatch):
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from render_manuscript_followup import table
    tex = table("Correct paired results.", "tab:v2-pairs", ["Method", "Count"], [["S1", "1/1"]])
    assert r"\caption{Correct paired results.}" in tex
    assert r"\label{tab:v2-pairs}" in tex
    assert tex.index(r"\caption") < tex.index(r"\label")
