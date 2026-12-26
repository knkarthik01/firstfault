"""Known-cause counterfactuals: a separate split ("kc") in which every correct cause is a specific one.

    python -m firstfault.kc --out runs/kc                      # build the split, score the rules and the oracle
    python -m firstfault.kc --out runs/kc --runs runs/models/<model>-kc-*     # also score saved model runs

Added after the test run (decision 0013) to answer a review: most answer-changing test items need the answer
cant_tell, so a near-zero paired score mixes two failures (not finding the new first fault, and not abstaining).
Here nothing needs cant_tell. In each base incident two executors on two machines die, each for a logged reason
(YARN kills one for memory, preempts the other: memory vs process_lost), and a reader then fails to fetch a
shuffle block. The versions differ only in where the failed block came from:

  original     the block was written by executor X    -> X's fault, X's cause
  cause_swap   the block was written by executor Y    -> Y's fault, the other cause
  alive_swap   the block was written by a live machine and the fetch timed out -> the fetch failure, network

Both deaths, with the same times and wording, are in every version; which one happened first is random, so
naming the earliest fault is right on exactly one of original and cause_swap. A refused connection is used after a
death (a dead process on a live host refuses at once; the audit's realism note on early timeouts).

The split uses the held-out (test) stories' fault messages, the frozen prompts, and its own seed; the frozen test
set is untouched. `python -m firstfault.harness --split kc --n-base 120 ...` runs a model on it.
"""

from __future__ import annotations

import argparse
import collections
import copy
import json
import random
from dataclasses import asdict
from pathlib import Path

from sysreason.events import Incident, write_jsonl
from sysreason.stats import wilson_interval

from . import baselines as B
from . import generator as G
from .scoring import score

VARIANTS = ["original", "cause_swap", "alive_swap"]
CAUSES = ("memory", "process_lost")
N_BASE, SEED = 120, 388


def _kill(w: G.World, rng: random.Random, victim: str, t: float, cause: str) -> list[G.P]:
    """The fault lines and loss lines for one executor, as in the mem_yarn and preempted stories."""
    vh = w.execs[victim]
    if cause == "memory":
        mem = G._mem(rng)
        ev = [G.P("mem.nm_pmem_kill", vh, t, {**mem, "exec": victim}, role="fault", chain=True, reveals=True,
                  tag=f"fault:{victim}"),
              G.P("mem.yarn_pmem_reason", w.driver, t + rng.uniform(0.3, 1.0), mem, role="fault", chain=True,
                  reveals=True, tag=f"fault:{victim}")]
        reason, vals, t_loss = "memory", mem, ev[-1].t + rng.uniform(0.05, 0.3)
    else:
        ev = [G.P("proc.preempted", w.driver, t, {"exec": victim, "host": vh}, role="fault", chain=True,
                  reveals=True, tag=f"fault:{victim}")]
        reason, vals, t_loss = "preempted", {}, t + rng.uniform(0.05, 0.3)
    loss = G._loss_lines(w, rng, victim, t_loss, reason, vals, lost_group=True, reveals=True)
    for e in loss:
        e.tag = f"{e.tag} fault:{victim}"
    return ev + loss


def base_plan(rng: random.Random) -> G.Plan:
    w = G.make_world(rng)
    while len(w.execs) < 4:                       # two victims, a reader, and a live source
        w = G.make_world(rng)
    x, y, reader, live = rng.sample(list(w.execs), 4)
    cx = rng.choice(CAUSES)
    cy = [c for c in CAUSES if c != cx][0]
    t1 = rng.uniform(20, 35)
    t2 = t1 + rng.uniform(3, 10)
    tx, ty = (t1, t2) if rng.random() < 0.5 else (t2, t1)
    end = max(tx, ty) + 25
    ev = G.chatter(rng, w, 0, end, stop={x: tx, y: ty})
    ev += _kill(w, rng, x, tx, cx) + _kill(w, rng, y, ty, cy)
    key = "store.fetch_refused" if rng.random() < 0.6 else "sym.fetch_failed_executor"
    fc, fv = G._fetch_chain(w, rng, reader, x, max(tx, ty) + rng.uniform(2, 6), key, first_slot=2)
    ev += fc
    links = [("block {block} was written by executor {exec}", {"block": fv["block"], "exec": x}),
             ("task {tid} on executor {exec} read block {block}", {"tid": fv["tid"], "exec": reader, "block": fv["block"]})]
    p = G.Plan("known_cause", "kc_two_losses", cx, w, ev, links,
               {"victim": y, "reader": reader, "fault_machine": w.execs[x], "x": x, "y": y, "live": live},
               factors={"x_cause": cx, "y_cause": cy, "x_first": tx < ty, "fetch_key": key})
    return p


def _point_fetch_at(q: G.Plan, src: str) -> None:
    w = q.world
    h = w.execs[src]
    for e in q.events:
        if e.tag == "fetch":
            e.v.update({"src_exec": src, "src_host": h, "port": w.bm_port[h], "ip": w.ip[h]})
    block = next(e.v["block"] for e in q.events if e.tag == "fetch")
    q.links = [(f, dict(v, exec=src) if "written by" in f else v) for f, v in q.links]
    assert any("written by" in f and v["exec"] == src and v["block"] == block for f, v in q.links)


def _mark(q: G.Plan, source_victim: str | None) -> None:
    """Gold: the source executor's fault lines (slot 0) and loss lines (slot 1); the other death is unrelated."""
    for e in q.events:
        owner = next((t.split(":", 1)[1] for t in e.tag.split() if t.startswith("fault:")), None)
        if owner is None:
            continue
        if owner == source_victim:
            e.chain = True
            e.group = e.role == "fault" or e.key == "sym.lost_executor"
            e.slot = 0 if e.group else 1
        else:
            e.group, e.slot, e.chain = False, None, False
            if e.role == "fault":
                e.role = "unrelated_fault"


def versions(p: G.Plan) -> list[G.Plan]:
    out = []
    x, y, live = p.roles["x"], p.roles["y"], p.roles["live"]
    for variant, src in (("original", x), ("cause_swap", y), ("alive_swap", live)):
        q = copy.deepcopy(p)
        q.variant = variant
        _point_fetch_at(q, src)
        if variant == "alive_swap":
            _mark(q, None)
            fetch = sorted((e for e in q.events if e.tag == "fetch"), key=lambda e: e.t)
            fetch[0].key = "net.connect_timeout"    # a live machine that does not answer: a timeout
            fetch[0].role, fetch[0].group, fetch[0].slot, fetch[0].reveals = "fault", True, 0, True
            for e in fetch[1:]:
                e.slot = 1
            q.cause = "network"
        else:
            _mark(q, src)
            for e in q.events:
                if e.tag == "fetch":
                    e.slot = 2
            q.cause = p.factors["x_cause"] if src == x else p.factors["y_cause"]
        out.append(q)
    return out


def build(n_base: int = N_BASE, seed: int = SEED, split: str = "kc") -> list[Incident]:
    rng = random.Random(f"{seed}:{split}")
    out: list[Incident] = []
    for b in range(n_base):
        plan = base_plan(rng)
        G.add_ambient(plan, rng)
        w = plan.world
        noisy = {e.host for e in plan.events if e.role == "ambient"}
        others = [x for x in w.execs if x not in (plan.roles["x"], plan.roles["y"], plan.roles["reader"])]
        quiet = [x for x in others if w.execs[x] not in noisy]
        plan.roles["live"] = rng.choice(quiet or others)     # the live source carries no added harmless line
        for i, e in enumerate(plan.events):
            e.uid = f"u{i}"
        base_id = f"{split}-{b:04d}-two_losses"
        for v in versions(plan):
            inc = G.render(v, rng, f"{base_id}-{v.variant}")
            inc.meta.update({"base_id": base_id, "split": split, "seed": seed})
            out.append(inc)
    return out


# ---------------------------------------------------------------- scoring


def summarize(answers: dict[str, dict], incidents: dict[str, Incident]) -> dict:
    """answers: incident_id -> judge(...). Accuracy per version, paired scores per base incident, and how often an
    answer on the original or the cause swap named whichever death came first, whatever the source."""
    by_base = collections.defaultdict(dict)
    for iid, a in answers.items():
        inc = incidents[iid]
        by_base[inc.meta["base_id"]][inc.meta["variant"]] = (a, inc)
    out = {v: [] for v in VARIANTS}
    paired = {"cause_swap": [], "alive_swap": []}
    cond = {"cause_swap": [0, 0], "alive_swap": [0, 0]}
    earlier = []
    validity = {v: [] for v in VARIANTS}
    events = {v: [] for v in VARIANTS}
    causes = {v: [] for v in VARIANTS}
    abstentions = {v: [] for v in VARIANTS}
    ev_prec = {v: [] for v in VARIANTS}
    ev_rec = {v: [] for v in VARIANTS}
    outcomes = {v: collections.Counter() for v in VARIANTS}
    for vs in by_base.values():
        for v, (a, _) in vs.items():
            out[v].append(a["joint"])
            validity[v].append(a["valid"])
            events[v].append(a["strict"])
            causes[v].append(a.get("cause", a["joint"]))
            abstentions[v].append(a.get("abstained", False))
            ev_prec[v].append(a.get("ev_precision", 0.0))
            ev_rec[v].append(a.get("ev_recall", 0.0))
            outcome = "invalid" if not a["valid"] else ("joint_correct" if a["joint"] else
                       ("event_only" if a["strict"] else "wrong_event"))
            outcomes[v][outcome] += 1
        if "original" not in vs:
            continue
        o = vs["original"][0]["joint"]
        for v in paired:
            if v in vs:
                paired[v].append(o and vs[v][0]["joint"])
                if o:
                    cond[v][0] += vs[v][0]["joint"]
                    cond[v][1] += 1
        if "cause_swap" in vs:
            gx, gy = gold_uids(vs["original"][1]), gold_uids(vs["cause_swap"][1])
            first = gx if vs["original"][1].meta["factors"]["x_first"] else gy
            for v in ("original", "cause_swap"):
                earlier.append(vs[v][0]["uid"] in first)
    pct = lambda xs: 100.0 * sum(xs) / len(xs) if xs else None  # noqa: E731
    def counts(xs):
        k, n = sum(xs), len(xs)
        return {"correct": k, "n": n,
                "ci95": [100 * q for q in wilson_interval(k, n)] if n else None}
    return {"accuracy": {v: pct(xs) for v, xs in out.items()}, "n": {v: len(xs) for v, xs in out.items()},
            "counts": {v: counts(xs) for v, xs in out.items()},
            "paired": {v: pct(xs) for v, xs in paired.items()},
            "paired_counts": {v: counts(xs) for v, xs in paired.items()},
            "valid_rate": {v: pct(xs) for v, xs in validity.items()},
            "event_accuracy": {v: pct(xs) for v, xs in events.items()},
            "cause_accuracy": {v: pct(xs) for v, xs in causes.items()},
            "abstention_rate": {v: pct(xs) for v, xs in abstentions.items()},
            "evidence_precision": {v: pct(xs) for v, xs in ev_prec.items()},
            "evidence_recall": {v: pct(xs) for v, xs in ev_rec.items()},
            "outcomes": {v: dict(xs) for v, xs in outcomes.items()},
            "given_original": {v: f"{k}/{n}" for v, (k, n) in cond.items()},
            "named_first_death": pct(earlier)}


def gold_uids(inc: Incident) -> set[str]:
    gold = set(inc.meta["gold"]["first_fault"])
    return {e.attrs.get("uid") for e in inc.events if e.event_id in gold}


def judge(ans, inc: Incident) -> dict:
    s = score(ans, inc)
    uid = {e.event_id: e.attrs.get("uid") for e in inc.events}.get(ans.first_fault) if s["valid"] else None
    return {"joint": s["joint"], "strict": s["strict"], "valid": s["valid"], "uid": uid,
            "cause": s["cause"], "abstained": s["valid"] and ans.cause == "cant_tell",
            "ev_precision": s["ev_precision"], "ev_recall": s["ev_recall"]}


def rules_report(incidents: list[Incident]) -> tuple[str, dict]:
    by_id = {i.incident_id: i for i in incidents}
    methods = {"R1 first error": B.r1_first_error, "R2 loudest": B.r2_loudest, "R3 most repeated": B.r3_most_repeated,
               "R4 last 30 lines": B.r4_last_lines, "R5 first error, always cant_tell": B.r5_first_error_cant_tell,
               "S1 text-only trace-back": B.s1_trace_back,
               "Structure oracle": lambda inc: B.oracle(inc, {e.event_id: e.attrs["v"] for e in inc.events})}
    res, preds = {}, []
    for name, fn in methods.items():
        answers = {}
        for inc in incidents:
            a = fn(inc)
            answers[inc.incident_id] = judge(a, inc)
            preds.append({"incident_id": inc.incident_id, "method": name, "answer": asdict(a)})
        res[name] = summarize(answers, by_id)
    return table(res), {"methods": res, "predictions": preds}


def table(res: dict) -> str:
    lines = ["| Method | Original | Cause swap | Alive swap | Paired: cause swap | Paired: alive swap | "
             "Cause swap right, given original right | Named the earlier death |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    f = lambda x: "--" if x is None else f"{x:.0f}%"  # noqa: E731
    for name, r in res.items():
        a, p = r["accuracy"], r["paired"]
        lines.append(f"| {name} | {f(a['original'])} | {f(a['cause_swap'])} | {f(a['alive_swap'])} | "
                     f"{f(p['cause_swap'])} | {f(p['alive_swap'])} | {r['given_original']['cause_swap']} | "
                     f"{f(r['named_first_death'])} |")
    return "\n".join(lines)


def models_report(runs: list[Path], expected_hash: str | None = None) -> tuple[str, dict]:
    from .analyze import load_run
    from . import harness
    from sysreason.events import read_jsonl
    res = {}
    for path in runs:
        if (path / "outputs.jsonl").exists():
            manifest, by_id, rows = load_run(path)
        else:
            manifest = json.loads((path / "manifest.json").read_text())
            items = list(read_jsonl(path / "incidents.jsonl"))
            if G.dataset_hash(items) != manifest["dataset_sha256"]:
                raise ValueError(f"{path}: incidents.jsonl does not match manifest hash")
            by_id, rows = {i.incident_id: i for i in items}, []
        if manifest.get("split") != "kc":
            raise ValueError(f"{path}: not a known-cause run")
        if expected_hash is not None and manifest["dataset_sha256"] != expected_hash:
            raise ValueError(f"{path}: does not match the requested kc dataset")
        groups = {(manifest["label"], f, p, r): {} for f in manifest["formats"]
                  for p in manifest["prompts"] for r in range(manifest["repeats"])}
        failures = collections.Counter()
        # Validate raw record provenance, including transport errors; missing
        # configurations remain visible with zero observed replies.
        raw_path = path / "outputs.jsonl"
        raw_rows = [json.loads(line) for line in raw_path.read_text().splitlines()] if raw_path.exists() else []
        for r in raw_rows:
            key = (r["model"], r["format"], r["prompt"], r["repeat"])
            if key not in groups or r["incident_id"] not in by_id:
                raise ValueError(f"{path}: output/configuration not in manifest: {key}")
            if r["prompt_sha256"] != manifest["prompts"][r["prompt"]]:
                raise ValueError(f"{path}: prompt hash differs from manifest")
            system, user = harness.build_prompt(by_id[r["incident_id"]], r["format"], r["prompt"])
            if r["user_sha256"] != harness.sha(user):
                raise ValueError(f"{path}: rendered user prompt hash mismatch")
            if r.get("error"):
                failures[key] += 1
        for r in rows:
            key = (r["model"], r["format"], r["prompt"], r["repeat"])
            if r["incident_id"] in groups[key]:
                raise ValueError(f"{path}: duplicate successful prediction {key} {r['incident_id']}")
            groups[key][r["incident_id"]] = judge(r["answer"], by_id[r["incident_id"]])
        for key, answers in groups.items():
            label = " · ".join(map(str, key))
            if label in res:
                raise ValueError(f"duplicate model configuration across runs: {label}")
            res[label] = summarize(answers, by_id)
            res[label]["planned_items"] = len(by_id)
            res[label]["observed_items"] = len(answers)
            res[label]["failed_call_attempts"] = failures[key]
    lines = [table(res), "", "Paired denominators and Wilson 95% intervals (complete pairs only):", "",
             "| Model configuration | Planned/observed items | Cause swap | Alive swap |",
             "|---|---:|---:|---:|"]
    def cell(c):
        if not c["n"]:
            return "0/0 (not measured)"
        lo, hi = c["ci95"]
        return f'{c["correct"]}/{c["n"]} [{lo:.1f}–{hi:.1f}%]'
    for name, r in res.items():
        lines.append(f'| {name} | {r["planned_items"]}/{r["observed_items"]} | '
                     f'{cell(r["paired_counts"]["cause_swap"])} | {cell(r["paired_counts"]["alive_swap"])} |')
    return "\n".join(lines), res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n-base", type=int, default=N_BASE)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--runs", nargs="*", type=Path, default=[], help="saved model runs on the kc split")
    a = ap.parse_args(argv)
    items = build(a.n_base, a.seed)
    a.out.mkdir(parents=True, exist_ok=True)
    write_jsonl(items, a.out / "incidents.jsonl")
    text, res = rules_report(items)
    counts = collections.Counter(i.meta["variant"] for i in items)
    causes = collections.Counter((i.meta["variant"], i.meta["gold"]["cause"]) for i in items)
    report = [f"# Known-cause counterfactuals (split kc, seed {a.seed}, {a.n_base} base incidents)", "",
              "Synthetic; exploratory (decision 0013). Every gold cause is specific: no item needs cant_tell.", "",
              f"- Items: {len(items)} ({', '.join(f'{v} {counts[v]}' for v in VARIANTS)}); SHA-256 "
              f"`{G.dataset_hash(items)}`",
              "- Gold causes: " + ", ".join(f"{v} {c} {n}" for (v, c), n in sorted(causes.items())), "",
              "## Rules and oracle", "", text, ""]
    if a.runs:
        mtext, mres = models_report(a.runs, G.dataset_hash(items))
        res["models"] = mres
        report += ["## Models", "", mtext, ""]
    (a.out / "report.md").write_text("\n".join(report), encoding="utf-8")
    write_jsonl_rows(res.pop("predictions"), a.out / "predictions.jsonl")
    (a.out / "manifest.json").write_text(json.dumps({"synthetic": True, "split": "kc", "seed": a.seed,
                                                     "n_base": a.n_base, "dataset_sha256": G.dataset_hash(items)},
                                                    indent=2) + "\n", encoding="utf-8")
    (a.out / "results.json").write_text(json.dumps(res, indent=2, default=float) + "\n", encoding="utf-8")
    print("\n".join(report))
    return 0


def write_jsonl_rows(rows: list[dict], path: Path) -> None:
    path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
