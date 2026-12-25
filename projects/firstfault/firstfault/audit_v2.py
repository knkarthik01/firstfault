"""Independent audit-corrected synthetic split. Never mutates the v1 builder.

This is a construction pilot, not a human-validated new test benchmark: it
resamples the existing six test story families and fixes three audited defects.
ESS labels are interpreted with F3's explicit service-port fact.
"""
from __future__ import annotations

import argparse
import collections
import json
import random
from pathlib import Path

from sysreason.events import write_jsonl
from . import generator as G
from . import baselines as B
from .schema import Answer
from .scoring import score

SPLIT = "audit_v2"
SEED = 20261225
N_BASE = 120


def fix_base(plan):
    # A prompt 120-second timeout just after a kill is an audited realism flaw.
    if plan.template in ("mem_yarn", "preempted"):
        for e in plan.events:
            if e.tag == "fetch" and e.key == "net.connect_timeout":
                e.key = "store.fetch_refused"
    return plan


def fix_herring(plan):
    chain_hosts = {e.host for e in plan.events if e.chain}
    for e in plan.events:
        if e.role != "herring" or e.host not in chain_hosts or e.v.get("src_host") not in chain_hosts:
            continue
        # A connection error between two chain hosts is not necessarily benign.
        options = sorted(h for h in plan.world.hosts if h not in chain_hosts and h != e.host)
        if not options:
            raise ValueError("no non-chain endpoint for red herring")
        host = options[0]
        e.v.update(src_host=host, ip=plan.world.ip[host], port=plan.world.bm_port[host])
    return plan


def fix_flood(plan):
    if plan.family == "disk":
        for idx, e in enumerate(e for e in plan.events if "+dup" in e.uid):
            # Distinct artificial task indices rather than assigning many
            # different TIDs to the same task attempt.
            e.v["task"] = f"{1000 + idx}.0"
    return plan


def fix_ess_label(plan):
    # Scope: explicitly documented external shuffle service on 7337 in F3.
    if plan.cause == "cant_tell" and plan.variant in ("order_swap", "link_swap", "missing_evidence"):
        if any(e.group and e.key == "store.fetch_refused" and e.v.get("port") == G.ESS_PORT
               for e in plan.events) and any("external shuffle service" in f for f, _ in plan.links):
            plan.cause = "storage_service"
    return plan


def build(n_base=N_BASE, seed=SEED):
    rng = random.Random(f"{seed}:{SPLIT}")
    items = []
    herring_cells = [("same", "WARN"), ("same", "ERROR"), ("other", "WARN"), ("other", "ERROR")]
    for b in range(n_base):
        name = G.TEST_TEMPLATES[b % len(G.TEST_TEMPLATES)]
        p = fix_base(G.TEMPLATES[name](rng))
        G.add_ambient(p, rng)
        for i, e in enumerate(p.events):
            e.uid = f"u{i}"
        variants = [p]
        if "order_swap" in p.applicable:
            variants.append(G.order_swap(p, rng))
        if "link_swap" in p.applicable:
            variants.append(G.link_swap(p, rng))
        if "missing_evidence" in p.applicable:
            variants.append(G.missing_evidence(p, rng))
        if "red_herring" in p.applicable:
            variants.append(fix_herring(G.red_herring(p, rng, *herring_cells[b % 4])))
        if "flood" in p.applicable:
            variants.append(fix_flood(G.flood(p, rng, (10, 50, 150)[b % 3])))
        if "reword_rename" in p.applicable:
            variants.append(G.reword_rename(p, rng))
        base_id = f"{SPLIT}-{b:04d}-{name}"
        for v in variants:
            inc = G.render(fix_ess_label(v), rng, f"{base_id}-{v.variant}")
            inc.meta.update(base_id=base_id, split=SPLIT, seed=seed, label_policy="audit_v2_f3")
            items.append(inc)
    for k in range(round(n_base * 0.1)):
        p = G.t_normal(rng)
        inc = G.render(p, rng, f"{SPLIT}-n{k:03d}-normal_run")
        inc.meta.update(base_id=inc.incident_id, split=SPLIT, seed=seed, label_policy="audit_v2_f3")
        items.append(inc)
    return items


def adapted_oracle(inc):
    a = B.oracle(inc, {e.event_id: e.attrs["v"] for e in inc.events})
    if a.cause == "cant_tell" and any("external shuffle service" in fact for fact in inc.links):
        event = next((e for e in inc.events if e.event_id == a.first_fault), None)
        if event and ":7337" in event.message and "Connection refused" in event.message:
            return Answer(a.first_fault, "storage_service", a.evidence, a.explanation)
    return a


def report(items, dest):
    dest.mkdir(parents=True, exist_ok=True)
    write_jsonl(items, dest / "incidents.jsonl")
    rows, groups = [], collections.defaultdict(list)
    from dataclasses import asdict
    for inc in items:
        ans = adapted_oracle(inc)
        result = score(ans, inc)
        groups[inc.meta["variant"]].append(result["joint"])
        rows.append({"incident_id": inc.incident_id, "answer": asdict(ans), "scores": result})
    (dest / "predictions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    result = {"split": SPLIT, "dataset_sha256": G.dataset_hash(items), "n_items": len(items),
              "synthetic": True, "oracle": {k: {"correct": sum(v), "n": len(v)} for k, v in groups.items()}}
    (dest / "manifest.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return all(all(v) for v in groups.values())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--n-base", type=int, default=N_BASE)
    p.add_argument("--seed", type=int, default=SEED)
    args = p.parse_args()
    return 0 if report(build(args.n_base, args.seed), args.out) else 1


if __name__ == "__main__":
    raise SystemExit(main())
