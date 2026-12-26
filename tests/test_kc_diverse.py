from collections import Counter

from firstfault import baselines as B, generator as G, kc, kc_diverse as D


def test_diverse_constructions_have_known_causes_and_match_nonfetch_events():
    items = D.build(12)
    assert G.dataset_hash(items) == G.dataset_hash(D.build(12))
    assert len(items) == 36
    assert set(Counter(i.meta["template"] for i in items).values()) == {6}
    assert len({i.meta["template"] for i in items}) == 6
    for j in range(0, len(items), 3):
        original, swap, alive = items[j:j+3]
        assert [i.meta["variant"] for i in (original, swap, alive)] == kc.VARIANTS
        assert {original.meta["gold"]["cause"], swap.meta["gold"]["cause"]} == {"memory", "process_lost"}
        assert alive.meta["gold"]["cause"] == "network"
        assert kc.gold_uids(original).isdisjoint(kc.gold_uids(swap))

        def facts(inc):
            return {e.attrs["uid"]: (e.host, e.ts, e.message) for e in inc.events
                    if e.template_id not in B.FETCH_KEYS}
        assert facts(original) == facts(swap) == facts(alive)
        for inc in (original, swap, alive):
            ans = B.oracle(inc, {e.event_id: e.attrs["v"] for e in inc.events})
            assert kc.judge(ans, inc)["joint"]
            assert inc.meta["synthetic"] and inc.meta["split"] == D.SPLIT
