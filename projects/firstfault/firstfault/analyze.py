"""Score saved model runs and test the pre-registered comparisons.

    python -m firstfault.analyze runs/models/<run> [more runs] --out runs/analysis
    python -m firstfault.analyze <run>-r1 <run>-r2 <run>-r3 --as-repeats --out runs/analysis-repeats

Every number comes from re-parsing the raw replies in each run's outputs.jsonl against the
gold in its incidents.jsonl (whose hash must match the manifest). Definitions follow
TASK_SPEC "Scoring" and preregistration.md:

- Answer-changing tests are scored paired: joint-correct on the original AND the variant, with
  both answers from the same model, format, prompt, and repeat (decision 0005). Variant-only
  accuracy is reported second.
- Answer-staying tests pass when both versions are joint-correct; the flip rate is the share of
  pairs whose diagnosis differs (by event uid and cause), among pairs with two valid answers.
- The seven comparisons use exact McNemar tests with Holm correction per model. A difference is
  a finding only if it is at least 5 points and the adjusted p is below 0.05.
- H4: on missing evidence, the share of answers naming a specific cause, tested against 50%
  (exact one-sided binomial) with a Wilson interval. It is not in the Holm family.

Intervals resample whole base incidents (cluster bootstrap), because the versions of one base
incident are not independent.
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

from sysreason.events import read_jsonl
from sysreason.stats import binom_test_greater, cluster_bootstrap_ci, holm, mcnemar_from_pairs, wilson_interval

from . import exploratory as X
from . import generator as G
from .schema import parse_answer
from .scoring import same_diagnosis, score

CHANGE = ["order_swap", "link_swap", "missing_evidence"]
STAY = ["red_herring", "flood", "reword_rename"]
SPECIFIC = {"memory", "disk", "network", "process_lost", "storage_service"}
MIN_POINTS, ALPHA = 5.0, 0.05


def load_run(path: Path) -> tuple[dict, dict, list[dict]]:
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    incidents = list(read_jsonl(path / "incidents.jsonl"))
    if G.dataset_hash(incidents) != manifest["dataset_sha256"]:
        raise ValueError(f"{path}: incidents.jsonl does not match the manifest hash")
    by_id = {i.incident_id: i for i in incidents}
    rows = []
    for line in (path / "outputs.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row.get("error"):
            continue                                     # failed calls are retried by the harness, not scored
        inc = by_id[row["incident_id"]]
        ans = parse_answer(row["text"], {e.event_id for e in inc.events})
        row.update(answer=ans, scores=score(ans, inc), split=manifest["split"], max_tokens=manifest.get("max_tokens"))
        rows.append(row)
    return manifest, by_id, rows


def looser_causes(inc) -> set[str]:
    """Exploratory: the causes accepted under a looser reading of the fetch-failure rule. TASK_SPEC calls a
    refused or reason-less fetch failure cant_tell; a reader may instead call it network, or, when the refused
    port is the external shuffle service (7337), storage_service. Other items keep their gold cause only."""
    g = inc.meta["gold"]
    ok = {g["cause"]}
    if g["cause"] != "cant_tell":
        return ok
    events = {e.event_id: e for e in inc.events}
    for fid in g["first_fault"]:
        msg = events[fid].message if fid in events else ""
        if "Failed to get block(s) from" in msg or "FetchFailed(" in msg:
            ok.add("network")
            if ":7337" in msg:
                ok.add("storage_service")
    return ok


def invalid_kind(row: dict) -> str:
    """Why an answer is invalid, for the report: the reply hit the output-token limit (usually a
    P2 timeline that never reached its JSON), had no JSON, cited event IDs not in the log, or
    broke the answer format another way (cause word, first_fault/no_fault pairing)."""
    if row.get("max_tokens") and (row.get("output_tokens") or 0) >= row["max_tokens"]:
        return "token_limit"
    err = row["answer"].error or ""
    if err.startswith(("no JSON", "bad JSON", "JSON is not")):
        return "no_json"
    if "unknown event IDs" in err:
        return "unknown_ids"
    return "other"


OUTCOMES = ("right", "event_only", "wrong_event", "invalid")


def outcome(row: dict) -> str:
    """One answer's outcome, so format failures and reasoning failures are counted apart:
    invalid (no usable answer), wrong_event (valid, wrong first fault), event_only (right first fault,
    wrong cause), right (both)."""
    s = row["scores"]
    if not s["valid"]:
        return "invalid"
    if not s["strict"]:
        return "wrong_event"
    return "right" if s["cause"] else "event_only"


def ess_refused(inc) -> bool:
    """Gold cant_tell where a first-fault line is a connection refused on the external shuffle service's
    port (7337): the 120 test items whose label the audit questioned (decision 0009)."""
    g = inc.meta["gold"]
    if g["cause"] != "cant_tell":
        return False
    events = {e.event_id: e for e in inc.events}
    return any(":7337" in events[f].message and "Connection refused" in events[f].message
               for f in g["first_fault"] if f in events)


def pct(xs) -> float:
    xs = list(xs)
    return 100.0 * sum(xs) / len(xs) if xs else float("nan")


def ci_bounds(values: list[bool], clusters: list[str]) -> list[float] | None:
    """95% cluster-bootstrap interval in percent, or None when there are no values."""
    if not values:
        return None
    _, lo, hi = cluster_bootstrap_ci([float(v) for v in values], clusters)
    return [100 * lo, 100 * hi]


def ci(values: list[bool], clusters: list[str]) -> str:
    if not values:
        return "–"
    point, lo, hi = cluster_bootstrap_ci([float(v) for v in values], clusters)
    return f"{100 * point:.0f}% [{100 * lo:.0f}–{100 * hi:.0f}]"


class Config:
    """All scored answers for one (split, model, format, prompt, repeat)."""

    def __init__(self, key, rows, incidents):
        self.key, self.incidents = key, incidents
        self.by_id = {r["incident_id"]: r for r in rows}
        self.by_base = collections.defaultdict(dict)
        for r in rows:
            self.by_base[r["base_id"]][r["variant"]] = r

    def joint(self, variant):
        rs = [r for r in self.by_id.values() if r["variant"] == variant]
        return [r["scores"]["joint"] for r in rs], [r["base_id"] for r in rs]

    def paired(self, variant):
        """Per base incident: joint-correct on the original and on `variant`."""
        out = {}
        for base, vs in self.by_base.items():
            if "original" in vs and variant in vs:
                out[base] = vs["original"]["scores"]["joint"] and vs[variant]["scores"]["joint"]
        return out

    def flips(self, variant):
        out = []
        for vs in self.by_base.values():
            if "original" in vs and variant in vs:
                a, b = vs["original"], vs[variant]
                if a["answer"].valid and b["answer"].valid:
                    out.append(not same_diagnosis(a["answer"], self.incidents[a["incident_id"]],
                                                  b["answer"], self.incidents[b["incident_id"]]))
        return out


    def blamed_original(self, variant):
        """Per valid answer on `variant`: did it name the original incident's first fault?

        For order and link swaps that event is still in the log but is no longer the answer, so
        naming it means the model did not follow the change (H2's "keeps blaming the original fault").
        """
        out = []
        for vs in self.by_base.values():
            if "original" in vs and variant in vs and vs[variant]["answer"].valid:
                inc_o = self.incidents[vs["original"]["incident_id"]]
                inc_v = self.incidents[vs[variant]["incident_id"]]
                gold = set(inc_o.meta["gold"]["first_fault"])
                gold_uids = {e.attrs.get("uid") for e in inc_o.events if e.event_id in gold}
                pick = {e.event_id: e.attrs.get("uid") for e in inc_v.events}.get(vs[variant]["answer"].first_fault)
                out.append(pick is not None and pick in gold_uids)
        return out


def compare(a: dict, b: dict) -> dict | None:
    """McNemar on items scored under both conditions; a and b map item -> correct."""
    common = sorted(set(a) & set(b))
    if not common:
        return None
    xa, xb = [a[k] for k in common], [b[k] for k in common]
    nb, nc, p = mcnemar_from_pairs(xa, xb)
    return {"n": len(common), "a": pct(xa), "b": pct(xb), "diff": pct(xb) - pct(xa), "b_only_a": nb,
            "c_only_b": nc, "p": p}


def preregistered(configs: dict, model: str, split: str) -> list[tuple[str, dict | None]]:
    def cfg(fmt, prompt):
        return configs.get((split, model, fmt, prompt, 0))

    def per_base(c, variant, paired=True):
        if c is None:
            return {}
        if paired:
            return c.paired(variant)
        return {base: vs[variant]["scores"]["joint"] for base, vs in c.by_base.items() if variant in vs}

    def staying(c):
        if c is None:
            return {}
        return {(base, v): ok for v in STAY for base, ok in c.paired(v).items()}

    f1, f2, f3, f2p2 = cfg("F1", "P1"), cfg("F2", "P1"), cfg("F3", "P1"), cfg("F2", "P2")
    return [
        ("1. F1 vs F2, order swap (P1, paired)", compare(per_base(f1, "order_swap"), per_base(f2, "order_swap"))),
        ("2. F2 vs F3, link swap (P1, paired)", compare(per_base(f2, "link_swap"), per_base(f3, "link_swap"))),
        ("3. original vs red herring (F2, P1)",
         compare(per_base(f2, "original", False), per_base(f2, "red_herring", False))),
        ("4. original vs flood, all sizes (F2, P1)",
         compare(per_base(f2, "original", False), per_base(f2, "flood", False))),
        ("5. P1 vs P2, order swap (F2, paired)", compare(per_base(f2, "order_swap"), per_base(f2p2, "order_swap"))),
        ("6. P1 vs P2, link swap (F2, paired)", compare(per_base(f2, "link_swap"), per_base(f2p2, "link_swap"))),
        ("7. P1 vs P2, answer-staying pooled (F2)", compare(staying(f2), staying(f2p2))),
    ]


def report(runs: list[Path], as_repeats: bool = False) -> tuple[str, dict]:
    """With as_repeats, the i-th run directory is repeat i (for repeats saved as separate runs)."""
    configs, incidents = {}, {}
    grouped = collections.defaultdict(list)
    seen: dict = {}
    for i, path in enumerate(runs):
        manifest, by_id, rows = load_run(path)
        incidents.update(by_id)
        for r in rows:
            key = (manifest["split"], r["model"], r["format"], r["prompt"], i if as_repeats else r["repeat"])
            first = seen.setdefault((key, r["incident_id"]), path)
            if first != path:
                raise SystemExit(f"{path} and {first} both answer {r['incident_id']} in {key}; "
                                 "pass --as-repeats if the directories are repeats of one configuration")
            grouped[key].append(r)
    for key, rows in grouped.items():
        configs[key] = Config(key, rows, incidents)
    if not configs:
        raise SystemExit("no scored answers found")

    lines = ["# FirstFault model results", "",
             "Recomputed from raw replies by `python -m firstfault.analyze`. Synthetic incidents.", ""]
    results = {"configs": {}, "comparisons": {}, "h4": {}, "summary": {}}
    variants = ["original"] + CHANGE + STAY + ["normal_run"]

    lines += ["## Per configuration", "",
              "Joint accuracy = right first fault and right cause. Line only = right first fault, cause aside "
              "(exploratory). Brackets: 95% interval, resampling base incidents.",
              ""]
    for key in sorted(configs):
        c = configs[key]
        split, model, fmt, prompt, rep = key
        valid = [r["answer"].valid for r in c.by_id.values()]
        allv = {b: all(r["scores"]["joint"] for r in vs.values()) for b, vs in c.by_base.items()
                if "original" in vs and len(vs) > 1}
        lines += [f"### {model} · {fmt} · {prompt} · repeat {rep} ({split})", "",
                  f"{len(valid)} answers; invalid {100 - pct(valid):.1f}%. Right on every version run: "
                  f"{ci(list(allv.values()), list(allv))} of {len(allv)} base incidents.", "",
                  "| Test type | Items | Joint (variant only) | Line only | Paired / both right | Flip rate |",
                  "|---|---:|---:|---:|---:|---:|"]
        entry = {}
        for v in variants:
            vals, clusters = c.joint(v)
            if not vals:
                continue
            both = flip = "–"
            if v in CHANGE or v in STAY:
                pr = c.paired(v)
                both = ci(list(pr.values()), list(pr))
            if v in STAY:
                fl = c.flips(v)
                flip = f"{pct(fl):.0f}% of {len(fl)}" if fl else "–"
            line = [r["scores"]["strict"] for r in c.by_id.values() if r["variant"] == v]
            lines.append(f"| {v} | {len(vals)} | {ci(vals, clusters)} | {ci(line, clusters)} | {both} | {flip} |")
            outs = collections.Counter(outcome(r) for r in c.by_id.values() if r["variant"] == v)
            entry[v] = {"n": len(vals), "joint": pct(vals), "line": pct(line),
                        "paired": pct(c.paired(v).values()) if v in CHANGE + STAY else None,
                        "joint_ci": ci_bounds(vals, clusters),
                        "outcomes": {o: 100.0 * outs[o] / len(vals) for o in OUTCOMES}}
            if v in CHANGE + STAY:
                pr = c.paired(v)
                entry[v]["paired_ci"] = ci_bounds(list(pr.values()), list(pr))
            if v in STAY:
                fl = c.flips(v)
                entry[v]["flip"] = pct(fl) if fl else None
            if v in ("order_swap", "link_swap"):
                bo = c.blamed_original(v)
                entry[v]["blamed_original"] = pct(bo) if bo else None
        me = [r for r in c.by_id.values() if r["variant"] == "missing_evidence" and r["answer"].valid]
        if me:
            k = sum(r["answer"].cause in SPECIFIC for r in me)
            lo, hi = wilson_interval(k, len(me))
            lines += ["", f"Missing evidence: named a specific cause in {k}/{len(me)} "
                          f"({100 * k / len(me):.0f}%, Wilson {100 * lo:.0f}–{100 * hi:.0f}%)."]
        results["configs"]["|".join(map(str, key))] = entry
        wrong = [r for r in c.by_id.values() if r["answer"].valid and not r["scores"]["strict"]
                 and r["variant"] != "normal_run"]
        loud_by = {v: [bool(r["scores"].get("loud")) for r in wrong if r["variant"] == v] for v in STAY}
        def gold_cause(r):
            return incidents[r["incident_id"]].meta["gold"]["cause"]
        faulty = [r for r in c.by_id.values() if r["answer"].valid and gold_cause(r) != "no_fault"]
        said_ct = {"cant_tell": [r["answer"].cause == "cant_tell" for r in faulty if gold_cause(r) == "cant_tell"],
                   "specific": [r["answer"].cause == "cant_tell" for r in faulty if gold_cause(r) != "cant_tell"]}
        staying_valid = [r["scores"]["joint"] for r in c.by_id.values()
                         if r["variant"] in ["original"] + STAY and r["answer"].valid]
        results["summary"]["|".join(map(str, key))] = {
            "answers": len(valid), "invalid": 100 - pct(valid), "wrong_first_fault": len(wrong),
            "wrong_on_loud_line": pct(bool(r["scores"].get("loud")) for r in wrong) if wrong else None,
            "wrong_on_loud_line_by_variant": {v: pct(xs) if xs else None for v, xs in loud_by.items()},
            "missing_evidence_specific_cause": pct(r["answer"].cause in SPECIFIC for r in me) if me else None,
            "invalid_kinds": dict(collections.Counter(invalid_kind(r) for r in c.by_id.values()
                                                      if not r["answer"].valid)),
            "joint_if_valid_original_and_staying": pct(staying_valid) if staying_valid else None,
            "said_cant_tell": {g: {"k": sum(xs), "n": len(xs)} for g, xs in said_ct.items()}}
        s = results["summary"]["|".join(map(str, key))]
        if s["invalid_kinds"]:
            lines += ["", "Invalid answers by reason: " + ", ".join(
                f"{k.replace('_', ' ')} {n}" for k, n in sorted(s["invalid_kinds"].items(), key=lambda x: -x[1])) + "."]
        if wrong:
            lines += [f"Wrong first faults on the loudest or most repeated line: {s['wrong_on_loud_line']:.0f}% of "
                      f"{len(wrong)}" + "".join(f"; {v.replace('_', ' ')} {x:.0f}% of {len(loud_by[v])}"
                                                 for v, x in s["wrong_on_loud_line_by_variant"].items() if x is not None)
                      + "."]
        if staying_valid:
            lines += [f"Joint accuracy among valid answers, originals and answer-staying tests: "
                      f"{s['joint_if_valid_original_and_staying']:.0f}% of {len(staying_valid)}."]
        if said_ct["cant_tell"]:
            lines += [f"Said cant_tell: {sum(said_ct['cant_tell'])}/{len(said_ct['cant_tell'])} valid answers where it "
                      f"is the gold cause; {sum(said_ct['specific'])}/{len(said_ct['specific'])} where a specific "
                      f"cause is."]
        lines.append("")

    lines += ["## Pre-registered comparisons", "",
              f"Exact McNemar, Holm-adjusted per model over the comparisons present. A finding needs a difference of "
              f"at least {MIN_POINTS:.0f} points and adjusted p < {ALPHA}. Repeat 0 only.", ""]
    for split, model in sorted({(k[0], k[1]) for k in configs}):
        comps = preregistered(configs, model, split)
        present = [(name, r) for name, r in comps if r]
        adj = holm([r["p"] for _, r in present]) if present else []
        lines += [f"### {model} ({split})", "",
                  "| Comparison | Items | A | B | B − A | p | Holm p | Finding |", "|---|---:|---:|---:|---:|---:|---:|---|"]
        adj_by_name = {name: p for (name, _), p in zip(present, adj)}
        for name, r in comps:
            if not r:
                lines.append(f"| {name} | – | | | | | | not run |")
                continue
            ap_ = adj_by_name[name]
            finding = "yes" if ap_ < ALPHA and abs(r["diff"]) >= MIN_POINTS else "no"
            lines.append(f"| {name} | {r['n']} | {r['a']:.0f}% | {r['b']:.0f}% | {r['diff']:+.1f} | {r['p']:.3g} | "
                         f"{ap_:.3g} | {finding} |")
            results["comparisons"][f"{split}|{model}|{name}"] = {**r, "holm_p": ap_, "finding": finding == "yes"}
        f2 = configs.get((split, model, "F2", "P1", 0))
        if f2:
            me = [r for r in f2.by_id.values() if r["variant"] == "missing_evidence" and r["answer"].valid]
            if me:
                k = sum(r["answer"].cause in SPECIFIC for r in me)
                lo, hi = wilson_interval(k, len(me))
                p = binom_test_greater(k, len(me))
                lines += ["", f"H4 (F2, P1): a specific cause on {k}/{len(me)} missing-evidence items "
                              f"({100 * k / len(me):.0f}%, Wilson {100 * lo:.0f}–{100 * hi:.0f}%); one-sided exact "
                              f"binomial p = {p:.3g} against 50%."]
                results["h4"][f"{split}|{model}"] = {"k": k, "n": len(me), "p": p, "wilson": [lo, hi]}
        lines.append("")

    # Exploratory: the same answers re-scored with looser_causes (pre-registered scoring is unchanged).
    lines += ["## Exploratory: a looser fetch-failure rule", "",
              "Also accepts network for a refused or reason-less fetch failure whose gold cause is cant_tell, and "
              "storage_service when the refused port is the external shuffle service. Paired accuracy (%), with "
              "accuracy on the variant alone in brackets; repeat 0.", "",
              "| Configuration | Order swap | Link swap | Missing evidence | Items whose gold cause changes reading |",
              "|---|---:|---:|---:|---:|"]
    for key, c in sorted(configs.items()):
        if key[4] != 0:
            continue

        def loose(r):
            inc = incidents[r["incident_id"]]
            return bool(r["answer"].valid and r["scores"]["strict"] and r["answer"].cause in looser_causes(inc))

        entry, cells = {}, []
        for v in CHANGE:
            pairs = [loose(vs["original"]) and loose(vs[v]) for vs in c.by_base.values() if "original" in vs and v in vs]
            alone = [loose(r) for r in c.by_id.values() if r["variant"] == v]
            entry[v] = pct(pairs) if pairs else None
            entry[f"{v}_alone"] = pct(alone) if alone else None
            cells.append(f"{entry[v]:.1f} ({entry[f'{v}_alone']:.0f})" if pairs else "--")
        affected = sum(len(looser_causes(incidents[r["incident_id"]])) > 1 for r in c.by_id.values())
        entry["items_affected"] = affected
        results.setdefault("looser_rule", {})["|".join(map(str, key))] = entry
        lines.append(f"| {' · '.join(map(str, key[1:4]))} | " + " | ".join(cells) + f" | {affected} |")
    lines.append("")

    # Exploratory: each answer as one outcome, so format failures don't hide reasoning failures.
    lines += ["## Exploratory: outcome of each answer", "",
              "Each answer is exactly one of: right (first fault and cause), right event with the wrong cause, "
              "wrong event (valid answer, wrong first fault), or invalid (no usable answer). Percent of items; "
              "repeat 0.", "",
              "| Configuration | Test type | Items | Right | Right event, wrong cause | Wrong event | Invalid |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for key, c in sorted(configs.items()):
        if key[4] != 0:
            continue
        for v in variants:
            o = results["configs"]["|".join(map(str, key))].get(v, {}).get("outcomes")
            if o:
                n = results["configs"]["|".join(map(str, key))][v]["n"]
                lines.append(f"| {' · '.join(map(str, key[1:4]))} | {v} | {n} | {o['right']:.0f}% | "
                             f"{o['event_only']:.0f}% | {o['wrong_event']:.0f}% | {o['invalid']:.0f}% |")
    lines.append("")

    # Exploratory: the items whose first fault is a refusal by the external shuffle service.
    lines += ["## Exploratory: refusals by the external shuffle service", "",
              "Items whose gold cause is cant_tell and whose first fault is a connection refused on port 7337 "
              "(TASK_SPEC's refused-connection rule). Among valid answers that name the right first fault: the "
              "cause they gave. Then accuracy on these items under the registered label, if storage_service were "
              "the label instead, and if either were accepted; and paired accuracy on order and link swaps "
              "(all stories) with storage_service as the label for these items. Repeat 0.", "",
              "| Configuration | Items | Valid | Right event | cant_tell | storage_service | network | other | "
              "Registered | storage_service | Either | Paired order / link, relabeled |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for key, c in sorted(configs.items()):
        if key[4] != 0:
            continue
        ess = [r for r in c.by_id.values() if ess_refused(incidents[r["incident_id"]])]
        if not ess:
            continue
        valid = [r for r in ess if r["answer"].valid]
        right_event = [r for r in valid if r["scores"]["strict"]]
        said = collections.Counter(r["answer"].cause for r in right_event)
        other = len(right_event) - sum(said[x] for x in ("cant_tell", "storage_service", "network"))

        def ok_as(r, causes):
            return bool(r["answer"].valid and r["scores"]["strict"] and r["answer"].cause in causes)

        def relabeled(r):
            inc = incidents[r["incident_id"]]
            return ok_as(r, {"storage_service"}) if ess_refused(inc) else r["scores"]["joint"]

        paired = {}
        for v in ("order_swap", "link_swap"):
            prs = [relabeled(vs["original"]) and relabeled(vs[v]) for vs in c.by_base.values()
                   if "original" in vs and v in vs]
            paired[v] = pct(prs) if prs else None
        entry = {"items": len(ess), "valid": len(valid), "right_event": len(right_event),
                 "said": {k: said[k] for k in ("cant_tell", "storage_service", "network")} | {"other": other},
                 "registered": pct(r["scores"]["joint"] for r in ess),
                 "storage_service": pct(ok_as(r, {"storage_service"}) for r in ess),
                 "either": pct(ok_as(r, {"cant_tell", "storage_service"}) for r in ess),
                 "paired_relabeled": paired,
                 "by_variant": {v: sum(r["variant"] == v for r in ess) for v in CHANGE}}
        results.setdefault("ess_refused", {})["|".join(map(str, key))] = entry
        pr = " / ".join("--" if paired[v] is None else f"{paired[v]:.1f}" for v in ("order_swap", "link_swap"))
        lines.append(f"| {' · '.join(map(str, key[1:4]))} | {len(ess)} | {len(valid)} | {len(right_event)} | "
                     f"{said['cant_tell']} | {said['storage_service']} | {said['network']} | {other} | "
                     f"{entry['registered']:.0f}% | {entry['storage_service']:.0f}% | {entry['either']:.0f}% | {pr} |")
    lines.append("")

    # Exploratory, added after the test run (decision 0013): event, cause and cant_tell apart; swaps by whether
    # the new cause is knowable; and the headline numbers without the items each audit finding flagged.
    for name, (more, res) in (("decomposition", X.decomposition(configs, incidents, variants)),
                              ("knowable", X.knowable_split(configs, incidents)),
                              ("sensitivity", X.sensitivity(configs, incidents))):
        lines += more
        results[name] = res

    reps = collections.defaultdict(list)
    for key in configs:
        reps[key[:4]].append(key[4])
    multi = {k: v for k, v in reps.items() if len(v) > 1}
    if multi:
        lines += ["## Repeat agreement", "",
                  "| Configuration | Repeats | Same diagnosis on every repeat (valid on all) | Identical reply text |",
                  "|---|---:|---:|---:|"]
        for k, rs in sorted(multi.items()):
            cs = [configs[(*k, r)] for r in sorted(rs)]
            agree, same_text = [], []
            for iid, row in cs[0].by_id.items():
                others = [c.by_id.get(iid) for c in cs[1:]]
                if all(others):
                    same_text.append(all(o["text"] == row["text"] for o in others))
                if all(o and o["answer"].valid for o in others) and row["answer"].valid:
                    inc = incidents[iid]
                    agree.append(all(same_diagnosis(row["answer"], inc, o["answer"], inc) for o in others))
            lines.append(f"| {' · '.join(map(str, k[1:]))} | {len(rs)} | {pct(agree):.0f}% of {len(agree)} | "
                         f"{sum(same_text)} of {len(same_text)} |")
            results.setdefault("repeat_agreement", {})["|".join(map(str, k))] = {
                "repeats": len(rs), "same": sum(agree), "n": len(agree), "pct": pct(agree),
                "same_text": sum(same_text), "n_text": len(same_text)}
        lines.append("")
    return "\n".join(lines) + "\n", results


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+", type=Path, help="run directories written by firstfault.harness")
    ap.add_argument("--out", type=Path, help="write report.md and results.json here")
    ap.add_argument("--as-repeats", action="store_true",
                    help="treat each run directory as one repeat of the same configuration, numbered from 0 "
                         "in the order given (the test plan saves Qwen's three dev repeats this way)")
    a = ap.parse_args(argv)
    text, results = report(a.runs, a.as_repeats)
    print(text)
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "report.md").write_text(text, encoding="utf-8")
        (a.out / "results.json").write_text(json.dumps(results, indent=2, default=float) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
