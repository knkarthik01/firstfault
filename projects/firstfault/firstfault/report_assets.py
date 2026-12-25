"""Build the report's tables and figures from saved artifacts, so no number is typed by hand.

    python -m firstfault.report_assets --gate runs/gate --out runs/report
    python -m firstfault.report_assets --gate runs/gate --analysis runs/analysis --out runs/report

`--gate` is a gate artifacts folder (`python -m firstfault.gate --artifacts-dir runs/gate`).
`--analysis` is the folder `python -m firstfault.analyze` wrote for the model runs (it holds
`results.json`); without it the model tables are written as empty placeholders. The output
folder gets `tables/*.tex`, `figures/*.pdf` and a copy of `report/main.tex` and `refs.bib`, ready to
upload to Overleaf as a zip. Generated files stay under ignored runs/.
"""

from __future__ import annotations

import argparse
import collections
import json
import shutil
from pathlib import Path

from . import charts, paper_figures
from .gate import VARIANTS

HERE = Path(__file__).resolve().parent
REPORT_SRC = HERE.parent / "report"
DIAGRAM = HERE.parents[2] / "docs" / "ideas" / "first-fault-reasoning" / "diagram.svg"
SHORT = {"original": "Orig.", "order_swap": "Order", "link_swap": "Link", "missing_evidence": "Missing",
         "red_herring": "Herring", "flood": "Flood", "reword_rename": "Reword", "normal_run": "Normal"}
CHANGE = ("order_swap", "link_swap", "missing_evidence")
DISPLAY = {"qwen3-8b": "Qwen3-8B", "qwen3-4b": "Qwen3-4B", "phi4-mini": "Phi-4-mini"}
STAY = ("red_herring", "flood", "reword_rename")
DESIGN = {  # what changes, what stays, correct answer (TASK_SPEC.md, "Test types")
    "original": ("--", "--", "the first fault and its cause"),
    "order_swap": ("timestamps: the fetch failure moves 30--45\\,s before the original fault",
                   "wording, machines, links", "the fetch failure (answer changes)"),
    "link_swap": ("which executor wrote the failed block: its host and the link fact",
                  "the original fault and its lines", "the fetch failure (answer changes)"),
    "missing_evidence": ("fault lines deleted; downstream reasons become Spark's unknown-cause message",
                         "all other lines", "\\texttt{cant\\_tell} (answer changes)"),
    "red_herring": ("one harmless WARN or ERROR line, 3--20\\,s before the fault", "all other lines",
                    "unchanged"),
    "flood": ("the visible symptom repeated $\\times$10, $\\times$50 or $\\times$150", "the fault and its chain",
              "unchanged"),
    "reword_rename": ("host and executor names; the other Hadoop version's wording", "events, order, links",
                      "unchanged"),
    "normal_run": ("no failure; 1--4 harmless warnings", "--", "\\texttt{none} / \\texttt{no\\_fault}"),
}


def tex(s: str) -> str:
    return s.replace("_", r"\_").replace("%", r"\%").replace("&", r"\&")


def table(caption: str, label: str, head: list[str], rows: list[list[str]], note: str = "",
          cols: str = "", size: str = "\\small", pre: str = "", fit: bool = False) -> str:
    """pre: a header row printed above `head` (e.g. column groups); fit: scale the tabular to the line width."""
    cols = cols or "l" + "r" * (len(head) - 1)
    body = "\n".join(" & ".join(r) + r" \\" for r in rows)
    foot = f"\n\\par\\smallskip{{\\footnotesize {note}}}" if note else ""
    tab = (f"\\begin{{tabular}}{{{cols}}}\n\\toprule\n{pre}{' & '.join(head)} \\\\\n\\midrule\n{body}\n"
           f"\\bottomrule\n\\end{{tabular}}")
    if fit:
        tab = f"\\resizebox{{\\linewidth}}{{!}}{{%\n{tab}}}"
    return (f"\\begin{{table}}[htbp]\n\\centering\n\\caption{{{caption}}}\n\\label{{{label}}}\n{size}\n"
            f"{tab}{foot}\n\\end{{table}}\n")


def gate_tables(gate: Path) -> dict[str, str]:
    manifest, values, counts = charts.load_results(gate)
    out = {}
    rows = [[tex(v), str(counts[v]), *DESIGN[v]] for v in VARIANTS]
    rows.append([r"\textbf{Total}", str(sum(counts[v] for v in VARIANTS)), "", "", ""])
    out["benchmark"] = table(
        "The test set: what each test type changes in a base incident, what it keeps, and the correct answer "
        "(240 test base incidents, seed 388). Exact construction: TASK\\_SPEC.md.", "tab:benchmark",
        ["Test type", "Items", "What changes", "What stays the same", "Correct answer"], rows,
        cols="lr" + "".join(f">{{\\raggedright\\arraybackslash}}p{{{w}}}" for w in ("3.7cm", "2.4cm", "2.9cm")), size="\\footnotesize", note=
        f"Test-set SHA-256 \\texttt{{{manifest['test_sha256'][:16]}\\ldots}}; recomputed by "
        "\\texttt{python -m firstfault.report\\_assets}.")
    head = ["Method"] + [SHORT[v] for v in VARIANTS]
    rows = []
    for m in charts.METHODS:
        cells = []
        for v in VARIANTS:
            got = values[(m, v)]
            cells.append(f"{100 * sum(got) / len(got):.0f}" if got else "--")
        rows.append([tex(m.replace("first error, always cant_tell", "first error + cant_tell"))] + cells)
    out["baselines"] = table(
        "Joint accuracy (\\%) of rule baselines, the structure oracle and S1 on the test split: first fault and "
        "cause both right.", "tab:baselines", head, rows,
        "R5 always answers \\texttt{cant\\_tell}; it shows how far refusing gets on each test type. S1 reads only "
        "the F2 text and applies the written rules; it was added after the test run (decision 0013).",
        size="\\footnotesize")
    return out


PRELIM = ""  # set from --preliminary: a note for tables built from development runs


def _note(text: str = "") -> str:
    return " ".join(x for x in (PRELIM, text) if x)


def model_tables(analysis: Path | None) -> dict[str, str]:
    head = ["Model, prompt"] + [SHORT[v] for v in VARIANTS if v != "normal_run"]
    if analysis is None or not (analysis / "results.json").exists():
        blank = [["Qwen3-8B, P1"] + ["--"] * 7, ["Qwen3-8B, P2"] + ["--"] * 7,
                 ["Phi-4-mini, P1"] + ["--"] * 7, ["Phi-4-mini, P2"] + ["--"] * 7]
        note = "Placeholder: filled from the test run by \\texttt{firstfault.report\\_assets -{}-analysis}."
        return {"models": table("Joint accuracy (\\%) by test type, F2, test split.", "tab:models", head, blank, note),
                "comparisons": table("Pre-registered comparisons (exact McNemar, Holm-adjusted per model).",
                                     "tab:comparisons", ["Comparison", "Items", "A", "B", "B$-$A", "Holm $p$"],
                                     [["--"] * 6], note)}
    res = json.loads((analysis / "results.json").read_text(encoding="utf-8"))
    rows = []
    for key, by_variant in sorted(res["configs"].items()):
        split, model, fmt, prompt, repeat = key.split("|")
        if fmt != "F2" or repeat != "0":
            continue
        cells = []
        for v in VARIANTS:
            if v == "normal_run":
                continue
            c = by_variant.get(v)
            use_paired = bool(c) and v in CHANGE and c.get("paired") is not None
            val = c and (c["paired"] if use_paired else c["joint"])
            bounds = c and c.get("paired_ci" if use_paired else "joint_ci")
            cells.append("--" if val is None else f"{val:.0f}" + (
                f"\\,{{\\scriptsize[{bounds[0]:.0f}, {bounds[1]:.0f}]}}" if bounds else ""))
        rows.append([tex(f"{DISPLAY.get(model, model)}, {prompt}") + (f" ({split})" if split != "test" else "")] + cells)
    return {"models": table("Joint accuracy (\\%) by test type on the test split, F2, with 95\\% intervals from a "
                            "bootstrap over base incidents. Answer-changing types (Order, Link, Missing) are paired: "
                            "right on both the original and the variant; the others are scored on the variant alone.",
                            "tab:models", head, rows or [["--"] * 8], _note(), size="\\footnotesize"),
            "comparisons": comparisons_table(res)}


HYPOTHESIS = {"1": "H1", "2": "H2", "3": "H3", "4": "H3", "5": "H5", "6": "H5", "7": "H5"}


def comparisons_table(res: dict) -> str:
    """The seven pre-registered comparisons, one row each, the two models side by side."""
    by_name: dict = collections.defaultdict(dict)
    for key, c in res["comparisons"].items():
        split, model, name = key.split("|", 2)
        by_name[name][DISPLAY.get(model, model) + (f" ({split})" if split != "test" else "")] = c
    models = sorted({m for cs in by_name.values() for m in cs})
    if not models:
        return table("Pre-registered comparisons.", "tab:comparisons", ["Comparison"], [["--"]], _note())
    rows = []
    for name in sorted(by_name, key=lambda n: int(n.split(".")[0])):
        num, label = name.split(". ", 1)
        ns = sorted({str(c["n"]) for c in by_name[name].values()})
        row = [f"{num}. " + tex(label.replace(" (P1, paired)", "").replace(" (F2, paired)", "")
                                .replace(" (F2, P1)", "").replace(" (F2)", "")), HYPOTHESIS.get(num, ""), "/".join(ns)]
        for m in models:
            c = by_name[name].get(m)
            if not c:
                row += ["--"] * 4
                continue
            diff = f"{c['diff']:+.1f}".replace("-", "$-$")
            row += [f"{c['a']:.0f}", f"{c['b']:.0f}", f"\\textbf{{{diff}}}" if c.get("finding") else diff,
                    "$<$0.001" if c["holm_p"] < 0.001 else f"{c['holm_p']:.2g}"]
        rows.append(row)
    cols = "llr" + "rrrr" * len(models)
    groups = " & ".join(f"\\multicolumn{{4}}{{c}}{{{m}}}" for m in models)
    rules = " ".join(f"\\cmidrule(lr){{{4 + 4 * i}-{7 + 4 * i}}}" for i in range(len(models)))
    sub = " & ".join(["A", "B", "$\\Delta$", "$p_{\\mathrm{Holm}}$"] * len(models))
    body = "\n".join(" & ".join(r) + r" \\" for r in rows)
    caption = ("The seven pre-registered comparisons (exact McNemar tests, Holm-corrected within each model). A and "
               "B are accuracies (\\%) of the first and second condition; P1 and F2 unless the row varies them; order "
               "and link swaps are paired. $\\Delta$ = B $-$ A in percentage points; bold: a finding "
               "($|\\Delta| \\ge 5$ and $p_{\\mathrm{Holm}} < 0.05$).")
    note = _note()
    foot = f"\n\\par\\smallskip{{\\footnotesize {note}}}" if note else ""
    return (f"\\begin{{table}}[htbp]\n\\centering\n\\caption{{{caption}}}\n\\label{{tab:comparisons}}\n\\footnotesize\n"
            f"\\setlength{{\\tabcolsep}}{{4pt}}\n\\begin{{tabular}}{{{cols}}}\n\\toprule\n & & & {groups} \\\\\n{rules}\n"
            f"Comparison & H & $n$ & {sub} \\\\\n\\midrule\n{body}\n\\bottomrule\n\\end{{tabular}}{foot}\n\\end{{table}}\n")


def full_table(analysis: Path | None) -> str:
    """Appendix: every test configuration, variant-only joint accuracy per test type and the invalid rate."""
    head = ["Model, format, prompt"] + [SHORT[v] for v in VARIANTS] + ["Invalid"]
    caption = ("All test configurations: joint accuracy (\\%) on each test type scored on the variant alone, and the "
               "share of invalid answers. F1 and F3 ran on originals and one answer-changing type each.")
    res = json.loads((analysis / "results.json").read_text(encoding="utf-8")) \
        if analysis is not None and (analysis / "results.json").exists() else None
    if res is None:
        return table(caption, "tab:full", head, [["--"] * len(head)],
                     "Placeholder: filled from the test run by \\texttt{firstfault.report\\_assets -{}-analysis}.")
    rows = []
    for key, cfg in sorted(res["configs"].items(), key=lambda kv: (kv[0].split("|")[1], kv[0].split("|")[2],
                                                                  kv[0].split("|")[3])):
        split, model, fmt, prompt, repeat = key.split("|")
        if repeat != "0":
            continue
        inv = res["summary"].get(key, {}).get("invalid")
        rows.append([tex(f"{DISPLAY.get(model, model)}, {fmt}, {prompt}") + (f" ({split})" if split != "test" else "")]
                    + [f"{cfg[v]['joint']:.0f}" if v in cfg else "--" for v in VARIANTS]
                    + ["--" if inv is None else f"{inv:.0f}"])
    return table(caption, "tab:full", head, rows or [["--"] * len(head)], _note(), size="\\footnotesize")


def behavior_table(analysis: Path | None) -> str:
    head = ["Model, prompt", "Order", "Link", "Missing", "Herring", "Flood", "Reword", "Loud", "Invalid"]
    caption = ("How answers respond to each change (\\%, F2). Order, Link: answers that still name the original "
               "fault. Missing: answers that still name a specific cause. Herring, Flood, Reword: answers that "
               "changed although they should not (flip rate). Loud: wrong first faults that were the loudest or "
               "most repeated line. Lower is better in every column.")
    res = json.loads((analysis / "results.json").read_text(encoding="utf-8")) \
        if analysis is not None and (analysis / "results.json").exists() else None
    if res is None or "summary" not in res:
        return table(caption, "tab:behavior", head, [["--"] * 9],
                     "Placeholder: filled from the test run by \\texttt{firstfault.report\\_assets -{}-analysis}.")

    def f(x):
        return "--" if x is None else f"{x:.0f}"
    rows = []
    for key, cfg in sorted(res["configs"].items()):
        split, model, fmt, prompt, repeat = key.split("|")
        if fmt != "F2" or repeat != "0":
            continue
        s = res["summary"].get(key, {})
        rows.append([tex(f"{DISPLAY.get(model, model)}, {prompt}") + (f" ({split})" if split != "test" else ""),
                     f(cfg.get("order_swap", {}).get("blamed_original")), f(cfg.get("link_swap", {}).get("blamed_original")),
                     f(s.get("missing_evidence_specific_cause")), f(cfg.get("red_herring", {}).get("flip")),
                     f(cfg.get("flood", {}).get("flip")), f(cfg.get("reword_rename", {}).get("flip")),
                     f(s.get("wrong_on_loud_line")), f(s.get("invalid"))])
    return table(caption, "tab:behavior", head, rows or [["--"] * 9], _note())


def line_table(analysis: Path | None) -> str:
    """Exploratory: was the first fault line right, whatever the cause? Separates following the
    change to the right line from the cause rule, since most answer-changing items have the gold
    cause cant_tell."""
    head = ["Model, prompt", "Orig.", "Order", "Link", "Missing", "Says \\texttt{cant\\_tell}"]
    caption = ("Exploratory: right first fault line, cause aside (\\%, F2, variant only; invalid answers count as "
               "wrong). Last column: valid answers that said \\texttt{cant\\_tell} when it was the gold cause.")
    res = json.loads((analysis / "results.json").read_text(encoding="utf-8")) \
        if analysis is not None and (analysis / "results.json").exists() else None
    if res is None or "summary" not in res:
        return table(caption, "tab:line", head, [["--"] * 6],
                     "Placeholder: filled from the test run by \\texttt{firstfault.report\\_assets -{}-analysis}.")

    def f(x):
        return "--" if x is None else f"{x:.0f}"
    rows = []
    for key, cfg in sorted(res["configs"].items()):
        split, model, fmt, prompt, repeat = key.split("|")
        if fmt != "F2" or repeat != "0":
            continue
        ct = res["summary"].get(key, {}).get("said_cant_tell", {}).get("cant_tell")
        said = f"{ct['k']}/{ct['n']}" if ct and ct["n"] else "--"
        rows.append([tex(f"{DISPLAY.get(model, model)}, {prompt}") + (f" ({split})" if split != "test" else "")]
                    + [f(cfg.get(v, {}).get("line")) for v in ("original", "order_swap", "link_swap", "missing_evidence")]
                    + [said])
    return table(caption, "tab:line", head, rows or [["--"] * 6], _note())


def looser_table(analysis: Path | None) -> str:
    """Exploratory: the answer-changing tests re-scored with a looser fetch-failure rule (analyze.looser_causes)."""
    head = ["Model, format, prompt", "Order", "Link", "Missing"]
    caption = ("Exploratory: answer-changing tests re-scored with a looser rule that also accepts \\texttt{network} "
               "for a refused or unexplained fetch failure, and \\texttt{storage\\_service} for a refusal by the "
               "shuffle service. Paired accuracy (\\%), with accuracy on the variant alone in brackets.")
    res = json.loads((analysis / "results.json").read_text(encoding="utf-8")) \
        if analysis is not None and (analysis / "results.json").exists() else None
    if res is None or "looser_rule" not in res:
        return table(caption, "tab:looser", head, [["--"] * 4],
                     "Placeholder: filled from the test run by \\texttt{firstfault.report\\_assets -{}-analysis}.")
    rows = []
    for key, e in sorted(res["looser_rule"].items(), key=lambda kv: kv[0].split("|")[1:4]):
        split, model, fmt, prompt, _ = key.split("|")
        cells = []
        for v in ("order_swap", "link_swap", "missing_evidence"):
            cells.append("--" if e.get(v) is None else f"{e[v]:.0f} ({e[f'{v}_alone']:.0f})")
        rows.append([tex(f"{DISPLAY.get(model, model)}, {fmt}, {prompt}") + (f" ({split})" if split != "test" else "")]
                    + cells)
    return table(caption, "tab:looser", head, rows or [["--"] * 4], _note())


def _results(analysis: Path | None) -> dict | None:
    if analysis is None or not (analysis / "results.json").exists():
        return None
    return json.loads((analysis / "results.json").read_text(encoding="utf-8"))


OUTCOME_TYPES = [("original", "Original"), ("red_herring", "Red herring"), ("flood", "Flood"),
                 ("reword_rename", "Reword"), ("order_swap", "Order swap"), ("link_swap", "Link swap"),
                 ("missing_evidence", "Missing evidence"), ("normal_run", "Normal run")]


def outcomes_table(analysis: Path | None) -> str:
    """Exploratory: every answer as exactly one outcome (analyze.outcome), F2, both prompts."""
    head = ["Model, prompt", "Test type", "Right", "Event only", "Wrong event", "Invalid"]
    caption = ("Exploratory: the outcome of each answer, F2 (\\% of items). Right: first fault and cause; event "
               "only: right first fault, wrong cause; wrong event: a valid answer naming another line; invalid: no "
               "usable answer (format failures, mostly cited IDs that do not occur for Phi-4-mini, and replies cut "
               "off by the token limit with P2).")
    res = _results(analysis)
    if res is None:
        return table(caption, "tab:outcomes", head, [["--"] * 6], "Placeholder: needs \\texttt{-{}-analysis}.")
    rows = []
    keys = [k for k in res["configs"] if k.split("|")[2] == "F2" and k.split("|")[4] == "0"]
    for key in sorted(keys, key=lambda k: k.split("|")[1:4]):
        split, model, _, prompt, _ = key.split("|")
        cfg, first = res["configs"][key], True
        for v, name in OUTCOME_TYPES:
            o = cfg.get(v, {}).get("outcomes")
            if not o:
                continue
            label = tex(f"{DISPLAY.get(model, model)}, {prompt}") + (f" ({split})" if split != "test" else "") \
                if first else ""
            first = False
            rows.append([label, name] + [f"{o[k]:.0f}" for k in ("right", "event_only", "wrong_event", "invalid")])
    return table(caption, "tab:outcomes", head, rows or [["--"] * 6], _note(), cols="llrrrr", size="\\footnotesize")


def ess_table(analysis: Path | None) -> str:
    """Exploratory: the items whose first fault is a refusal by the external shuffle service (decision 0011)."""
    head = ["Model, format, prompt", "Items", "Right event", "Network", "Storage", "Can't tell", "Reg.", "Storage",
            "Either", "Paired, relabeled"]
    caption = ("Exploratory: the test items whose first fault is a connection refused on the external shuffle "
               "service's port, labeled \\ct{} under the registered rule. Among valid answers naming the right first "
               "fault, the cause given; accuracy (\\%) on these items under the registered label, with "
               "\\texttt{storage\\_service} as the label, and accepting either; and paired accuracy (\\%) on order / "
               "link swaps of all stories with these items relabeled.")
    res = _results(analysis)
    if res is None or "ess_refused" not in res:
        return table(caption, "tab:ess", head, [["--"] * 10], "Placeholder: needs \\texttt{-{}-analysis}.")
    rows = []
    for key, e in sorted(res["ess_refused"].items(), key=lambda kv: kv[0].split("|")[1:4]):
        _, model, fmt, prompt, _ = key.split("|")
        pr = e["paired_relabeled"]
        rows.append([tex(f"{DISPLAY.get(model, model)}, {fmt}, {prompt}"), str(e["items"]), str(e["right_event"]),
                     str(e["said"]["network"]), str(e["said"]["storage_service"]), str(e["said"]["cant_tell"]),
                     f"{e['registered']:.0f}", f"{e['storage_service']:.0f}", f"{e['either']:.0f}",
                     " / ".join("--" if pr[v] is None else f"{pr[v]:.0f}" for v in ("order_swap", "link_swap"))])
    return table(caption, "tab:ess", head, rows, _note(), size="\\footnotesize", fit=True)


def _f2p1(res: dict, name: str) -> list[tuple[str, dict]]:
    """The test split's F2 / P1 / repeat-0 entries of one exploratory result, one per model."""
    out = [(k.split("|")[1], v) for k, v in res.get(name, {}).items()
           if k.split("|")[2:5] == ["F2", "P1", "0"] and k.split("|")[0] == "test"]
    return sorted(out)


def decompose_table(analysis: Path | None) -> str:
    """Exploratory (decision 0013): valid, right event among valid, right cause given the right event."""
    caption = ("Exploratory: each test type broken into steps, F2, P1. Valid: answers with a usable format (\\%). "
               "Event: valid answers naming a gold first-fault line (\\%). Cause: of those, the ones also naming the "
               "gold cause (\\%). Format failures, event failures and cause failures are counted apart.")
    res = _results(analysis)
    models = _f2p1(res or {}, "decomposition")
    head = ["Test type"] + ["Valid", "Event", "Cause"] * len(models)
    pre = " & ".join([""] + [f"\\multicolumn{{3}}{{c}}{{{DISPLAY.get(m, m)}}}" for m, _ in models]) + " \\\\\n" + \
        "".join(f"\\cmidrule(lr){{{2 + 3 * i}-{4 + 3 * i}}}" for i in range(len(models))) + "\n"
    if not models:
        return table(caption, "tab:decompose", ["Test type", "--"], [["--", "--"]], "Placeholder: needs \\texttt{-{}-analysis}.")
    rows = []
    for v, name in OUTCOME_TYPES[:-1]:
        cells = []
        for _, d in models:
            e = d.get(v)
            cells += ["--"] * 3 if not e else [f"{e['valid_pct']:.0f}", f"{e['event_pct_of_valid']:.0f}",
                                                "--" if e["cause_pct_given_event"] is None else f"{e['cause_pct_given_event']:.0f}"]
        rows.append([name] + cells)
    ab = "; ".join(f"{DISPLAY.get(m, m)} said \\ct{{}} on {d['abstention']['said_when_gold_cant_tell']} of "
                   f"{d['abstention']['gold_cant_tell']} valid answers whose gold is \\ct{{}} and on "
                   f"{d['abstention']['said_when_gold_specific']} of {d['abstention']['gold_specific']} whose gold is a "
                   f"specific cause" for m, d in models)
    return table(caption, "tab:decompose", head, rows, _note(f"All test types: {ab}."), size="\\footnotesize", pre=pre)


def knowable_table(analysis: Path | None) -> str:
    """Exploratory (decision 0013): swaps split by whether the new gold cause is specific or cant_tell."""
    caption = ("Exploratory: order and link swaps split by the swapped version's gold cause, F2, P1. Known: a "
               "timeout or missing route to a live machine (\\texttt{network}; 42 base incidents per swap type); "
               "\\ct{}: a refused or reason-less fetch failure (118). Percent of base incidents, except the last "
               "column: swapped version right among bases whose original was right.")
    head = ["Model", "Swap", "New cause", "Original", "Event", "Right", "Paired", "Right | orig."]
    res = _results(analysis)
    models = _f2p1(res or {}, "knowable")
    if not models:
        return table(caption, "tab:knowable", head, [["--"] * 8], "Placeholder: needs \\texttt{-{}-analysis}.")
    rows = []
    for m, d in models:
        for v in ("order_swap", "link_swap"):
            for kind in ("known", "cant_tell"):
                k = d[v][kind]
                rows.append([DISPLAY.get(m, m) if (v, kind) == ("order_swap", "known") else "",
                             SHORT[v] if kind == "known" else "", "known" if kind == "known" else "\\ct{}",
                             f"{k['original_pct']:.0f}", f"{k['event_pct']:.0f}", f"{k['variant_pct']:.0f}",
                             f"{k['paired_pct']:.0f}", f"{k['paired']}/{k['original_right']}"])
    return table(caption, "tab:knowable", head, rows, _note(), cols="lllrrrrr", size="\\footnotesize")


def sensitivity_table(analysis: Path | None) -> str:
    """Exploratory (decision 0013): headline numbers without the items each audit finding flagged."""
    caption = ("Exploratory: the audit's findings (Appendix~\\ref{app:audit}), counted over all test items by "
               "\\texttt{firstfault.audit\\_checks}, and the affected numbers with and without the flagged items, "
               "F2, P1. $\\Delta$: accuracy on the variant minus the original, on the same base incidents.")
    head = ["Finding", "Flagged", "Model", "Number", "As reported", "Without"]
    res = _results(analysis)
    models = _f2p1(res or {}, "sensitivity")
    if not models:
        return table(caption, "tab:sensitivity", head, [["--"] * 6], "Placeholder: needs \\texttt{-{}-analysis}.")
    f = lambda x: "--" if x is None else f"{x:+.1f}"  # noqa: E731
    rows = []
    for i, (m, d) in enumerate(models):
        name = DISPLAY.get(m, m)
        rh = d["red_herring_names_chain"]
        rows.append(["Red herring names a second chain host" if i == 0 else "", f"{rh['flagged']} bases", name,
                     "Herring $\\Delta$", f(rh["all"][1]), f(rh["without"][1])])
    for i, (m, d) in enumerate(models):
        et = d["early_timeout"]
        for j, v in enumerate(("red_herring", "flood")):
            rows.append(["Early timeout after a kill" if i == j == 0 else "",
                         f"{et['flagged_bases']} bases" if i == j == 0 else "", DISPLAY.get(m, m) if j == 0 else "",
                         f"{SHORT[v]} $\\Delta$", f(et[f'{v}_all'][1]), f(et[f'{v}_without'][1])])
    for i, (m, d) in enumerate(models):
        s = d["swap_source_silent"]["link_swap"]
        rows.append(["Link-swap source never logs again" if i == 0 else "", f"{s['flagged']} bases" if i == 0 else "",
                     DISPLAY.get(m, m), "Link paired", f"{s['all'][0]:.1f}", f"{s['without'][0]:.1f}"])
    for i, (m, d) in enumerate(models):
        (kw, nw), (ko, no) = d["h4_generic_message"]["with"], d["h4_generic_message"]["without"]
        rows.append(["Spark's generic loss message (H4)" if i == 0 else "", f"{nw} of {nw + no}", DISPLAY.get(m, m),
                     "Specific cause", f"{100 * (kw + ko) / (nw + no):.0f}\\% (with: {100 * kw / nw:.0f}\\%)",
                     f"{100 * ko / no:.0f}\\%"])
    return table(caption, "tab:sensitivity", head, rows, _note(
        "For H4, the share of valid missing-evidence answers naming a specific cause, overall (and on items that "
        "contain Spark's generic loss message), against items without it."),
        cols="llllrr", size="\\footnotesize")


def kc_table(kc: Path | None) -> str:
    """Exploratory (decision 0013): the known-cause counterfactual split, rules and oracle (firstfault.kc)."""
    caption = ("Exploratory: the known-cause counterfactual split (120 base incidents, three versions each; no item "
               "needs \\ct{}). Two executors die for logged reasons (memory and preemption); the versions differ only "
               "in where the failed block came from. Accuracy (\\%) per version; paired: right on the original and "
               "the swap; earlier death: answers on the original and cause swap naming the death that came first.")
    head = ["Method", "Orig.", "Cause swap", "Alive swap", "Paired cause", "Paired alive", "Earlier death"]
    path = kc / "results.json" if kc else None
    if path is None or not path.exists():
        return table(caption, "tab:kc", head, [["--"] * 7], "Placeholder: needs \\texttt{-{}-kc}.")
    res = json.loads(path.read_text(encoding="utf-8"))
    rows = []
    for name, r in res["methods"].items():
        a, p = r["accuracy"], r["paired"]
        rows.append([tex(name.replace("first error, always cant_tell", "first error + cant_tell")),
                     f"{a['original']:.0f}", f"{a['cause_swap']:.0f}", f"{a['alive_swap']:.0f}",
                     f"{p['cause_swap']:.0f}", f"{p['alive_swap']:.0f}", f"{r['named_first_death']:.0f}"])
    return table(caption, "tab:kc", head, rows, "Model runs on this split are not done (no GPU available); "
                 "\\texttt{python -m firstfault.harness -{}-split kc} runs one.", size="\\footnotesize")


def pilot_table(real: Path | None) -> str:
    """Exploratory (decision 0013): real Spark runs with one injected fault (inject/local_cluster.py)."""
    caption = ("Exploratory pilot: real Spark 3.5.3 jobs on a one-machine standalone cluster (three executors, no "
               "YARN), one injected fault each. Proposed gold from the injection record (not yet confirmed by a "
               "person; (+$n$): $n$ more matching lines in the same second); whether each rule and S1 names the "
               "proposed first fault and cause.")
    head = ["Fault", "Lines", "Proposed first-fault line", "Cause", "R1", "R2", "S1"]
    path = real / "summary.json" if real else None
    if path is None or not path.exists():
        return table(caption, "tab:pilot", head, [["--"] * 7], "Placeholder: needs \\texttt{--real}.")
    rows = []
    for r in json.loads(path.read_text(encoding="utf-8"))["runs"]:
        mark = lambda ok: "\\checkmark" if ok else "--"  # noqa: E731
        msg = r["first_fault_text"].split(" ", 2)[-1].split(" (+")[0]          # drop host, level, stack count
        msg = tex(msg[:64]) + ("\\ldots{}" if len(msg) > 64 else "")
        if len(r["first_fault"]) > 1:
            msg += f" (+{len(r['first_fault']) - 1})"
        rows.append([tex(r["fault"].replace("_", " ")), str(r["lines"]), msg, tex(r["cause"]),
                     mark(r["R1"]), mark(r["R2"]), mark(r["S1"])])
    return table(caption, "tab:pilot", head, rows, _note(), cols="lr>{\\raggedright\\arraybackslash}p{6.4cm}llll",
                 size="\\footnotesize")


def invalid_reason(error: str | None) -> str:
    error = error or "unknown"
    if error.startswith("unknown event IDs"):
        ids = [x.strip(" '\"") for x in error.split("[", 1)[-1].rstrip("]").split(",") if x.strip()]
        return "cites IDs not in the log (" + ", ".join(ids[:3]) + (", ..." if len(ids) > 3 else "") + ")"
    return tex(error[:60])


def example_table(run_dirs: list[Path], variant: str = "link_swap", prompt: str = "P1") -> str:
    """One worked example, chosen by ID before looking at answers: the lowest-numbered base incident
    that every run answered on both its original and `variant`. Shows the gold first fault and each
    model's pick, as log lines."""
    from . import analyze
    runs = []
    for d in run_dirs:
        _, by_id, rows = analyze.load_run(d)
        got = {(r["base_id"], r["variant"]): r for r in rows if r["prompt"] == prompt and r["format"] == "F2"}
        label = rows[0]["model"] if rows else d.name
        runs.append((DISPLAY.get(label, label), by_id, got))
    bases = None
    for _, _, got in runs:
        ok = {b for (b, v) in got if v == "original" and (b, variant) in got}
        bases = ok if bases is None else bases & ok
    if not bases:
        return "% no base incident answered on both versions by every run\n"
    base = min(bases)

    def line(inc, eid):
        e = next((e for e in inc.events if e.event_id == eid), None)
        if e is None:
            return f"\\texttt{{{tex(str(eid))}}} (not in the log)"
        msg = e.message if len(e.message) <= 58 else e.message[:55] + "..."
        return f"\\texttt{{{e.event_id}}} {tex(e.host)}: {tex(msg)}"

    rows = []
    for v in ("original", variant):
        _, by_id, got = runs[0]
        inc = by_id[got[(base, v)]["incident_id"]]
        gold = inc.meta["gold"]
        rows.append([tex(v.replace("_", " ")), "gold", line(inc, sorted(gold["first_fault"])[0]) + f" ({tex(gold['cause'])})"])
        for name, by_id_m, got_m in runs:
            r = got_m[(base, v)]
            a = r["answer"]
            pick = line(by_id_m[r["incident_id"]], a.first_fault) + f" ({tex(str(a.cause))})" if a.valid else \
                f"invalid: {invalid_reason(a.error)}"
            rows.append(["", tex(name), pick + (" \\checkmark" if r["scores"]["joint"] else "")])
    caption = (f"Worked example: base incident {tex(str(base))}, original and {tex(variant.replace('_', ' '))}, {prompt}, F2. "
               "The base incident is the lowest-numbered one that every run answered on both versions, chosen "
               "before looking at the answers. \\checkmark: first fault and cause both right.")
    return table(caption, "tab:example", ["Version", "Who", "First fault named (cause)"], rows,
                 _note(), cols="ll>{\\raggedright\\arraybackslash}p{9.2cm}", size="\\footnotesize")


def svg_to_pdf(src: Path, dst: Path) -> None:
    import cairosvg  # optional: pip install cairosvg
    cairosvg.svg2pdf(url=str(src), write_to=str(dst))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gate", type=Path, default=Path("runs/gate"))
    ap.add_argument("--analysis", type=Path, help="folder with results.json from firstfault.analyze")
    ap.add_argument("--kc", type=Path, help="folder written by firstfault.kc (known-cause split)")
    ap.add_argument("--real", type=Path, help="folder with summary.json from firstfault.spark_logs --summary")
    ap.add_argument("--out", type=Path, default=Path("runs/report"))
    ap.add_argument("--no-figures", action="store_true", help="skip the PDF figures (needs matplotlib, cairosvg)")
    ap.add_argument("--example-runs", type=Path, nargs="*", default=[],
                    help="run folders for the worked example table (one per model)")
    ap.add_argument("--preliminary", default="",
                    help="note added under the model tables, e.g. that they come from development runs")
    a = ap.parse_args(argv)
    global PRELIM
    PRELIM = a.preliminary
    (a.out / "tables").mkdir(parents=True, exist_ok=True)
    tables = {**gate_tables(a.gate), **model_tables(a.analysis), "behavior": behavior_table(a.analysis),
              "line": line_table(a.analysis), "full": full_table(a.analysis),
              "looser": looser_table(a.analysis), "outcomes": outcomes_table(a.analysis),
              "ess": ess_table(a.analysis), "decompose": decompose_table(a.analysis),
              "knowable": knowable_table(a.analysis), "sensitivity": sensitivity_table(a.analysis),
              "kc": kc_table(a.kc), "pilot": pilot_table(a.real)}
    tables["example"] = example_table(a.example_runs) if a.example_runs else \
        "% worked example: rerun with --example-runs <one run folder per model>\n"
    for name, text in tables.items():
        (a.out / "tables" / f"{name}.tex").write_text(text, encoding="utf-8")
    for name in ("main.tex", "refs.bib", "neurips_2026.sty"):
        if (REPORT_SRC / name).exists():
            shutil.copy(REPORT_SRC / name, a.out / name)
    (a.out / "prompts").mkdir(exist_ok=True)
    for f in sorted((HERE.parent / "prompts").glob("*.md")):  # the appendix prints them as frozen
        shutil.copy(f, a.out / "prompts" / f.name)
    if not a.no_figures:
        figs = a.out / "figures"
        figs.mkdir(exist_ok=True)
        charts.main(["--source", str(a.gate), "--out", str(figs)])
        for svg in sorted(figs.glob("*.svg")) + ([DIAGRAM] if DIAGRAM.exists() else []):
            svg_to_pdf(svg, figs / f"{svg.stem}.pdf")
        if a.analysis is not None and (a.analysis / "results.json").exists():
            paper_figures.main(["--analysis", str(a.analysis), "--out", str(figs)])
    counts = collections.Counter(p.suffix for p in a.out.rglob("*") if p.is_file())
    print(f"Wrote {a.out}: {dict(counts)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
