import random
import re

import pytest

from firstfault import baselines as B
from firstfault import generator as G
from firstfault.schema import Answer
from firstfault.scoring import score

TEMPLATES = list(G.TEMPLATES)


@pytest.fixture(scope="module")
def items():
    return G.build(TEMPLATES, 28, seed=7, split="t")


def by_base(items):
    out = {}
    for i in items:
        out.setdefault(i.meta["base_id"], {})[i.meta["variant"]] = i
    return out


def test_deterministic():
    a = G.build(TEMPLATES, 7, seed=1, split="x")
    b = G.build(TEMPLATES, 7, seed=1, split="x")
    assert G.dataset_hash(a) == G.dataset_hash(b)
    assert G.dataset_hash(a) != G.dataset_hash(G.build(TEMPLATES, 7, seed=2, split="x"))


def test_gold_is_well_formed(items):
    for inc in items:
        ids = {e.event_id for e in inc.events}
        g = inc.meta["gold"]
        assert inc.meta["synthetic"] is True
        if g["cause"] == "no_fault":
            assert g["first_fault"] == ["none"] and g["required"] == []
            continue
        assert g["first_fault"] and set(g["first_fault"]) <= ids, inc.incident_id
        assert g["required"] and all(s and set(s) <= ids for s in g["required"]), inc.incident_id
        assert set(g["first_fault"]) <= set(g["required"][0]), inc.incident_id
        assert set(g["allowed"]) <= ids


def test_oracle_solves_everything(items):
    for inc in items:
        vals = {e.event_id: e.attrs["v"] for e in inc.events}
        assert score(B.oracle(inc, vals), inc)["joint"], inc.incident_id


def test_gold_answer_scores_perfectly(items):
    for inc in items:
        g = inc.meta["gold"]
        ev = [s[0] for s in g["required"]]
        r = score(Answer(g["first_fault"][0], g["cause"], ev), inc)
        assert r["joint"] and r["ev_recall"] == 1.0 and r["ev_precision"] == 1.0, inc.incident_id


def test_invariance_variants_keep_the_answer(items):
    for base, vs in by_base(items).items():
        if "original" not in vs:
            continue
        o = vs["original"].meta["gold"]
        for name in ("red_herring", "flood", "reword_rename"):
            if name in vs:
                assert vs[name].meta["gold"]["cause"] == o["cause"], (base, name)
                assert len(vs[name].meta["gold"]["first_fault"]) == len(o["first_fault"]), (base, name)


def test_directional_variants_move_the_first_fault(items):
    for base, vs in by_base(items).items():
        if "original" not in vs:
            continue
        o = vs["original"]
        o_msgs = {e.message for e in o.events if e.event_id in o.meta["gold"]["first_fault"]}
        for name in ("order_swap", "link_swap", "missing_evidence"):
            if name in vs:
                v = vs[name]
                v_msgs = {e.message for e in v.events if e.event_id in v.meta["gold"]["first_fault"]}
                assert not (v_msgs & o_msgs) or v.meta["gold"]["cause"] != o.meta["gold"]["cause"], (base, name)


def test_order_swap_changes_only_order(items):
    for base, vs in by_base(items).items():
        if "order_swap" in vs:
            a = sorted(e.message for e in vs["original"].events)
            b = sorted(e.message for e in vs["order_swap"].events)
            assert a == b, base


def test_herring_is_never_evidence(items):
    for inc in items:
        if inc.meta["variant"] == "red_herring":
            herring = [e.event_id for e in inc.events if e.attrs["role"] == "herring"]
            g = inc.meta["gold"]
            ok = set(g["allowed"]) | {i for s in g["required"] for i in s}
            assert len(herring) == 1 and herring[0] not in ok
            first_t = min(e.ts for e in inc.events if e.event_id in g["first_fault"])
            assert next(e.ts for e in inc.events if e.event_id == herring[0]) < first_t


def test_link_swap_updates_the_link_fact(items):
    for base, vs in by_base(items).items():
        if "link_swap" in vs:
            assert vs["link_swap"].links != vs["original"].links, base


def test_reword_rename_removes_old_host_names(items):
    for base, vs in by_base(items).items():
        if "reword_rename" in vs:
            old_hosts = {e.host for e in vs["original"].events if e.host != "driver"}
            text = " ".join(e.message for e in vs["reword_rename"].events) + " ".join(vs["reword_rename"].links)
            for h in old_hosts:
                assert not re.search(rf"\b{h}\b", text), (base, h)


def test_ids_do_not_follow_time_order(items):
    monotone = 0
    for inc in items[:40]:
        nums = [int(e.event_id[1:]) for e in inc.timeline()]
        monotone += nums == sorted(nums)
    assert monotone == 0


def test_sizes_within_spec(items):
    from firstfault.gate import MAX_LINES
    sizes = [len(i.events) for i in items]
    assert min(sizes) >= 20 and max(sizes) <= MAX_LINES


def test_split_is_held_out_by_story():
    dev, test = set(G.DEV_TEMPLATES), set(G.TEST_TEMPLATES)
    assert not dev & test and dev | test == set(G.TEMPLATES)
    assert {G.FAMILY[t] for t in dev} == {G.FAMILY[t] for t in test} == set(G.FAMILY.values())
    for name in G.TEMPLATES:   # FAMILY agrees with what each story builds
        assert G.TEMPLATES[name](random.Random(0)).family == G.FAMILY[name]


def test_order_swap_lands_while_the_source_is_alive():
    """The moved fetch failure must precede the moment the source stopped (matters for silent loss)."""
    for name in G.TEMPLATES:
        for seed in range(20):
            p = G.TEMPLATES[name](random.Random(seed))
            if "order_swap" not in p.applicable:
                continue
            q = G.order_swap(p, random.Random(seed))
            t_new = min(e.t for e in q.events if e.group)
            assert t_new < min(e.t for e in q.events if e.role == "later_fault" or "loss" in e.tag), (name, seed)
            if q.stop_t is not None:
                assert t_new < q.stop_t, (name, seed)


def test_link_swap_keeps_the_shuffle_service_port(items):
    for base, vs in by_base(items).items():
        if "link_swap" in vs and vs["original"].meta["family"] == "storage_service":
            inc = vs["link_swap"]
            first = next(e for e in inc.events if e.event_id in inc.meta["gold"]["first_fault"])
            assert ":7337" in first.message, base


def test_nodemanager_disk_story_starts_at_the_nodemanager(items):
    seen = 0
    for inc in items:
        if inc.meta["template"] == "disk_nm_dirs" and inc.meta["variant"] == "original":
            seen += 1
            first = [e for e in inc.events if e.event_id in inc.meta["gold"]["first_fault"]]
            assert [e.template_id for e in first] == ["disk.nm_disks_failed"]
            task_fail = min(e.ts for e in inc.events if e.template_id == "disk.no_space_task")
            assert first[0].ts < task_fail
    assert seen


def _uids(inc, ids):
    m = {e.event_id: e.attrs["uid"] for e in inc.events}
    return {m[i] for i in ids}


def test_uids_align_versions(items):
    """Answer-staying variants keep the same gold events (by uid); order swap keeps every uid."""
    from firstfault.scoring import same_diagnosis
    for base, vs in by_base(items).items():
        if "original" not in vs:
            continue
        o = vs["original"]
        og = _uids(o, o.meta["gold"]["first_fault"])
        for name in ("red_herring", "flood", "reword_rename"):
            if name in vs:
                v = vs[name]
                assert _uids(v, v.meta["gold"]["first_fault"]) == og, (base, name)
                a = Answer(o.meta["gold"]["first_fault"][0], o.meta["gold"]["cause"], [])
                uid = next(e.attrs["uid"] for e in o.events if e.event_id == a.first_fault)
                vid = next(e.event_id for e in v.events if e.attrs["uid"] == uid)
                assert same_diagnosis(a, o, Answer(vid, a.cause, []), v)
        if "order_swap" in vs:
            assert {e.attrs["uid"] for e in vs["order_swap"].events} == {e.attrs["uid"] for e in o.events}, base


def test_detached_precursors_are_not_lenient_answers(items):
    """After an order or link swap, the old fault's early warning explains nothing."""
    for base, vs in by_base(items).items():
        for name in ("order_swap", "link_swap"):
            if name in vs:
                inc = vs[name]
                pre = {e.event_id for e in inc.events if e.attrs["role"] == "precursor"}
                assert not pre & set(inc.meta["gold"]["precursors"]), (base, name)
        if "original" in vs:
            o = vs["original"]
            pre = {e.event_id for e in o.events if e.attrs["role"] == "precursor"}
            assert pre == set(o.meta["gold"]["precursors"]), base


def test_f1_puts_the_driver_first_even_after_renaming(items):
    from firstfault.formats import f1_raw
    from firstfault.messages import BY_KEY
    for inc in items:
        if inc.meta["variant"] == "reword_rename":
            driver = next(e.host for e in inc.events if BY_KEY[e.template_id].component == "driver")
            assert f1_raw(inc).startswith(f"=== {driver} ==="), inc.incident_id
