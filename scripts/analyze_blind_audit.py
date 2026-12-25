"""Score independently committed human diagnoses; never manufacture reviewer rows."""
from __future__ import annotations
import argparse
import itertools
import json
from collections import Counter, defaultdict
from pathlib import Path

from sysreason.events import read_jsonl
from firstfault import audit, generator as G
from firstfault.schema import CAUSES

QUESTIONS = {
    "plausible": {"y", "n", "?"},
    "first_fault_ok": {"y", "n", "?"},
    "cause_ok": {"y", "n", "?"},
    "evidence_ok": {"y", "n", "?"},
    "other_defensible_first_fault": {"yes", "no", "?"},
}


def kappa(a, b):
    if len(a) != len(b) or not a:
        return None
    n = len(a)
    p = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[o] * cb[o] for o in set(ca) | set(cb)) / n**2
    return None if expected == 1 else (p - expected) / (1 - expected)


def analyze(items, rows):
    dataset_sha = G.dataset_hash(items)
    sample = {f"A{i:02d}": inc for i, inc in enumerate(audit.sample(items, 50, 388), 1)}
    per = defaultdict(dict)
    invalid = []
    for row in rows:
        reviewer = row.get("reviewer", "").strip()
        item = row.get("item")
        inc = sample.get(item)
        if not reviewer or inc is None or row.get("incident_id") != inc.incident_id:
            raise ValueError("unknown reviewer or sample item/incident mismatch")
        if row.get("dataset_sha256") != dataset_sha or row.get("revealed") is not True:
            raise ValueError("review not committed for this frozen dataset")
        if item in per[reviewer]:
            raise ValueError("duplicate reviewer/item; do not count twice")
        judgment = row.get("answers", {})
        if any(judgment.get(q) not in legal for q, legal in QUESTIONS.items()):
            raise ValueError(f"{reviewer}/{item}: missing or invalid audit judgment")
        f = row.get("blind_first_fault", "").strip()
        f = f.lower() if f.lower() in {"none", "unsure"} else f.upper()
        c = row.get("blind_cause")
        if f not in {e.event_id for e in inc.events} | {"none", "unsure"} or c not in set(CAUSES) | {"unsure"}:
            invalid.append({"reviewer": reviewer, "item": item})
            f, c = "invalid", "invalid"
        g = inc.meta["gold"]
        per[reviewer][item] = {
            "event": f, "cause": c, "event_match": f in g["first_fault"],
            "cause_match": c == g["cause"], "joint": f in g["first_fault"] and c == g["cause"],
            "judgments": judgment,
        }
    reviewers = {}
    for who, rr in sorted(per.items()):
        vals = list(rr.values())
        reviewers[who] = {"observed": len(vals), "planned": len(sample),
                          "event_match": sum(x["event_match"] for x in vals),
                          "cause_match": sum(x["cause_match"] for x in vals),
                          "joint_match": sum(x["joint"] for x in vals),
                          "unsure": sum("unsure" in (x["event"], x["cause"]) for x in vals),
                          "invalid": sum(x["event"] == "invalid" for x in vals),
                          "post_reveal": {q: dict(Counter(x["judgments"][q] for x in vals)) for q in QUESTIONS}}
    overlap = []
    for a, b in itertools.combinations(sorted(per), 2):
        matched = sorted(set(per[a]) & set(per[b]))
        valid = [i for i in matched if all(per[r][i]["event"] != "invalid" for r in (a, b))]
        aa, bb = [per[a][i] for i in valid], [per[b][i] for i in valid]
        overlap.append({"reviewers": [a, b], "overlap": len(matched), "valid_overlap": len(valid),
                        "same_event": sum(x["event"] == y["event"] for x, y in zip(aa, bb)),
                        "same_cause": sum(x["cause"] == y["cause"] for x, y in zip(aa, bb)),
                        "same_diagnosis": sum((x["event"], x["cause"]) == (y["event"], y["cause"]) for x, y in zip(aa, bb)),
                        "cause_kappa": kappa([x["cause"] for x in aa], [y["cause"] for y in bb]),
                        "disagreement_items": [i for i, x, y in zip(valid, aa, bb)
                                               if (x["event"], x["cause"]) != (y["event"], y["cause"])]})
    return {"dataset_sha256": dataset_sha, "planned_sample_items": len(sample),
            "reviewers": reviewers, "pairs": overlap, "invalid_responses": invalid,
            "status": "no human reviews" if not reviewers else "observed independent judgments; no adjudication",
            "interpretation": "Match against construction labels is agreement, not independent gold accuracy."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--incidents", required=True, type=Path)
    p.add_argument("--reviews", nargs="*", type=Path, default=[])
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    items = list(read_jsonl(args.incidents))
    rows = []
    for path in args.reviews:
        rows.extend(json.loads(path.read_text(encoding="utf-8")))
    result = analyze(items, rows)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
