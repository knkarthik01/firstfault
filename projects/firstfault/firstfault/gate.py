"""Pre-model checks on the generated benchmark (TASK_SPEC "Baselines" and the pre-registration gate).

Usage:
    python -m firstfault.gate [--n-base 240] [--seed 388] [--out PATH] [--artifacts-dir DIR]

Builds dev and test sets from disjoint failure stories (templates), runs the rule
baselines, the structure oracle, and the cheat detector, prints a Markdown report,
and exits non-zero if any gate fails.
"""

from __future__ import annotations

import argparse
import collections
import sys
import json
from dataclasses import asdict
from pathlib import Path
from importlib.metadata import version

from sysreason.events import write_jsonl

from . import baselines as B
from . import generator as G
from .scoring import score

VARIANTS = ["original", "order_swap", "link_swap", "missing_evidence", "red_herring", "flood", "reword_rename",
            "normal_run"]
DIR = ["order_swap", "link_swap", "missing_evidence"]
MIN_DIR_ITEMS = 150          # per answer-changing test type, at the planned size
PLANNED_N_BASE = 240         # 40 base incidents per test story
MAX_LINES = 360              # cost bound: the longest base incidents plus a x150 flood
S1 = "S1 text-only trace-back"  # added after the test run (decision 0013): applies the written rules to the text
SOLVERS = {"Structure oracle", S1}   # methods meant to solve every item; the surface-rule checks skip them


def run(n_base: int, seed: int, artifacts_dir: str | None = None) -> tuple[str, bool]:
    dev = G.build(G.DEV_TEMPLATES, max(20, n_base // 2), seed, "dev")
    test = G.build(G.TEST_TEMPLATES, n_base, seed, "test")
    joint = collections.defaultdict(lambda: collections.defaultdict(list))
    by_item = collections.defaultdict(dict)       # method -> (base_id, variant) -> joint correct
    predictions = []
    for inc in test:
        vals = {e.event_id: e.attrs["v"] for e in inc.events}
        for name, ans in (("R1 first error", B.r1_first_error(inc)), ("R2 loudest", B.r2_loudest(inc)),
                          ("R3 most repeated", B.r3_most_repeated(inc)), ("R4 last 30 lines", B.r4_last_lines(inc)),
                          ("R5 first error, always cant_tell", B.r5_first_error_cant_tell(inc)),
                          ("Structure oracle", B.oracle(inc, vals)),
                          (S1, B.s1_trace_back(inc))):
            ok = score(ans, inc)["joint"]
            joint[name][inc.meta["variant"]].append(ok)
            by_item[name][(inc.meta["base_id"], inc.meta["variant"])] = ok
            predictions.append({"incident_id": inc.incident_id, "method": name, "answer": asdict(ans)})
    cd = B.CheatDetector().fit(dev)
    maj = collections.Counter(i.meta["gold"]["cause"] for i in dev).most_common(1)[0][0]
    cheat, majc = collections.defaultdict(list), collections.defaultdict(list)
    for inc in test:
        ans = cd.predict(inc)
        cheat[inc.meta["variant"]].append(score(ans, inc)["cause"])
        predictions.append({"incident_id": inc.incident_id, "method": "Cheat detector", "answer": asdict(ans)})
        majc[inc.meta["variant"]].append(inc.meta["gold"]["cause"] == maj)

    def pct(xs):
        return 100 * sum(xs) / len(xs) if xs else float("nan")

    # Does a flood move the repetition-based rule? Compare R3's pick (by message shape) on original vs flood.
    from .scoring import normalize
    pairs = collections.defaultdict(dict)
    for inc in test:
        pairs[inc.meta["base_id"]][inc.meta["variant"]] = inc
    r3_moves = []
    for vs in pairs.values():
        if "original" in vs and "flood" in vs:
            shape = [{e.event_id: normalize(e.message) for e in x.events}.get(B.r3_most_repeated(x).first_fault)
                     for x in (vs["original"], vs["flood"])]
            r3_moves.append(shape[0] != shape[1])

    counts = collections.Counter(i.meta["variant"] for i in test)
    sizes = sorted(len(i.events) for i in test)
    lines = [f"# Gate report (seed {seed}, {n_base} test base incidents)", "",
             "Synthetic construction checks only; no LLM results. Dev and test use different failure stories "
             "(one per family on each side).", "",
             f"- Dev stories: {', '.join(G.DEV_TEMPLATES)}",
             f"- Test stories: {', '.join(G.TEST_TEMPLATES)}",
             f"- Test items: {len(test)}; dev items: {len(dev)}; test SHA-256: `{G.dataset_hash(test)}`",
             f"- Lines per incident: min {sizes[0]}, median {sizes[len(sizes) // 2]}, max {sizes[-1]}",
             "- Items per test type: " + ", ".join(f"{v} {counts[v]}" for v in VARIANTS), "",
             "## Joint accuracy of rules and oracle (test)", "",
             "| Method | " + " | ".join(VARIANTS) + " |", "|---|" + "---:|" * len(VARIANTS)]
    for name, d in joint.items():
        lines.append(f"| {name} | " + " | ".join(f"{pct(d[v]):.0f}%" for v in VARIANTS) + " |")
    lines += ["", "R5 is a degenerate strategy, reported so the answer-changing scores can be read against it. S1 (added "
              "after the test run, decision 0013) reads only the F2 text and applies TASK_SPEC's rules; it was written "
              "on the dev stories.", "",
              "## Answer-changing tests, paired (joint-correct on the original and the variant)", "",
              "| Method | " + " | ".join(DIR) + " |", "|---|" + "---:|" * len(DIR)]
    for name, d in by_item.items():
        cells = []
        for v in DIR:
            both = [d[(b, "original")] and ok for (b, var), ok in d.items() if var == v and (b, "original") in d]
            cells.append(f"{pct(both):.0f}%")
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    lines += ["", f"## Cheat detector (bag of words → cause), trained on dev; majority cause = `{maj}`", "",
              "| Test type | Cheat detector | Majority | Gap |", "|---|---:|---:|---:|"]
    for v in VARIANTS:
        lines.append(f"| {v} | {pct(cheat[v]):.0f}% | {pct(majc[v]):.0f}% | {pct(cheat[v]) - pct(majc[v]):+.0f} |")

    checks = {
        "oracle ≥ 99% on every test type": all(pct(joint["Structure oracle"][v]) >= 99 for v in VARIANTS if counts[v]),
        "cheat detector ≤ majority + 10 pts on DIR tests": all(pct(cheat[v]) <= pct(majc[v]) + 10 for v in DIR),
        "R1 fails red herrings (≥ 20 pts below its originals)":
            pct(joint["R1 first error"]["red_herring"]) <= pct(joint["R1 first error"]["original"]) - 20,
        "R2 fails link swaps (≤ 10%)": pct(joint["R2 loudest"]["link_swap"]) <= 10,
        f"floods change R3's pick on ≥ 80% of pairs (measured {pct(r3_moves):.0f}%)": pct(r3_moves) >= 80,
        "all rules ≤ 15% on link swaps": all(pct(joint[n]["link_swap"]) <= 15 for n in joint if n not in SOLVERS),
        f"incidents have 20-{MAX_LINES} lines": sizes[0] >= 20 and sizes[-1] <= MAX_LINES,
        "dev and test stories are disjoint": not set(G.DEV_TEMPLATES) & set(G.TEST_TEMPLATES),
        "every failure family has a story in both dev and test":
            {G.FAMILY[t] for t in G.DEV_TEMPLATES} == {G.FAMILY[t] for t in G.TEST_TEMPLATES} == set(G.FAMILY.values()),
    }
    skipped = []
    if n_base >= PLANNED_N_BASE:
        checks[f"≥ {MIN_DIR_ITEMS} test items per answer-changing test ("
               + ", ".join(f"{v} {counts[v]}" for v in DIR) + ")"] = all(counts[v] >= MIN_DIR_ITEMS for v in DIR)
    else:
        skipped.append(f"≥ {MIN_DIR_ITEMS} items per answer-changing test (needs --n-base ≥ {PLANNED_N_BASE})")
    lines += ["", "## Gate checks", ""] + [f"- {'pass' if ok else 'FAIL'}: {k}" for k, ok in checks.items()]
    lines += [f"- skipped: {k}" for k in skipped]
    if artifacts_dir:
        dest = Path(artifacts_dir)
        dest.mkdir(parents=True, exist_ok=True)
        write_jsonl(test, dest / "incidents.jsonl")
        with (dest / "predictions.jsonl").open("w", encoding="utf-8") as stream:
            for row in predictions:
                stream.write(json.dumps(row, sort_keys=True) + "\n")
        (dest / "manifest.json").write_text(json.dumps({
            "synthetic": True, "seed": seed, "n_base": n_base,
            "test_sha256": G.dataset_hash(test), "gate_passed": all(checks.values()),
            "checks": checks, "skipped_checks": skipped,
            "dev_templates": G.DEV_TEMPLATES, "test_templates": G.TEST_TEMPLATES,
            "environment": {"python": sys.version.split()[0], "scikit_learn": version("scikit-learn")},
            "split_note": "Template-held-out: dev and test use disjoint failure stories, one per family on each side.",
        }, indent=2) + "\n", encoding="utf-8")
    return "\n".join(lines) + "\n", all(checks.values())


def main(argv=None) -> int:
    # Windows redirected consoles can default to cp1252; reports contain Unicode.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-base", type=int, default=PLANNED_N_BASE)
    ap.add_argument("--seed", type=int, default=388)
    ap.add_argument("--out")
    ap.add_argument("--artifacts-dir", help="Save synthetic incidents, predictions, and a run manifest (use runs/).")
    a = ap.parse_args(argv)
    if a.n_base < len(G.TEST_TEMPLATES):
        ap.error(f"--n-base must be at least {len(G.TEST_TEMPLATES)} to cover every test story")
    report, ok = run(a.n_base, a.seed, a.artifacts_dir)
    print(report)
    if a.out:
        dest = Path(a.out)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(report, encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
