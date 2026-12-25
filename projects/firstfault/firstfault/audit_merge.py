"""Fold a reviewer's verdicts on the 50 audited items into audit.csv, and summarize the audit.

    python -m firstfault.audit_merge --ai runs/audit/audit_ai.csv --reviews reviews.json --out runs/audit/audit.csv

`reviews.json` holds the review page's saved documents (a list of objects with `item`, `answers` and `note`),
as read from the "FirstFault Audit Review" artifact's `reviews` collection. Items without a review keep the
first-pass answers and are counted as not reviewed. The summary table matches notes/audit_first_pass.md.
"""

import argparse
import collections
import csv
import json
from pathlib import Path

QUESTIONS = ("plausible", "first_fault_ok", "cause_ok", "evidence_ok", "other_defensible_first_fault")
LABELS = {"plausible": "Plausible as a real Spark-on-YARN log", "first_fault_ok": "Gold first fault is the line to blame",
          "cause_ok": "Gold cause right under the rules", "evidence_ok": "Required evidence right",
          "other_defensible_first_fault": "A careful engineer could defend another first fault"}


def merge(ai_rows: list[dict], reviews: list[dict], reviewer: str) -> tuple[list[dict], dict]:
    by_item = {r["item"]: r for r in reviews}
    out, changed = [], []
    for row in ai_rows:
        rev = by_item.get(row["item"])
        new = dict(row)
        if rev:
            for q in QUESTIONS:
                if q in rev.get("answers", {}):
                    new[q] = rev["answers"][q]
            diffs = [q for q in QUESTIONS if new[q] != row[q]]
            if diffs:
                changed.append((row["item"], diffs))
            note = (rev.get("note") or "").strip()
            new["notes"] = note or row["notes"]
            new["auditor"] = f"{reviewer} (reviewed Claude's first pass)"
        out.append(new)
    summary = {"reviewed": sum(r["item"] in by_item for r in ai_rows), "items": len(ai_rows), "changed": changed,
               "counts": {q: dict(collections.Counter(r[q] for r in out)) for q in QUESTIONS}}
    return out, summary


def table(summary: dict) -> str:
    lines = ["| Question | Yes | Unsure | No |", "|---|---:|---:|---:|"]
    for q in QUESTIONS:
        c = summary["counts"][q]
        yes, no = (c.get("y", 0), c.get("n", 0)) if q != "other_defensible_first_fault" else (c.get("yes", 0), c.get("no", 0))
        lines.append(f"| {LABELS[q]} | {yes} | {c.get('?', 0)} | {no} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ai", type=Path, required=True, help="the first pass, audit_ai.csv")
    ap.add_argument("--reviews", type=Path, required=True, help="JSON list of saved reviews")
    ap.add_argument("--out", type=Path, required=True, help="where to write the merged audit.csv")
    ap.add_argument("--reviewer", default="Karthik")
    a = ap.parse_args(argv)
    rows = list(csv.DictReader(a.ai.open(encoding="utf-8")))
    reviews = json.loads(a.reviews.read_text(encoding="utf-8"))
    merged, summary = merge(rows, reviews, a.reviewer)
    with a.out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(merged)
    print(f"Reviewed {summary['reviewed']} of {summary['items']}; changed from the first pass: "
          + (", ".join(f"{i} ({', '.join(d)})" for i, d in summary["changed"]) or "none"))
    print(table(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
