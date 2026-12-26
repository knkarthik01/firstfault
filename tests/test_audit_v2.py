from firstfault import audit_v2 as V
from firstfault import generator as G
from firstfault.scoring import score


def test_v2_reproducible_and_separate():
    a = V.build(24)
    b = V.build(24)
    assert G.dataset_hash(a) == G.dataset_hash(b)
    assert all(i.meta["synthetic"] and i.meta["split"] == V.SPLIT for i in a)
    assert all(score(V.adapted_oracle(i), i)["joint"] for i in a)
    assert any(i.meta["gold"]["cause"] == "storage_service"
               and i.meta["variant"] in {"order_swap", "link_swap", "missing_evidence"}
               for i in a)
    for i in a:
        if i.meta["template"] in {"mem_yarn", "preempted"}:
            assert all(e.template_id != "net.connect_timeout" for e in i.events)
