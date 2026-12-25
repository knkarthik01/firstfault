import csv

from firstfault import audit_merge

FIELDS = ["item", "incident_id", "story", "variant", "gold_first_fault", "gold_cause", "plausible", "first_fault_ok",
          "cause_ok", "evidence_ok", "other_defensible_first_fault", "notes", "auditor"]


def row(item, **kw):
    base = dict(item=item, incident_id=f"test-{item}", story="s", variant="original", gold_first_fault="E1",
                gold_cause="memory", plausible="y", first_fault_ok="y", cause_ok="y", evidence_ok="y",
                other_defensible_first_fault="no", notes="first pass", auditor="Claude, first pass")
    base.update(kw)
    return base


def test_merge_takes_the_reviewers_answers_and_counts_changes():
    rows = [row("A01"), row("A02", cause_ok="?")]
    reviews = [{"item": "A02", "answers": {"plausible": "y", "first_fault_ok": "y", "cause_ok": "n", "evidence_ok": "y",
                                           "other_defensible_first_fault": "no"}, "note": "should be storage_service"}]
    merged, summary = audit_merge.merge(rows, reviews, "Karthik")
    assert merged[0] == rows[0]                                   # not reviewed: unchanged
    assert merged[1]["cause_ok"] == "n" and merged[1]["notes"] == "should be storage_service"
    assert merged[1]["auditor"].startswith("Karthik")
    assert summary["reviewed"] == 1 and summary["changed"] == [("A02", ["cause_ok"])]
    assert "| Gold cause right under the rules | 1 | 0 | 1 |" in audit_merge.table(summary)


def test_main_writes_the_csv(tmp_path):
    ai = tmp_path / "ai.csv"
    with ai.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerow(row("A01"))
    rv = tmp_path / "r.json"
    rv.write_text('[{"item": "A01", "answers": {"plausible": "?"}, "note": ""}]', encoding="utf-8")
    out = tmp_path / "audit.csv"
    assert audit_merge.main(["--ai", str(ai), "--reviews", str(rv), "--out", str(out)]) == 0
    got = list(csv.DictReader(out.open(encoding="utf-8")))
    assert got[0]["plausible"] == "?" and got[0]["notes"] == "first pass"
