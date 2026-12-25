"""Collect every number the briefing deck shows into one JSON file, from saved artifacts only.

    python report/deck/deck_numbers.py --gate runs/gate --analysis runs/analysis-test \
        --repeats runs/analysis-repeats --audit-incidents <test run>/incidents.jsonl --out runs/deck/numbers.json

build_deck.js reads that file; no number in the deck is typed by hand.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # projects/firstfault

from firstfault import audit_checks  # noqa: E402
from firstfault.charts import load_results  # noqa: E402

VARIANTS = ["original", "order_swap", "link_swap", "missing_evidence", "red_herring", "flood", "reword_rename"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gate", type=Path, required=True)
    ap.add_argument("--analysis", type=Path, required=True)
    ap.add_argument("--repeats", type=Path, required=True)
    ap.add_argument("--audit-incidents", type=Path, required=True)
    ap.add_argument("--audit-csv", type=Path, help="runs/audit/audit_ai.csv, for the first-pass tallies")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)

    _, values, counts = load_results(a.gate)
    methods = sorted({m for m, _ in values})
    gate = {m: {v: 100 * sum(values[(m, v)]) / counts[v] for v in VARIANTS if counts.get(v)} for m in methods}
    res = json.loads((a.analysis / "results.json").read_text(encoding="utf-8"))
    rep = json.loads((a.repeats / "results.json").read_text(encoding="utf-8"))
    incidents = [json.loads(x) for x in a.audit_incidents.read_text(encoding="utf-8").splitlines() if x.strip()]
    out = {
        "gate": gate,
        "configs": res["configs"],
        "summary": res["summary"],
        "comparisons": res["comparisons"],
        "h4": res["h4"],
        "looser_rule": res.get("looser_rule", {}),
        "repeat_agreement": rep.get("repeat_agreement", {}),
        "audit_population": audit_checks.summarize(incidents),
        "items": len(incidents),
        "gold_cant_tell_pct": {v: 100 * sum(i["meta"]["gold"]["cause"] == "cant_tell" for i in incidents
                                           if i["meta"]["variant"] == v)
                                  / max(1, sum(i["meta"]["variant"] == v for i in incidents))
                               for v in VARIANTS},
    }
    if a.audit_csv and a.audit_csv.exists():
        import csv
        import collections
        rows = list(csv.DictReader(a.audit_csv.open(encoding="utf-8")))
        out["audit_sample"] = {col: dict(collections.Counter(r[col] for r in rows))
                               for col in ("plausible", "first_fault_ok", "cause_ok", "evidence_ok",
                                           "other_defensible_first_fault")}
        out["audit_sample"]["n"] = len(rows)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1, sort_keys=True), encoding="utf-8")
    print(f"Wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
