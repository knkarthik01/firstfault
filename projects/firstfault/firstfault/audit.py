"""Build the hand-audit packet: a stratified sample of items with their gold answers spelled out.

    python -m firstfault.audit --split dev --out runs/audit-dev
    python -m firstfault.audit --split test --after-prompt-freeze --out runs/audit

Every (story, test type) cell gets at least one item; the rest of the sample goes to the
answer-changing tests, where the labels are hardest. Writes `packet.md` (questions, gold lines,
and the full F3 input per item) and `audit.csv` (one row per item, judgment columns left blank).

Audit test items only after the prompts are frozen, so that reading test stories cannot shape
the prompts (PLAN.md, schedule). Generated files stay under ignored runs/.
"""

from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

from . import generator as G
from .formats import f3_timeline_links

WHAT_CHANGED = {
    "original": "Nothing: the base incident.",
    "order_swap": "Only times changed: the fetch-failure chain moved 30–45 s before the original fault, "
                  "while the source machine was still working.",
    "link_swap": "The failed block now comes from a different, healthy executor (see the known facts). "
                 "The original fault is still in the logs but explains nothing.",
    "missing_evidence": "Lines that report the cause were deleted, and reasons repeated downstream were "
                        "replaced with Spark's generic message.",
    "red_herring": "One harmless WARN or ERROR line was added 3–20 s before the first fault.",
    "flood": "The visible symptom was repeated by other tasks.",
    "reword_rename": "Hosts and executor IDs were renamed; some lines use another Hadoop version's wording.",
    "normal_run": "No failure; a few harmless warnings.",
}
QUESTIONS = [
    "Plausible: could this sequence of lines happen in a real Spark-on-YARN job?",
    "First fault: is the gold first-fault line the one you would blame? Could a careful engineer defend another?",
    "Cause: is the gold cause right under TASK_SPEC's cause rules?",
    "Evidence: is there one required line per causal step, and are they the right ones?",
]
COLUMNS = ["item", "incident_id", "story", "variant", "gold_first_fault", "gold_cause",
           "plausible", "first_fault_ok", "cause_ok", "evidence_ok", "other_defensible_first_fault", "notes"]
CHANGE = ("order_swap", "link_swap", "missing_evidence")


def sample(items, n: int, seed: int):
    rng = random.Random(f"audit:{seed}")
    cells = {}
    for inc in items:
        cells.setdefault((inc.meta["template"], inc.meta["variant"]), []).append(inc)
    picked = [rng.choice(cells[k]) for k in sorted(cells)]
    if len(picked) > n:
        raise SystemExit(f"--n must be at least {len(picked)} to cover every (story, test type) cell")
    rest = [i for i in items if i not in picked and i.meta["variant"] in CHANGE]
    picked += rng.sample(rest, min(n - len(picked), len(rest)))
    return sorted(picked, key=lambda i: (i.meta["template"], i.meta["variant"], i.incident_id))


def lines_for(inc, ids):
    by_id = {e.event_id: e for e in inc.events}
    events = sorted((by_id[i] for i in ids if i in by_id), key=lambda e: e.ts)
    return [f"[{e.event_id}] {e.attrs['clock']} {e.host} {e.level} {e.component}: {e.message}" for e in events]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=["dev", "test"], default="dev")
    ap.add_argument("--n-base", type=int, default=240, help="base incidents in the set being audited")
    ap.add_argument("--seed", type=int, default=388)
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--after-prompt-freeze", action="store_true",
                    help="required for --split test: confirms the prompts are already frozen")
    ap.add_argument("--out", default="runs/audit")
    a = ap.parse_args(argv)
    if a.split == "test" and not a.after_prompt_freeze:
        raise SystemExit("Audit test items only after the prompts are frozen; then add --after-prompt-freeze.")
    templates = G.DEV_TEMPLATES if a.split == "dev" else G.TEST_TEMPLATES
    items = G.build(templates, a.n_base, a.seed, a.split)
    chosen = sample(items, a.n, a.seed)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    md = [f"# FirstFault hand audit ({a.split}, {len(chosen)} items)", "",
          f"Dataset SHA-256: `{G.dataset_hash(items)}` (seed {a.seed}, {a.n_base} base incidents).", "",
          "For each item, answer in `audit.csv`:", ""] + [f"{k}. {q}" for k, q in enumerate(QUESTIONS, 1)]
    md += ["", "Use y, n, or ? and say why in notes. Rules: TASK_SPEC.md, \"Cause values\" and \"Gold answers\".", ""]
    rows = []
    for k, inc in enumerate(chosen, 1):
        g = inc.meta["gold"]
        item = f"A{k:02d}"
        md += [f"## {item} · {inc.meta['template']} · {inc.meta['variant']}", "",
               f"`{inc.incident_id}`, {len(inc.events)} lines. {WHAT_CHANGED[inc.meta['variant']]}", "",
               f"**Gold cause:** `{g['cause']}`", "", "**Gold first fault** (any of these):", "", "```text",
               *(lines_for(inc, g["first_fault"]) or ["none"]), "```", ""]
        if g["required"]:
            md += ["**Required evidence**, one line per step:", ""]
            for step, ids in enumerate(g["required"], 1):
                md += [f"Step {step}:", "```text", *lines_for(inc, ids), "```"]
            md.append("")
        md += ["<details><summary>Full input (F3)</summary>", "", "```text", f3_timeline_links(inc), "```", "",
               "</details>", ""]
        rows.append({"item": item, "incident_id": inc.incident_id, "story": inc.meta["template"],
                     "variant": inc.meta["variant"], "gold_first_fault": " ".join(g["first_fault"]),
                     "gold_cause": g["cause"]})
    (out / "packet.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    with (out / "audit.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {out / 'packet.md'} and {out / 'audit.csv'} ({len(chosen)} items).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
