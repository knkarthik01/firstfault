"""Generate optional manuscript appendix from the independently saved v2 evidence."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

from firstfault import kc, spark_logs, task_pairs_v2
from report_v2 import read_items, read_json, method_metrics, report, ratio


def latex(s):
    trans = {"&": r"\&", "%": r"\%", "_": r"\_", "#": r"\#", "$": r"\$", "{": r"\{",
             "}": r"\}", "\\": r"\textbackslash{}", "–": "--", "—": "--"}
    return "".join(trans.get(c, c) for c in str(s))


def table(caption, label, heads, rows):
    lines = [r"\begin{table}[ht]", r"\centering", r"\small", r"\caption{" + caption + "}",
             r"\label{" + label + "}", r"\resizebox{\linewidth}{!}{%",
             r"\begin{tabular}{l" + "r" * (len(heads)-1) + "}", r"\toprule",
             " & ".join(latex(x) for x in heads) + r" \\", r"\midrule"]
    lines += [" & ".join(latex(x) for x in row) + r" \\" for row in rows]
    return "\n".join(lines + [r"\bottomrule", r"\end{tabular}}", r"\end{table}", ""])


def interval(c):
    if not c["n"]:
        return "Not measured"
    lo, hi = c["ci95"]
    return f'{c["correct"]}/{c["n"]} [{lo:.1f}, {hi:.1f}]'


def model_rows(root):
    pilot = read_json(root / "kc-cpu-pilot/manifest.json")
    n = len(read_items(root / "kc-cpu-pilot", pilot["dataset_sha256"]))
    found = {}
    for p in sorted(root.rglob("manifest.json")):
        m = read_json(p)
        if m.get("split") != "kc" or m.get("dataset_sha256") != pilot["dataset_sha256"] or "label" not in m:
            continue
        _, result = kc.models_report([p.parent], pilot["dataset_sha256"])
        for row in result.values():
            if m["label"] in found:
                raise ValueError("duplicate model pilot")
            found[m["label"]] = [m["label"], f"{row['observed_items']}/{row['planned_items']}",
                                 interval(row["paired_counts"]["cause_swap"]),
                                 interval(row["paired_counts"]["alive_swap"])]
    return [found.get(label, [label, f"0/{n}", "Not measured", "Not measured"])
            for label in ("qwen3-8b-q4-cpu", "qwen3-4b-q4-cpu", "phi4-mini-q4-cpu")]


def real_row(root, label, names):
    records = []
    for name in names:
        dest = root / name
        if (dest / "yarn-ci").exists():
            dest = dest / "yarn-ci"
        for run in sorted(dest.glob("*-*")):
            if not (run / "manifest.json").exists():
                continue
            m = read_json(run / "manifest.json")
            try:
                inc = spark_logs.build_incident(run)
                marker = inc.meta["observed_target_marker"]
                fetch = any("FetchFailed" in e.message or "Failed to get block(s)" in e.message for e in inc.events)
                proposed = inc.meta["gold_status"] == "proposed"
            except SystemExit:
                marker, fetch, proposed = False, False, False
            records.append((m["fault"]["type"], m.get("exit_code"), marker, fetch, proposed))
    if not records:
        return [label, "Not saved", "--", "--", "--", "--"]
    controls = [r for r in records if r[0] == "normal"]
    injected = [r for r in records if r[0] != "normal"]
    return [label, len(records), f"{sum(r[1]==0 and not r[3] for r in controls)}/{len(controls)}",
            f"{sum(r[2] for r in injected)}/{len(injected)}",
            f"{sum(r[1]==0 for r in injected)}/{len(injected)}", sum(r[4] for r in records)]


def render(root):
    # Full report validates dataset/prompt hashes and rescores saved evidence.
    report(root)
    gate = read_json(root / "gate/manifest.json")
    items = read_items(root / "gate", gate["test_sha256"])
    kcm, divm = read_json(root / "kc/manifest.json"), read_json(root / "kc-diverse/manifest.json")
    a, n1 = method_metrics(root / "kc", kcm["dataset_sha256"])
    b, n2 = method_metrics(root / "kc-diverse", divm["dataset_sha256"])
    audit = read_json(root / "audit-v2/manifest.json")
    task_path = root / "task-pairs-v2"
    tasks = {}
    if task_path.exists():
        tm = read_json(task_path / "manifest.json")
        task_items = read_items(task_path, tm["dataset_sha256"])
        tasks = task_pairs_v2.metrics(task_items, [json.loads(l)
            for l in (task_path / "predictions.jsonl").read_text().splitlines()])
    rows = []
    for m in a:
        row = [m, ratio(a[m]["paired_counts"]["cause_swap"]), ratio(a[m]["paired_counts"]["alive_swap"]),
               ratio(b[m]["paired_counts"]["cause_swap"]), ratio(b[m]["paired_counts"]["alive_swap"])]
        if tasks:
            row.append(ratio(tasks["Original structure oracle" if m == "Structure oracle" else m]["paired"]))
        rows.append(row)
    if tasks:
        rows.append(["Task/stage construction oracle", "--", "--", "--", "--",
                     ratio(tasks["Task/stage construction oracle"]["paired"])])
    heads = ["Method", "KC cause", "KC alive", "Diverse cause", "Diverse alive"] + (["Task swap"] if tasks else [])
    lines = [
        r"\section{December follow-up: additional validity evidence}",
        r"\label{app:december-followup}",
        r"\paragraph{Scope.} This independently versioned exploratory follow-up leaves the November test set, prompts, "
        r"hypotheses and reported November results unchanged. The new protocols are append-only additions. "
        r"This AI-assisted draft is pending author and independent engineer review.",
        f"The frozen {len(items):,}-item dataset reproduced {sum(gate['checks'].values())}/{len(gate['checks'])} construction gates. "
        f"The known-cause and diversified known-cause splits contain {n1} and {n2} items, respectively. "
        f"The separately seeded {audit['n_items']}-item audit-corrected split addresses post-loss timeout wording, "
        r"red-herring endpoints, duplicate task-attempt indices and the explicitly documented F3 shuffle-service port policy. "
        r"These are synthetic splits; construction correctness does not establish natural incident prevalence.",
        r"\paragraph{Paired construction checks.} Table~\ref{tab:v2-pairs} reports jointly correct event and cause "
        r"on both matched versions. The known-cause sets remove abstention as a confound.",
        table("Jointly correct paired base incidents, no model or human results in this table.",
              "tab:v2-pairs", heads, rows)
    ]
    if tasks:
        lines.append(f"The task identity split contains {tm['n_items']} items, with two sequences of task attempts sharing "
                     r"the earlier failure evidence and only one reaching its fourth failed attempt and abort. "
                     r"The cause stays disk; the target task and stage change. The original structure oracle is not "
                     r"task-aware, whereas the added construction oracle follows visible task/stage identifiers stored "
                     r"in structured metadata. S1 is unchanged. This is a new construction check, not external validation.")
    lines += [
        r"\paragraph{Open-weight feasibility.} Greedy F2/P1 quantized CPU pilots use a small matched subset; "
        r"they are not the registered full original-precision GPU experiment. Table~\ref{tab:v2-models} reports "
        r"observed/planned calls and Wilson 95\% intervals across complete observed pairs in percent. Missing replies "
        r"remain missing and available-case scores may be affected by informative missingness. "
        r"No size-scaling or significance claim is warranted.",
        table("Exploratory Q4 CPU model results. Intervals in percentage units.",
              "tab:v2-models", ["Model", "Observed/planned", "Cause paired [95% CI]", "Alive paired [95% CI]"],
              model_rows(root)),
        r"\paragraph{Real Spark feasibility.} The standalone jobs use Spark 3.5.3. "
        r"Spark-on-YARN uses Hadoop 3.3.6 with two separately addressed NodeManagers on one CI machine. "
        r"The initial YARN setup error and subsequent worker-targeted repetitions are retained; no physical "
        r"multi-node generalization follows. Table~\ref{tab:v2-real} separates completed normal controls with "
        r"no fetch mentions, observed target markers in injected attempts, recovered injected jobs, and label proposals.",
        table("All saved application attempts. Proposals are not human-adjudicated gold.",
              "tab:v2-real", ["Platform", "Attempts", "Controls", "Markers", "Recovered", "Proposals"],
              [real_row(root, "Local standalone", ["real"]),
               real_row(root, "CI standalone", ["spark-ci"]),
               real_row(root, "YARN containers", ["yarn-ci", "yarn-ci-retry", "yarn-ci-repeat"])]),
    ]
    h = root / "hadoop-audit/summary.json"
    if h.exists():
        stats = read_json(h)
        t = stats["totals"]
        lines.append(r"\paragraph{Hadoop audit.} " + f"The public Loghub Hadoop data contain {stats['labeled_applications']} "
                     f"labeled applications, with {t['records']:,} recognized records from {t['physical_lines']:,} physical lines. "
                     f"{t['files_multiple_host_mentions']} out of {t['files']} files mention multiple hosts. "
                     f"At a {stats['prefix_cutoff_records']}-record prefix, "
                     f"{t['applications_first_error_after_cutoff']}/{t['applications_with_error']} applications with ERROR/FATAL "
                     r"show their first such record after the cutoff. Severity is not causality; no real-log accuracy is estimated.")
    lines += [r"\paragraph{Remaining limitations.} The original November raw model archive remains necessary for a faithful "
              r"reconstruction of the original result tables. The full GPU known-cause study and independent human reviews "
              r"remain outstanding. New story compositions reuse log motifs, and real-log proposals need independent "
              r"adjudication. The supplementary evidence tree retains failures, hashes and observed denominators."]
    return "\n\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(args.root), encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
