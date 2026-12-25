"""Exploratory analyses added after the test run (decision 0013); none is pre-registered.

Called by `firstfault.analyze`, so every number lands in the same report.md and results.json and is
recomputed from the saved replies:

- decomposition: per test type, how many answers were valid, how many valid answers found the first fault,
  how many of those also named the right cause, and how often the models said cant_tell when they should
  and when they should not. Format failures, event failures, cause failures and abstention are counted apart.
- knowable split: order and link swaps split by whether the new correct cause is a specific one (a timeout
  or a missing route to a live machine: network) or cant_tell (a refused or reason-less fetch failure).
  Paired accuracy is capped by accuracy on the originals, so the conditional rate (right on the variant,
  given right on the original) is reported too.
- sensitivity: the headline numbers recomputed without the items each audit finding flagged
  (firstfault.audit_checks), and H4 split by whether Spark's generic loss message is in the log.
"""

from __future__ import annotations

import collections

from . import audit_checks

SPECIFIC = {"memory", "disk", "network", "process_lost", "storage_service"}
SWAPS = ("order_swap", "link_swap")
GENERIC_LOSS = "containers exceeding thresholds, or network issues"


def _pct(k: int, n: int) -> float | None:
    return 100.0 * k / n if n else None


def _fmt(x: float | None, digits: int = 0) -> str:
    return "--" if x is None else f"{x:.{digits}f}"


def _label(key) -> str:
    return " · ".join(map(str, key[1:4]))


def _repeat0(configs):
    return sorted((k, c) for k, c in configs.items() if k[4] == 0)


# ------------------------------------------------------------------ decomposition


def decompose_rows(rows: list[dict]) -> dict:
    """Counts for one set of answers: valid, right event among valid, right cause given the right event."""
    valid = [r for r in rows if r["answer"].valid]
    event = [r for r in valid if r["scores"]["strict"]]
    cause = [r for r in event if r["scores"]["cause"]]
    return {"n": len(rows), "valid": len(valid), "event": len(event), "cause_given_event": len(cause),
            "valid_pct": _pct(len(valid), len(rows)), "event_pct_of_valid": _pct(len(event), len(valid)),
            "cause_pct_given_event": _pct(len(cause), len(event)), "joint_pct_of_valid": _pct(len(cause), len(valid))}


def abstention(rows: list[dict], incidents: dict) -> dict:
    """cant_tell recall (valid answers whose gold is cant_tell), false cant_tell (gold a specific cause), and
    precision (valid cant_tell answers whose gold is cant_tell)."""
    valid = [r for r in rows if r["answer"].valid]
    gold = {r["incident_id"]: incidents[r["incident_id"]].meta["gold"]["cause"] for r in valid}
    ct = [r for r in valid if gold[r["incident_id"]] == "cant_tell"]
    sp = [r for r in valid if gold[r["incident_id"]] in SPECIFIC]
    said = [r for r in valid if r["answer"].cause == "cant_tell"]
    k_ct = sum(r["answer"].cause == "cant_tell" for r in ct)
    k_sp = sum(r["answer"].cause == "cant_tell" for r in sp)
    k_said = sum(gold[r["incident_id"]] == "cant_tell" for r in said)
    return {"gold_cant_tell": len(ct), "said_when_gold_cant_tell": k_ct, "recall": _pct(k_ct, len(ct)),
            "gold_specific": len(sp), "said_when_gold_specific": k_sp, "false_rate": _pct(k_sp, len(sp)),
            "said": len(said), "said_and_right": k_said, "precision": _pct(k_said, len(said))}


def decomposition(configs: dict, incidents: dict, variants: list[str]) -> tuple[list[str], dict]:
    lines = ["## Exploratory: valid, right event, right cause, and cant_tell, separately", "",
             "Per test type: answers that were valid; valid answers that named a gold first-fault event; of those, "
             "the ones that also named the gold cause; and joint accuracy among valid answers. Repeat 0.", "",
             "| Configuration | Test type | Items | Valid | Right event (of valid) | Right cause (given right event) | "
             "Joint (of valid) |", "|---|---|---:|---:|---:|---:|---:|"]
    out = {}
    for key, c in _repeat0(configs):
        entry = {}
        for v in variants:
            rows = [r for r in c.by_id.values() if r["variant"] == v]
            if not rows:
                continue
            d = decompose_rows(rows)
            entry[v] = d
            lines.append(f"| {_label(key)} | {v} | {d['n']} | {_fmt(d['valid_pct'])}% | "
                         f"{_fmt(d['event_pct_of_valid'])}% ({d['event']}) | {_fmt(d['cause_pct_given_event'])}% "
                         f"({d['cause_given_event']}) | {_fmt(d['joint_pct_of_valid'])}% |")
        entry["abstention"] = abstention(list(c.by_id.values()), incidents)
        out["|".join(map(str, key))] = entry
    lines += ["", "cant_tell, all test types, valid answers: said it when the gold is cant_tell (recall), said it when "
                  "the gold is a specific cause (false rate), and the share of its uses that were right (precision).",
              "", "| Configuration | Recall | False rate | Precision |", "|---|---:|---:|---:|"]
    for key, _ in _repeat0(configs):
        a = out["|".join(map(str, key))]["abstention"]
        lines.append(f"| {_label(key)} | {a['said_when_gold_cant_tell']}/{a['gold_cant_tell']} ({_fmt(a['recall'])}%) | "
                     f"{a['said_when_gold_specific']}/{a['gold_specific']} ({_fmt(a['false_rate'], 1)}%) | "
                     f"{a['said_and_right']}/{a['said']} ({_fmt(a['precision'])}%) |")
    lines.append("")
    return lines, out


# ------------------------------------------------------------------ knowable split


def knowable(c, incidents: dict, variant: str) -> dict:
    """Swap pairs split by the variant's gold cause: specific ('known') or cant_tell."""
    out = {}
    for kind in ("known", "cant_tell"):
        n = orig = ev = right = paired = 0
        for vs in c.by_base.values():
            if "original" not in vs or variant not in vs:
                continue
            g = incidents[vs[variant]["incident_id"]].meta["gold"]["cause"]
            if (g == "cant_tell") != (kind == "cant_tell"):
                continue
            o, x = vs["original"]["scores"], vs[variant]["scores"]
            n += 1
            orig += o["joint"]
            ev += x["strict"]
            right += x["joint"]
            paired += o["joint"] and x["joint"]
        out[kind] = {"n": n, "original_right": orig, "variant_event": ev, "variant_right": right, "paired": paired,
                     "original_pct": _pct(orig, n), "event_pct": _pct(ev, n), "variant_pct": _pct(right, n),
                     "paired_pct": _pct(paired, n), "conditional_pct": _pct(paired, orig)}
    return out


def knowable_split(configs: dict, incidents: dict) -> tuple[list[str], dict]:
    lines = ["## Exploratory: swaps whose new cause is knowable vs cant_tell", "",
             "Order and link swaps split by the gold cause of the swapped version: a specific cause (in this test "
             "set always network: a timeout or a missing route to a live machine) or cant_tell (a refused or "
             "reason-less fetch failure). Percent of base incidents; 'given original' is paired / right on the "
             "original. Repeat 0.", "",
             "| Configuration | Test type | New cause | Bases | Original right | Variant: right event | "
             "Variant: right | Paired | Variant right given original right |",
             "|---|---|---|---:|---:|---:|---:|---:|---:|"]
    out = {}
    for key, c in _repeat0(configs):
        for v in SWAPS:
            k = knowable(c, incidents, v)
            if not k["known"]["n"] and not k["cant_tell"]["n"]:
                continue
            out.setdefault("|".join(map(str, key)), {})[v] = k
            for kind in ("known", "cant_tell"):
                d = k[kind]
                lines.append(f"| {_label(key)} | {v} | {kind} | {d['n']} | {_fmt(d['original_pct'])}% | "
                             f"{_fmt(d['event_pct'])}% | {_fmt(d['variant_pct'])}% | {_fmt(d['paired_pct'], 1)}% | "
                             f"{d['paired']}/{d['original_right']} |")
    lines.append("")
    return lines, out


# ------------------------------------------------------------------ sensitivity to the audit's findings


def flags(incidents: dict) -> dict[str, dict[str, bool]]:
    return {iid: audit_checks.check(inc.to_dict()) for iid, inc in incidents.items()}


def _bases_with(c, fl: dict, flag: str, variants=None) -> set:
    return {r["base_id"] for r in c.by_id.values()
            if fl[r["incident_id"]].get(flag) and (variants is None or r["variant"] in variants)}


def _acc(rows) -> tuple[int, int]:
    rows = list(rows)
    return sum(r["scores"]["joint"] for r in rows), len(rows)


def _drop(c, variant: str, exclude: set) -> tuple[float | None, float | None]:
    """Accuracy on the variant alone and minus the original, on bases not in `exclude` (comparisons 3-4)."""
    keep = [vs for b, vs in c.by_base.items() if b not in exclude and "original" in vs and variant in vs]
    if not keep:
        return None, None
    a = _pct(sum(vs[variant]["scores"]["joint"] for vs in keep), len(keep))
    o = _pct(sum(vs["original"]["scores"]["joint"] for vs in keep), len(keep))
    return a, a - o


def _paired(c, variant: str, exclude: set) -> tuple[float | None, int]:
    prs = [vs["original"]["scores"]["joint"] and vs[variant]["scores"]["joint"]
           for b, vs in c.by_base.items() if b not in exclude and "original" in vs and variant in vs]
    return _pct(sum(prs), len(prs)), len(prs)


def sensitivity(configs: dict, incidents: dict) -> tuple[list[str], dict]:
    fl = flags(incidents)
    lines = ["## Exploratory: sensitivity to the audit's findings", "",
             "Each finding of the 50-item audit, counted over the whole test set by firstfault.audit_checks, and the "
             "affected numbers recomputed without the flagged items (or split by them). Repeat 0.", ""]
    out = {}
    rows_md = []
    for key, c in _repeat0(configs):
        k = "|".join(map(str, key))
        e = {}
        # 1. red herrings on a chain host that name another chain host: arguably not harmless
        rh = _bases_with(c, fl, "red_herring_names_chain", {"red_herring"})
        if any(r["variant"] == "red_herring" for r in c.by_id.values()):
            e["red_herring_names_chain"] = {"flagged": len(rh), "all": _drop(c, "red_herring", set()),
                                            "without": _drop(c, "red_herring", rh)}
        # 2. a connect timeout reported a few seconds after its source was killed or preempted
        et = _bases_with(c, fl, "early_timeout", {"original"})
        loss_orig = [r for r in c.by_id.values() if r["variant"] == "original"
                     and incidents[r["incident_id"]].meta["template"] in ("mem_yarn", "preempted")]
        if loss_orig:
            with_t = [r for r in loss_orig if r["base_id"] in et]
            no_t = [r for r in loss_orig if r["base_id"] not in et]
            net = lambda rs: sum(r["answer"].valid and r["answer"].cause == "network" for r in rs)  # noqa: E731
            e["early_timeout"] = {"flagged_bases": len(et),
                                  "original_with": _acc(with_t), "original_without": _acc(no_t),
                                  "network_with": net(with_t), "network_without": net(no_t),
                                  "red_herring_without": _drop(c, "red_herring", et),
                                  "flood_without": _drop(c, "flood", et),
                                  "red_herring_all": _drop(c, "red_herring", set()),
                                  "flood_all": _drop(c, "flood", set())}
        # 3. swaps whose source machine never logs again (the 'live machine' reading is not shown)
        e["swap_source_silent"] = {}
        for v in SWAPS:
            if not any(r["variant"] == v for r in c.by_id.values()):
                continue
            ss = _bases_with(c, fl, "swap_source_silent", {v})
            e["swap_source_silent"][v] = {"flagged": len(ss), "all": _paired(c, v, set()), "without": _paired(c, v, ss)}
        # 4. H4 with and without Spark's generic loss message in the log
        me = [r for r in c.by_id.values() if r["variant"] == "missing_evidence" and r["answer"].valid]
        if me:
            gen = lambda r: any(GENERIC_LOSS in x.message for x in incidents[r["incident_id"]].events)  # noqa: E731
            spec = lambda rs: (sum(r["answer"].cause in SPECIFIC for r in rs), len(rs))  # noqa: E731
            e["h4_generic_message"] = {"with": spec([r for r in me if gen(r)]), "without": spec([r for r in me if not gen(r)])}
        out[k] = e

        rhe = e.get("red_herring_names_chain")
        if rhe and rhe["all"][0] is not None:
            rows_md.append(f"| {_label(key)} | Red herring names a second chain host | {rhe['flagged']} bases | "
                           f"red herring accuracy {_fmt(rhe['all'][0])}% (Δ {_fmt(rhe['all'][1], 1)}) | "
                           f"{_fmt(rhe['without'][0])}% (Δ {_fmt(rhe['without'][1], 1)}) |")
        ete = e.get("early_timeout")
        if ete:
            (kw, nw), (ko, no) = ete["original_with"], ete["original_without"]
            rows_md.append(f"| {_label(key)} | Early connect timeout after a kill or preemption | {ete['flagged_bases']} "
                           f"bases | originals of those two stories: {_fmt(_pct(kw, nw))}% right, network said "
                           f"{ete['network_with']}/{nw} | others: {_fmt(_pct(ko, no))}% right, network said "
                           f"{ete['network_without']}/{no} |")
            for v in ("red_herring", "flood"):
                a, w = ete[f"{v}_all"], ete[f"{v}_without"]
                if a[0] is not None:
                    rows_md.append(f"| {_label(key)} | (same) | | {v.replace('_', ' ')} Δ {_fmt(a[1], 1)} | "
                                   f"without them Δ {_fmt(w[1], 1)} |")
        for v, s in e["swap_source_silent"].items():
            if s["flagged"]:
                rows_md.append(f"| {_label(key)} | {v.replace('_', ' ')} source never logs again | {s['flagged']} bases | "
                               f"paired {_fmt(s['all'][0], 1)}% of {s['all'][1]} | {_fmt(s['without'][0], 1)}% of "
                               f"{s['without'][1]} |")
        h4 = e.get("h4_generic_message")
        if h4:
            (kw, nw), (ko, no) = h4["with"], h4["without"]
            rows_md.append(f"| {_label(key)} | Spark's generic loss message (H4) | {nw} of {nw + no} valid | specific "
                           f"cause {kw}/{nw} ({_fmt(_pct(kw, nw))}%) with it | {ko}/{no} ({_fmt(_pct(ko, no))}%) "
                           f"without |")
    lines += ["| Configuration | Finding | Items | As reported (or with) | Without (or split) |",
              "|---|---|---|---|---|", *rows_md, ""]
    return lines, out
