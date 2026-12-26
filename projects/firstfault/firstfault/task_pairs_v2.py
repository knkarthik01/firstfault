"""Exploratory task/stage identity counterfactuals, not frozen v1."""
from __future__ import annotations

import argparse
import collections
import copy
import json
import random
from dataclasses import asdict
from pathlib import Path

from sysreason.events import write_jsonl
from sysreason.stats import wilson_interval

from . import baselines as B, generator as G
from .schema import Answer
from .scoring import score

SPLIT, SEED, N_BASE = "task_pairs_v2", 20261225, 120
VARIANTS = ("original", "task_swap")


def attempt(w, who, task, stage, attempt_n, tid, time, owner, shared):
    vals = {"task": f"{task}.{attempt_n}", "stage": f"{stage}.0", "tid": tid,
            "exec": who, "host": w.execs[who]}
    tag = f"task:{owner}"
    shared_tag = "shared" if shared else "terminal"
    return [
        G.P("bg.running_task", w.execs[who], time - .25, vals.copy(),
            tag=f"{shared_tag} {tag}", uid=f"{owner}-{attempt_n}-start"),
        G.P("disk.no_space_task", w.execs[who], time, vals.copy(), role="fault" if attempt_n == 0 else "symptom",
            tag=f"{shared_tag} {tag}", reveals=True, uid=f"{owner}-{attempt_n}-fault"),
        G.P("sym.lost_task_reason", w.driver, time + .15, {**vals, "reason_kind": "disk"},
            role="symptom", tag=f"{shared_tag} {tag}", reveals=True, uid=f"{owner}-{attempt_n}-driver"),
    ]


def build_pair(rng, index):
    w = G.make_world(rng)
    x, y = rng.sample(list(w.execs), 2)
    same_index = bool(index % 2)
    task_x = 200 + rng.randrange(100)
    task_y = task_x if same_index else 300 + rng.randrange(100)
    stage_x, stage_y = w.map_stage, w.map_stage + 2 if same_index else w.map_stage
    t = rng.uniform(18, 30)
    # Interleave attempts but preserve increasing attempt order for both tasks.
    first_x = rng.random() < .5
    offset_x, offset_y = (0, .75) if first_x else (.75, 0)
    events = G.chatter(rng, w, 0, t + 15)
    for i, event in enumerate(events):
        event.uid = f"bg-{i}"
    for attempt_n in range(3):
        for owner, executor, task, stage, offset in (("x", x, task_x, stage_x, offset_x),
                                                     ("y", y, task_y, stage_y, offset_y)):
            events.extend(attempt(w, executor, task, stage, attempt_n, w.next_tid(),
                                  t + 4 * attempt_n + offset, owner, True))
    # The two fourth-attempt alternatives have the same time/TID. Each
    # alternative is a distinct counterfactual, not two attempts in one job.
    end_tid = w.next_tid()
    base = f"{SPLIT}-{index:04d}"
    composition = "same_index_different_stages" if same_index else "different_indices_same_stage"
    links = ([("job contains concurrently running stages {x} and {y}", {"x": f"{stage_x}.0", "y": f"{stage_y}.0"})]
             if same_index else [])
    for variant, owner, executor, task, stage in (("original", "x", x, task_x, stage_x),
                                                   ("task_swap", "y", y, task_y, stage_y)):
        es = copy.deepcopy(events)
        for e in es:
            if f"task:{owner}" in e.tag.split():
                e.chain = True
                if e.uid in (f"{owner}-0-fault", f"{owner}-0-driver"):
                    e.slot, e.group = 0, True
            elif e.role == "fault":
                e.role = "unrelated_fault"
        last = attempt(w, executor, task, stage, 3, end_tid, t + 13, owner, False)
        for e in last:
            e.chain = True
            if e.key != "bg.running_task":
                e.slot = 1
        es.extend(last)
        es.append(G.P("vis.abort_job", w.driver, t + 13.5, {"task": str(task), "stage": f"{stage}.0"},
                      role="visible", slot=2, chain=True, uid="abort"))
        plan = G.Plan("disk", composition, "disk", w, es, links, {}, variant=variant,
                      factors={"same_task_index": same_index, "x_first": first_x,
                               "task_x": str(task_x), "stage_x": f"{stage_x}.0",
                               "task_y": str(task_y), "stage_y": f"{stage_y}.0"})
        inc = G.render(plan, rng, f"{base}-{variant}")
        by_uid = {e.uid: e for e in es}
        for e in inc.events:
            source = by_uid[e.attrs["uid"]]
            if "task" in source.v and "stage" in source.v:
                # Parsed task/stage fields are construction metadata, never
                # emitted by the frozen text formats.
                e.attrs["task_link"] = {"task": str(source.v["task"]), "stage": str(source.v["stage"])}
        inc.meta.update(split=SPLIT, seed=SEED, base_id=base)
        yield inc


def build(n_base=N_BASE, seed=SEED):
    rng = random.Random(f"{seed}:{SPLIT}")
    return [inc for i in range(n_base) for inc in build_pair(rng, i)]


def task_oracle(inc):
    timeline = inc.timeline()
    abort = next(e for e in timeline if e.template_id == "vis.abort_job")
    target = abort.attrs["task_link"]
    fault = next((e for e in timeline if e.ts <= abort.ts and e.template_id == "disk.no_space_task"
                  and e.attrs["task_link"]["stage"] == target["stage"]
                  and e.attrs["task_link"]["task"].split(".")[0] == target["task"]), None)
    if fault is None:
        return Answer(abort.event_id, "cant_tell", [abort.event_id])
    return Answer(fault.event_id, "disk", [fault.event_id, abort.event_id])


def check_pair(a, b):
    if a.meta["base_id"] != b.meta["base_id"]:
        raise ValueError("base mismatch")
    def stable(inc):
        return {e.attrs["uid"]: (e.ts, e.host, e.message) for e in inc.events
                if not e.attrs["uid"].startswith(("x-3-", "y-3-")) and e.attrs["uid"] != "abort"}
    if stable(a) != stable(b):
        raise ValueError("prior events changed")
    def gold(inc):
        return {e.attrs["uid"] for e in inc.events if e.event_id in inc.meta["gold"]["first_fault"]}
    if gold(a) & gold(b) or [a.meta["gold"]["cause"], b.meta["gold"]["cause"]] != ["disk", "disk"]:
        raise ValueError("counterfactual target or cause mismatch")
    for inc in (a, b):
        attempts = collections.defaultdict(list)
        for e in inc.timeline():
            if e.template_id == "disk.no_space_task":
                link = e.attrs["task_link"]
                task, n = link["task"].split(".")
                attempts[(task, link["stage"])].append(int(n))
        abort = next(e for e in inc.events if e.template_id == "vis.abort_job")
        target = abort.attrs["task_link"]
        if attempts[(target["task"], target["stage"])] != [0, 1, 2, 3] or sorted(map(len, attempts.values())) != [3, 4]:
            raise ValueError("invalid task attempt counts")


def methods():
    return {"R1 first error": B.r1_first_error, "R2 loudest": B.r2_loudest,
            "R3 most repeated": B.r3_most_repeated, "R4 last 30 lines": B.r4_last_lines,
            "R5 first error, always cant_tell": B.r5_first_error_cant_tell,
            "S1 text-only trace-back": B.s1_trace_back,
            "Original structure oracle": lambda inc: B.oracle(inc, {e.event_id: e.attrs["v"] for e in inc.events}),
            "Task/stage construction oracle": task_oracle}


def metrics(items, predictions):
    by_id = {i.incident_id: i for i in items}
    groups = collections.defaultdict(dict)
    for row in predictions:
        inc = by_id[row["incident_id"]]
        key = (inc.meta["base_id"], inc.meta["variant"])
        if key in groups[row["method"]]:
            raise ValueError("duplicate task-pair prediction")
        groups[row["method"]][key] = score(Answer(**row["answer"]), inc)["joint"]
    def count(xs):
        n, k = len(xs), sum(xs)
        return {"correct": k, "n": n, "ci95": [100 * val for val in wilson_interval(k, n)] if n else None}
    result = {}
    for method, rows in groups.items():
        bases = {base for base, _ in rows}
        if len(rows) != len(items):
            raise ValueError("incomplete task-pair baseline")
        result[method] = {v: count([rows[(b, v)] for b in sorted(bases)]) for v in VARIANTS}
        result[method]["paired"] = count([rows[(b, "original")] and rows[(b, "task_swap")] for b in sorted(bases)])
    return result


def report(items, out):
    out.mkdir(parents=True, exist_ok=True)
    for a, b in zip(items[::2], items[1::2]):
        check_pair(a, b)
    write_jsonl(items, out / "incidents.jsonl")
    rows = [{"method": name, "incident_id": inc.incident_id, "answer": asdict(fn(inc))}
            for name, fn in methods().items() for inc in items]
    (out / "predictions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    result = metrics(items, rows)
    manifest = {"split": SPLIT, "seed": items[0].meta["seed"], "synthetic": True, "n_items": len(items),
                "n_base": len(items) // 2, "dataset_sha256": G.dataset_hash(items),
                "compositions": dict(collections.Counter(i.meta["template"] for i in items)),
                "construction_check": "shared earlier logs; changed fourth attempt and abort; same cause"}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (out / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    lines = ["# Task identity construction check", "", "No model or human review results.", "",
             "| Method | Original | Task swap | Both correct |", "|---|---:|---:|---:|"]
    for name, values in result.items():
        cells = [f'{values[v]["correct"]}/{values[v]["n"]}' for v in ("original", "task_swap", "paired")]
        lines.append("| " + " | ".join([name, *cells]) + " |")
    (out / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return result["Task/stage construction oracle"]["paired"]["correct"] == manifest["n_base"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--n-base", type=int, default=N_BASE)
    p.add_argument("--seed", type=int, default=SEED)
    args = p.parse_args()
    if args.n_base < 1:
        p.error("n-base must be positive")
    return 0 if report(build(args.n_base, args.seed), args.out) else 1


if __name__ == "__main__":
    raise SystemExit(main())
