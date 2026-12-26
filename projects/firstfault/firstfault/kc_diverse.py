"""Exploratory, independently seeded matched pairs with more failure-story compositions.

This is a construction check only, not an independent real-data test set. It
combines two memory mechanisms with three process-loss mechanisms, including
an explicit SIGTERM story. No v1 or kc builder is modified.
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import random
from pathlib import Path

from sysreason.events import write_jsonl

from . import generator as G, kc
from .schema import Answer

SPLIT = "kc_diverse_v2"
SEED = 20261225
N_BASE = 120
COMPOSITIONS = [(a, b) for a in ("yarn_memory", "jvm_oom")
                for b in ("preempted", "decommissioned", "sigterm")]


def fault_events(w, rng, ex, t, mechanism):
    host = w.execs[ex]
    if mechanism == "yarn_memory":
        return kc._kill(w, rng, ex, t, "memory")
    if mechanism == "preempted":
        return kc._kill(w, rng, ex, t, "process_lost")
    if mechanism == "jvm_oom":
        ev = [G.P("mem.jvm_oom", host, t, {"tid": w.next_tid(), "task": "7.0", "stage": f"{w.map_stage}.0"},
                  role="fault", chain=True, reveals=True)]
        ev += G._loss_lines(w, rng, ex, t + rng.uniform(.5, 2), "unknown", {},
                            lost_group=False, reveals=False)
    elif mechanism == "sigterm":
        ev = [G.P("proc.sigterm", host, t, role="fault", chain=True, reveals=True)]
        ev += G._loss_lines(w, rng, ex, t + rng.uniform(.5, 2), "unknown", {},
                            lost_group=False, reveals=False)
    elif mechanism == "decommissioned":
        # This is the original development story's non-migrated-block case.
        ev = [G.P("proc.decommissioned", w.driver, t, {"exec": ex, "host": host, "port": w.bm_port[host]},
                  role="fault", chain=True, reveals=True)]
        epoch = rng.randint(1, 9)
        tl = t + rng.uniform(2, 8)
        ev += [G.P("sym.executor_lost", w.driver, tl, {"exec": ex, "epoch": epoch},
                   role="symptom", chain=True),
               G.P("sym.shuffle_files_lost", w.driver, tl + .01, {"exec": ex, "epoch": epoch},
                   role="symptom", chain=True)]
    else:
        raise ValueError(mechanism)
    for e in ev:
        e.tag = f"{e.tag} fault:{ex}"
    return ev


def base_plan(rng, composition):
    w = G.make_world(rng)
    while len(w.execs) < 4:
        w = G.make_world(rng)
    x, y, reader, live = rng.sample(list(w.execs), 4)
    mx, my = composition
    if rng.random() < .5:
        mx, my = my, mx
    cx = "memory" if mx in ("yarn_memory", "jvm_oom") else "process_lost"
    cy = "memory" if my in ("yarn_memory", "jvm_oom") else "process_lost"
    tx, ty = rng.uniform(20, 30), rng.uniform(35, 42)
    if rng.random() < .5:
        tx, ty = ty, tx
    ev = G.chatter(rng, w, 0, max(tx, ty) + 20, stop={x: tx, y: ty})
    losses = fault_events(w, rng, x, tx, mx) + fault_events(w, rng, y, ty, my)
    ev += losses
    # Only fetch after all loss notices; use an immediate refusal for a dead
    # process, not a 120 s timeout inside a much shorter incident.
    fc, fv = G._fetch_chain(w, rng, reader, x, max(e.t for e in losses) + rng.uniform(2, 5),
                            "store.fetch_refused", first_slot=2)
    ev += fc
    links = [("block {block} was written by executor {exec}", {"block": fv["block"], "exec": x}),
             ("task {tid} on executor {exec} read block {block}",
              {"tid": fv["tid"], "exec": reader, "block": fv["block"]})]
    story = "+".join(composition)
    p = G.Plan("known_cause", story, cx, w, ev, links,
               {"victim": y, "reader": reader, "fault_machine": w.execs[x], "x": x, "y": y, "live": live},
               factors={"x_cause": cx, "y_cause": cy, "x_first": tx < ty,
                        "x_mechanism": mx, "y_mechanism": my, "composition": story})
    return p


def versions(plan):
    x, y, live = (plan.roles[k] for k in ("x", "y", "live"))
    for variant, src in zip(kc.VARIANTS, (x, y, live)):
        q = copy.deepcopy(plan)
        q.variant = variant
        kc._point_fetch_at(q, src)
        for e in q.events:
            owner = next((t.split(":", 1)[1] for t in e.tag.split() if t.startswith("fault:")), None)
            if owner is None:
                continue
            if owner == src:
                e.chain = True
                e.group = e.role == "fault"
                e.slot = 0 if e.group else 1
            else:
                e.group, e.slot, e.chain = False, None, False
                if e.role == "fault":
                    e.role = "unrelated_fault"
        fetch = sorted((e for e in q.events if e.tag == "fetch"), key=lambda e: e.t)
        if src == live:
            fetch[0].key = "net.no_route"  # immediate network error on a live host
            fetch[0].role, fetch[0].group, fetch[0].slot, fetch[0].reveals = "fault", True, 0, True
            for e in fetch[1:]:
                e.slot = 1
            q.cause = "network"
        else:
            q.cause = plan.factors["x_cause"] if src == x else plan.factors["y_cause"]
        yield q


def build(n_base=N_BASE, seed=SEED):
    rng = random.Random(f"{seed}:{SPLIT}")
    out = []
    for i in range(n_base):
        p = base_plan(rng, COMPOSITIONS[i % len(COMPOSITIONS)])
        # Ambient warnings may reference a chain host indirectly. Exclude
        # such additions here; the separate audit-v2 split varies distractors.
        for j, e in enumerate(p.events):
            e.uid = f"u{j}"
        base_id = f"{SPLIT}-{i:04d}-{p.template}"
        for variant in versions(p):
            inc = G.render(variant, rng, f"{base_id}-{variant.variant}")
            inc.meta.update(base_id=base_id, split=SPLIT, seed=seed)
            out.append(inc)
    return out


def report(items, dest):
    dest.mkdir(parents=True, exist_ok=True)
    write_jsonl(items, dest / "incidents.jsonl")
    text, result = kc.rules_report(items)
    predictions = result.pop("predictions")
    kc.write_jsonl_rows(predictions, dest / "predictions.jsonl")
    by_id = {i.incident_id: i for i in items}
    breakdown = collections.defaultdict(lambda: collections.defaultdict(dict))
    for row in predictions:
        inc = by_id[row["incident_id"]]
        breakdown[row["method"]][inc.meta["template"]][inc.incident_id] = kc.judge(Answer(**row["answer"]), inc)
    result["by_composition"] = {method: {story: kc.summarize(answers, by_id) for story, answers in stories.items()}
                                for method, stories in breakdown.items()}
    manifest = {"split": SPLIT, "seed": items[0].meta["seed"], "synthetic": True, "n_items": len(items),
                "n_base": len({i.meta["base_id"] for i in items}), "dataset_sha256": G.dataset_hash(items),
                "compositions": dict(collections.Counter(i.meta["template"] for i in items))}
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (dest / "results.json").write_text(json.dumps(result, indent=2, default=float) + "\n")
    (dest / "report.md").write_text("# Diverse known-cause construction pilot\n\n"
                                    "Synthetic compositions; no model or independent human result.\n\n"
                                    f"Items {len(items)}; hash {manifest['dataset_sha256']}\n\n{text}\n")
    print(text)
    return all(v == 100 for v in result["methods"]["Structure oracle"]["accuracy"].values())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--n-base", type=int, default=N_BASE)
    p.add_argument("--seed", type=int, default=SEED)
    a = p.parse_args()
    if a.n_base < 1:
        p.error("n-base must be positive")
    return 0 if report(build(a.n_base, a.seed), a.out) else 1


if __name__ == "__main__":
    raise SystemExit(main())
