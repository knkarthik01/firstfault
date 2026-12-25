"""The analyses added after the test run (decision 0013): the decomposition, the knowable split, the audit
sensitivity rows, the text-only baseline S1, and the known-cause counterfactual split."""

import collections
from dataclasses import replace

from sysreason.events import Incident

from firstfault import analyze, harness, kc
from firstfault import baselines as B
from firstfault import generator as G
from firstfault.scoring import score


def _mock_run(tmp_path, n_base=4):
    out = tmp_path / "run"
    assert harness.main(["--split", "dev", "--n-base", str(n_base), "--model", "mock", "--formats", "F2",
                         "--prompts", "P1", "--out", str(out)]) == 0
    return analyze.report([out])


def test_decomposition_counts_nest_and_match_the_registered_scores(tmp_path):
    _, results = _mock_run(tmp_path)
    dec = results["decomposition"]["dev|mock|F2|P1|0"]
    reg = results["configs"]["dev|mock|F2|P1|0"]
    for v, d in dec.items():
        if v == "abstention":
            continue
        assert d["n"] >= d["valid"] >= d["event"] >= d["cause_given_event"]
        assert abs(100 * d["cause_given_event"] / d["n"] - reg[v]["joint"]) < 1e-6    # right event and cause = joint
    a = dec["abstention"]
    assert a["said_when_gold_cant_tell"] <= a["gold_cant_tell"] and a["said_and_right"] <= a["said"]


def test_knowable_split_partitions_the_swap_pairs(tmp_path):
    _, results = _mock_run(tmp_path, 6)
    reg = results["configs"]["dev|mock|F2|P1|0"]
    for v, k in results["knowable"]["dev|mock|F2|P1|0"].items():
        n = k["known"]["n"] + k["cant_tell"]["n"]
        paired = k["known"]["paired"] + k["cant_tell"]["paired"]
        assert abs(100 * paired / n - reg[v]["paired"]) < 1e-6
        for kind in ("known", "cant_tell"):
            assert k[kind]["paired"] <= k[kind]["original_right"]


def test_sensitivity_rows_exist_for_each_finding(tmp_path):
    text, results = _mock_run(tmp_path, 8)
    assert "## Exploratory: sensitivity to the audit's findings" in text
    s = results["sensitivity"]["dev|mock|F2|P1|0"]
    assert "swap_source_silent" in s and "h4_generic_message" in s


def test_s1_reads_only_text_and_solves_dev_and_test_stories():
    # S1 never sees template ids or parsed values: blank them and it gives the same answers
    for templates, split in ((G.DEV_TEMPLATES, "dev"), (G.TEST_TEMPLATES, "test")):
        for inc in G.build(templates, 12, 7, split):
            a = B.s1_trace_back(inc)
            assert score(a, inc)["joint"], inc.incident_id
            blind = Incident(inc.incident_id, [replace(e, template_id="", attrs={}) for e in inc.events],
                             links=inc.links, meta=inc.meta)
            b = B.s1_trace_back(blind)
            assert (a.first_fault, a.cause) == (b.first_fault, b.cause)


def test_kc_split_is_deterministic_and_every_cause_is_known():
    items = kc.build(10, 5)
    assert G.dataset_hash(items) == G.dataset_hash(kc.build(10, 5))
    by_base = collections.defaultdict(dict)
    for inc in items:
        assert inc.meta["synthetic"] is True and inc.meta["split"] == "kc"
        assert inc.meta["gold"]["cause"] in {"memory", "process_lost", "network"}
        by_base[inc.meta["base_id"]][inc.meta["variant"]] = inc
    for vs in by_base.values():
        assert set(vs) == set(kc.VARIANTS)
        o, c = vs["original"], vs["cause_swap"]
        assert o.meta["gold"]["cause"] != c.meta["gold"]["cause"]
        assert vs["alive_swap"].meta["gold"]["cause"] == "network"
        # only the fetch lines (which machine was read) differ between the original and the cause swap
        diff = [(a.message, b.message) for a, b in zip(o.timeline(), c.timeline()) if a.message != b.message]
        assert diff and all("Failed to get block" in a or "FetchFailed" in a for a, _ in diff)


def test_kc_scores_the_oracle_and_s1_perfect_and_the_first_error_rule_never_paired():
    items = kc.build(12, 5)
    by_id = {i.incident_id: i for i in items}
    for name, fn in (("S1", B.s1_trace_back), ("oracle", lambda i: B.oracle(i, {e.event_id: e.attrs["v"] for e in i.events}))):
        s = kc.summarize({i.incident_id: kc.judge(fn(i), i) for i in items}, by_id)
        assert s["paired"] == {"cause_swap": 100.0, "alive_swap": 100.0}, name
    r1 = kc.summarize({i.incident_id: kc.judge(B.r1_first_error(i), i) for i in items}, by_id)
    assert r1["paired"]["cause_swap"] == 0.0


def test_harness_builds_the_kc_split():
    items = harness.build_items("kc", 4, 5, None)
    assert len(items) == 12 and G.dataset_hash(items) == G.dataset_hash(kc.build(4, 5))
