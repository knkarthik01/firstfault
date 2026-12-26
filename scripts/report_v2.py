"""Generate a measured evidence supplement from the saved v2 sprint artifacts."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from collections import Counter
from sysreason.events import read_jsonl
from firstfault import generator as G, kc, spark_logs, task_pairs_v2
from firstfault.schema import Answer


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_items(path, recorded_hash):
    items = list(read_jsonl(path / "incidents.jsonl"))
    if G.dataset_hash(items) != recorded_hash:
        raise ValueError(f"{path}: dataset hash mismatch")
    return items


def method_metrics(path, recorded_hash):
    items = read_items(path, recorded_hash)
    by_id = {i.incident_id: i for i in items}
    groups = {}
    for line in (path / "predictions.jsonl").read_text().splitlines():
        row = json.loads(line)
        group = groups.setdefault(row["method"], {})
        iid = row["incident_id"]
        if iid in group:
            raise ValueError(f"{path}: duplicate {row['method']} {iid}")
        group[iid] = kc.judge(Answer(**row["answer"]), by_id[iid])
    if any(set(rows) != set(by_id) for rows in groups.values()):
        raise ValueError(f"{path}: incomplete baseline predictions")
    return {m: kc.summarize(rows, by_id) for m, rows in groups.items()}, len(items)


def ci_cell(c):
    if not c["n"]:
        return "Not measured"
    lo, hi = c["ci95"]
    return f'{c["correct"]}/{c["n"]} [{lo:.1f}–{hi:.1f}%]'


def ratio(c):
    return f'{c["correct"]}/{c["n"]}' if c["n"] else "—"


def real_rows(path):
    rows = []
    for run in sorted(p for p in path.iterdir() if p.is_dir() and (p / "manifest.json").exists()):
        manifest = read_json(run / "manifest.json")
        try:
            inc = spark_logs.build_incident(run)
            gold = inc.meta["gold"]
            fetches = sum("FetchFailed" in e.message or "Failed to get block(s)" in e.message for e in inc.events)
            parsed = len(inc.events)
            status = inc.meta["gold_status"]
            marker = inc.meta["observed_target_marker"]
            faultid = ", ".join(gold["first_fault"]) or "—"
            cause = gold["cause"] if status == "proposed" else "—"
        except SystemExit:
            parsed, status, marker, faultid, cause, fetches = 0, "no parsed evidence", False, "—", "—", 0
        result = manifest.get("exit_code")
        outcome = "completed" if result == 0 else f"exit {result}"
        rows.append([run.name, manifest["fault"].get("injection_status", "not recorded"), str(marker),
                     status, faultid, cause, str(parsed), str(fetches), outcome])
    return rows


def report(root):
    gate = read_json(root / "gate/manifest.json")
    v1 = read_items(root / "gate", gate["test_sha256"])
    kcm = read_json(root / "kc/manifest.json")
    kcr, n_kc = method_metrics(root / "kc", kcm["dataset_sha256"])
    divm = read_json(root / "kc-diverse/manifest.json")
    divr, n_div = method_metrics(root / "kc-diverse", divm["dataset_sha256"])
    auditm = read_json(root / "audit-v2/manifest.json")
    audit_items = read_items(root / "audit-v2", auditm["dataset_sha256"])
    audit_by_id = {i.incident_id: i for i in audit_items}
    audit_seen = set()
    oracle_correct = 0
    for line in (root / "audit-v2/predictions.jsonl").read_text().splitlines():
        row = json.loads(line)
        iid = row["incident_id"]
        if iid in audit_seen:
            raise ValueError("duplicate audit prediction")
        audit_seen.add(iid)
        oracle_correct += kc.judge(Answer(**row["answer"]), audit_by_id[iid])["joint"]
    oracle_n = len(audit_seen)
    if oracle_n != len(audit_items) or oracle_correct != sum(c["correct"] for c in auditm["oracle"].values()):
        raise ValueError("audit oracle manifest mismatch")
    pilot = read_json(root / "kc-cpu-pilot/manifest.json")
    pilot_hash = pilot["dataset_sha256"]
    md = [
        "# FirstFault: research validation supplement", "",
        "**Follow-up research branch, 25 December 2026.** Exploratory evidence; not a revised v1 publication.",
        "", "## 1. Frozen benchmark and construction checks", "",
        "The original November v1 split, prompts and registered comparisons remain unchanged. "
        "New experiments are append-only amendments. The December evidence reported here uses no paid inference or compute.",
        "", "| Check | Measured result | Interpretation |",
        "|---|---|---|",
        f"| Frozen v1 | {len(v1):,} items; {sum(gate['checks'].values())}/{len(gate['checks'])} gates pass | Deterministic replication, not human realism |",
        f"| Known-cause KC | {n_kc} items | No gold abstention |",
        f"| Audit-corrected v2 | {oracle_correct}/{oracle_n} adapted-oracle joint-correct | Separate seed, similar story families |",
        f"| Diverse KC v2 | {n_div} items; {len(divm['compositions'])} compositions | Five alternative combinations plus reference |",
        "", "Each new split is independent of the frozen v1 generation path. The corrected service-port policy requires "
        "explicit F3 facts. The diverse split reuses existing log motifs; it is not evidence of generalization to independent real incidents.",
        "", "### Known-cause paired correctness", "",
        "Both the original and edited version must be correct. Same denominators within a construction split.",
        "", "| Method | KC cause swap | KC alive swap | Diverse cause swap | Diverse alive swap |",
        "|---|---:|---:|---:|---:|",
    ]
    for m in kcr:
        md.append(f"| {m} | {ratio(kcr[m]['paired_counts']['cause_swap'])} | "
                  f"{ratio(kcr[m]['paired_counts']['alive_swap'])} | "
                  f"{ratio(divr[m]['paired_counts']['cause_swap'])} | {ratio(divr[m]['paired_counts']['alive_swap'])} |")
    md += ["", "The strong text-only traceback comparator shows that the synthetic construction is mechanically "
           "solvable, not that the baseline transfers to real systems.", ""]
    task_path = root / "task-pairs-v2"
    if task_path.exists():
        task_manifest = read_json(task_path / "manifest.json")
        task_items = read_items(task_path, task_manifest["dataset_sha256"])
        for a, b in zip(task_items[::2], task_items[1::2]):
            task_pairs_v2.check_pair(a, b)
        task_preds = [json.loads(l) for l in (task_path / "predictions.jsonl").read_text().splitlines()]
        task_results = task_pairs_v2.metrics(task_items, task_preds)
        md += ["### Task/stage identity construction check", "",
               f"{len(task_items)} items, {task_manifest['n_base']} base pairs. Each task has three prior failed attempts; "
               "only the selected task gets a fourth failed attempt and abort. Half share an index across different stages, "
               "half have different indices in the same stage. The disk cause is unchanged; only the event identity changes.", "",
               "| Method | Original | Task swap | Both correct (95% CI) |",
               "|---|---:|---:|---|"]
        for name, values in task_results.items():
            md += [f"| {name} | {ratio(values['original'])} | {ratio(values['task_swap'])} | {ci_cell(values['paired'])} |"]
        md += ["", "The original structure oracle does not follow task identity for aborts; a task/stage-aware construction "
               "oracle addresses that specific limitation. The frozen text-only S1 is unchanged. These are mechanical "
               "construction scores, not model evaluations or independently validated realism. "
               "Task retries on the same host are a stylized assumption.", "",
               f"Task-pair dataset SHA-256: {task_manifest['dataset_sha256']}.", ""]
    md += ["## 2. Open-weight model feasibility pilots", "",
           f"Registered 12-base subset: 36 planned calls per configuration; dataset SHA-256 {pilot_hash}. "
           "Greedy F2/P1, 1024-token cap, pinned Q4_K_M GGUF weights and llama.cpp. These CPU configurations "
           "are not the original FP16 GPU configurations. Wilson 95% intervals are calculated over complete pairs. "
           "The exploratory sample does not establish statistical significance or a parameter-count scaling trend.", "",
           "| Model | Observed / planned | Original | Cause swap | Alive swap | Paired cause swap (95% CI) | Paired alive swap (95% CI) |",
           "|---|---:|---:|---:|---:|---|---|"]
    seen = set()
    secondary = []
    for p in sorted(root.rglob("outputs.jsonl")):
        if not (p.parent / "manifest.json").exists():
            continue
        manifest = read_json(p.parent / "manifest.json")
        if manifest.get("split") != "kc" or manifest.get("dataset_sha256") != pilot_hash:
            continue
        if manifest["label"] in seen:
            raise ValueError(f"duplicate pilot label {manifest['label']}")
        seen.add(manifest["label"])
        _, metrics = kc.models_report([p.parent], pilot_hash)
        if not metrics:
            md.append(f"| {manifest['label']} | 0 / 36 | — | — | — | — | — |")
        for r in metrics.values():
            n = r["observed_items"]
            def weighted(key):
                if not n:
                    return "—"
                return f'{sum((r[key][v] or 0) * r["n"][v] for v in kc.VARIANTS) / n:.1f}%'
            outcomes = Counter()
            for counts in r["outcomes"].values():
                outcomes.update(counts)
            secondary.append([manifest["label"], weighted("valid_rate"), weighted("event_accuracy"),
                              weighted("cause_accuracy"), weighted("evidence_precision"), weighted("evidence_recall"),
                              str(outcomes["joint_correct"]), str(outcomes["event_only"]),
                              str(outcomes["wrong_event"]), str(outcomes["invalid"]), str(r["failed_call_attempts"])])
            md.append(f"| {manifest['label']} | {r['observed_items']}/{r['planned_items']} | "
                      f"{ratio(r['counts']['original'])} | {ratio(r['counts']['cause_swap'])} | "
                      f"{ratio(r['counts']['alive_swap'])} | {ci_cell(r['paired_counts']['cause_swap'])} | "
                      f"{ci_cell(r['paired_counts']['alive_swap'])} |")
    for model in ("qwen3-8b-q4-cpu", "qwen3-4b-q4-cpu", "phi4-mini-q4-cpu"):
        if model not in seen:
            md.append(f"| {model} | No saved replies / 36 | — | — | — | — | — |")
    if secondary:
        md += ["", "### Descriptive secondary outcomes (observed calls only)", "",
               "| Model | Valid | Event | Cause | Evidence P | Evidence R | Joint | Event only | Wrong event | Invalid | Failed calls |",
               "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        md += ["| " + " | ".join(row) + " |" for row in secondary]
    md += ["", "Configuration provenance: Qwen3-8B official GGUF (revision 7c41481f57cb95916b40956ab2f0b139b296d974); "
           "Qwen3-4B official GGUF (revision bc640142c66e1fdd12af0bd68f40445458f3869b); "
           "Phi-4-mini-instruct Unsloth GGUF (revision 78eb92a46fc37e6b524df991ed9aca9bc6aa7b80). "
           "The local 8B manifest recorded the pre-commit v1 git HEAD while the harness changes were in the working tree; "
           "the research branch and run command preserve those changes. CI manifests record the actual checkout. "
           "Weight and backend hashes are retained in the evidence bundle.", "",
           "Missing or failed calls are not converted into incorrect model answers; denominator shortfalls "
           "remain visible. Available-case intervals do not address informative missingness. The primary 120-base GPU "
           "study was not completed by these CPU pilots.", "", "## 3. Real Spark system experiments", "",
           "Injection delivery, observed target markers, and the final job outcome are separate. Real-log first-fault "
           "labels are proposals and require human validation. A recovered injection can still produce a real fault.", ""]
    for directory, heading in (("real", "Local standalone attempts"), ("spark-ci", "Repeated standalone CI attempts"),
                               ("yarn-ci", "Containerized Spark-on-YARN attempt 1, one physical host"),
                               ("yarn-ci-retry", "Containerized Spark-on-YARN attempt 2, one physical host"),
                               ("yarn-ci-repeat", "Two additional worker-targeted YARN pairs")):
        path = root / directory
        md += [f"### {heading}", ""]
        if not path.exists():
            md += ["No saved artifact at this checkpoint.", ""]
            continue
        nested = path / "yarn-ci"
        path = nested if nested.is_dir() else path
        rows = real_rows(path)
        if not rows:
            md += ["No run manifests available; setup or execution not established.", ""]
            error = path / "setup-or-run-error.txt"
            if error.exists():
                md += ["Setup failure retained in `setup-or-run-error.txt` (no application outcome or score).", ""]
            continue
        topology = path / "topology.json"
        if topology.exists():
            topo = read_json(topology)
            nodes = (path / "yarn-nodes.txt").read_text()
            reports = (path / "hdfs-report.txt").read_text()
            nms = sum("RUNNING" in line for line in nodes.splitlines())
            md += [f"Topology: Spark {topo['spark']}, Hadoop {topo['hadoop']}, "
                   f"{len(set(topo['distinct_container_ips'].values()))} distinct container IPs, "
                   f"{nms} running NodeManagers, {topo['physical_hosts']} physical host. "
                   f"Two live DataNodes observed: {'yes' if 'Live datanodes (2)' in reports else 'no'}.", ""]
        md += ["| Run | Delivery | Marker | Proposed gold status | ID | Cause | Records | Fetch mentions | Outcome |",
               "|---|---|---|---|---|---|---:|---:|---|"]
        md += ["| " + " | ".join(row) + " |" for row in rows]
        md += ["", "Fetch-error mentions are wording evidence, not a count of independent causal chains.", ""]
        if topology.exists():
            for run in sorted(path.glob("sigterm-*")):
                manifest = read_json(run / "manifest.json")
                host = manifest["fault"]["host"]
                target = manifest["fault"]["executor"]
                if not host or not target:
                    continue
                inc = spark_logs.build_incident(run)
                gold = inc.meta["gold"]
                first = next((e for e in inc.events if e.event_id in gold["first_fault"]), None)
                follow = next((e for e in inc.events if "FetchFailed" in e.message and
                               f"BlockManagerId({target}, {host}," in e.message), None)
                if first and follow:
                    md += [f"{run.name}: proposed target marker {first.event_id} ({host}, executor {target}) "
                           f"at +{first.ts:g} s precedes {follow.event_id}, a FetchFailed referencing its "
                           f"BlockManager at +{follow.ts:g} s. Final result marker observed: "
                           f"{manifest['result_marker']}. Relative log time is not subsecond injection telemetry.", ""]
        summary = path / "report/summary.json"
        if summary.exists():
            rr = read_json(summary)["runs"]
            eligible = [r for r in rr if r["gold_status"] == "proposed"]
            agreement = []
            for name in ("R1", "R2", "S1"):
                agreement.append(f"{name} {sum(r.get(name) is True for r in eligible)}/{len(eligible)}")
            md += ["Agreement with **unreviewed proposals**, not real-world accuracy: " + ", ".join(agreement) + ".", ""]
            for r in eligible:
                if r.get("S1") is False and "Created local directory" in (r.get("S1_answer", {}).get("text") or ""):
                    md += ["The frozen S1 traceback rule selected a routine disk-directory creation line "
                           "in at least one fault run. Its perfect synthetic construction result does not transfer to these logs.", ""]
                    break
    hadoop = root / "hadoop-audit/summary.json"
    if hadoop.exists():
        h = read_json(hadoop)
        t = h["totals"]
        md += ["## 4. Hadoop parser and context audit", "",
               f"Loghub Hadoop: {h['labeled_applications']} labeled applications; {t['records']:,} recognized records "
               f"from {t['physical_lines']:,} physical lines. {t.get('files_multiple_host_mentions',0)} of "
               f"{t['files']} log files mention multiple host names; a mentioned host does not establish source identity. "
               f"The standard grammar missed {t.get('unparsed_timestamp_lines',0)} timestamp-like record(s).",
               "", f"At a prefix cutoff of {h['prefix_cutoff_records']} records, "
               f"{t.get('applications_first_error_after_cutoff',0)}/{t.get('applications_with_error',0)} applications with "
               "ERROR/FATAL contain their first such record after the cutoff. Severity is not causality. Job-level labels "
               "are not adjudicated causal-event annotations; no accuracy is estimated.", "",
               "Source: Loghub, Zhu et al. (ISSRE 2023), https://zenodo.org/records/8196385. "
               "Label quality: https://github.com/logpai/loghub/issues/56. Raw logs are excluded.", ""]
    md += ["## 5. Remaining validity and reproducibility limits", "",
           "- The December evidence tree alone does not reconstruct the November manuscript. A separate recovered "
           "November model archive is verified by scripts/review_snapshot.py; the original standalone Spark "
           "pilot raw traces are still needed for its original table. Do not replace missing values with later runs.",
           "- The CPU pilots are a small matched sample with quantized weights. They do not replace the registered "
           "120-base original-precision GPU experiment.",
           "- Real-log labels remain proposed. Independent engineer review of the frozen 50-item sample and real traces "
           "is necessary; the offline blinded review packet is ready but not completed.",
           "- New story compositions reuse log motifs and do not sample independent operational incidents. "
           "Containerized YARN runs on a single CI physical host.",
           "", "## Reproducibility", "",
           f"- v1 SHA-256: {gate['test_sha256']}",
           f"- KC SHA-256: {kcm['dataset_sha256']}",
           f"- Audit-corrected SHA-256: {auditm['dataset_sha256']}",
           f"- Diverse KC SHA-256: {divm['dataset_sha256']}",
           "- Research branch commands: make test; firstfault.gate; firstfault.kc; firstfault.audit_v2; "
           "firstfault.kc_diverse; firstfault.spark_logs; firstfault.hadoop_audit. Workflows and pinned model settings "
           "are versioned. Preserve raw artifact folders and manifests together. Regenerate with "
           "python scripts/report_v2.py --root runs/research-v2 --out runs/research-v2/supplement.md.", ""]
    return "\n".join(md)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(report(a.root), encoding="utf-8")
    print(a.out)


if __name__ == "__main__":
    main()
