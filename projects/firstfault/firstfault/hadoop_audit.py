"""Audit Loghub Hadoop parser coverage without asserting causal gold.

Download with scripts/fetch_loghub.py Hadoop. Retain only aggregate metrics
and a source-tree hash; do not redistribute the raw log data. No model calls.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
from pathlib import Path

from . import hadoop as H

TIMESTAMP_LIKE = re.compile(r"^\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d")
ERROR_LEVELS = {"ERROR", "FATAL"}


def inspect_file(text):
    counts = collections.Counter()
    records = []
    for raw in text.splitlines():
        counts["physical_lines"] += 1
        if m := H.LINE.match(raw):
            counts["records"] += 1
            records.append((m.group("ts"), m.group("level")))
        elif not raw.strip():
            counts["blank_lines"] += 1
        elif TIMESTAMP_LIKE.match(raw):
            # Might be a new, differently formatted record, not a stack line.
            counts["unparsed_timestamp_lines"] += 1
        elif records:
            counts["continuation_lines"] += 1
        else:
            counts["orphan_nonempty_lines"] += 1
    hosts = {m.group().lower() for m in H.HOST.finditer(text)}
    counts["files"] = 1
    counts["files_no_host_mention"] = int(not hosts)
    counts["files_one_host_mention"] = int(len(hosts) == 1)
    counts["files_multiple_host_mentions"] = int(len(hosts) > 1)
    return counts, records


def run(root: Path, cutoff=200):
    if cutoff < 1:
        raise ValueError("positive cutoff required")
    labels_path = root / "abnormal_label.txt"
    labels = H.parse_labels(labels_path.read_text(errors="replace"))
    dirs = {p.name: p for p in root.iterdir() if p.is_dir() and H.APP.fullmatch(p.name)}
    grouped = collections.defaultdict(collections.Counter)
    hasher = hashlib.sha256()

    def read(path):
        raw = path.read_bytes()
        hasher.update(path.relative_to(root).as_posix().encode() + b"\0" + hashlib.sha256(raw).digest())
        return raw.decode("utf-8", errors="replace")

    read(labels_path)
    for app, directory in sorted(dirs.items()):
        label = labels.get(app, {}).get("label") or "unlabeled"
        c = grouped[label]
        c["applications"] += 1
        records = []
        for path in sorted(directory.rglob("*.log")):
            counts, rec = inspect_file(read(path))
            c.update(counts)
            records.extend(rec)
        # Ordering is lexical wall-clock ordering; there are no verified
        # clock offsets, machine identities or cross-host synchrony claims.
        records.sort(key=lambda r: r[0])
        errors = [j for j, (_, lv) in enumerate(records) if lv in ERROR_LEVELS]
        c["applications_with_records"] += bool(records)
        c["applications_over_cutoff"] += len(records) > cutoff
        c["applications_with_error"] += bool(errors)
        c["applications_first_error_after_cutoff"] += bool(errors and errors[0] >= cutoff)
        c["applications_any_error_after_cutoff"] += bool(errors and errors[-1] >= cutoff)
    return {
        "source": "Loghub Hadoop (Zhu et al., ISSRE 2023; Zenodo 8196385)",
        "synthetic": False, "label_policy": "original job-level labels; not adjudicated",
        "source_tree_sha256": hasher.hexdigest(), "prefix_cutoff_records": cutoff,
        "labeled_applications": len(labels), "directories": len(dirs),
        "labels_without_directory": len(set(labels) - set(dirs)),
        "directories_without_label": len(set(dirs) - set(labels)),
        "by_original_label": {k: dict(v) for k, v in sorted(grouped.items())},
        "totals": dict(sum(grouped.values(), collections.Counter())),
    }


def report(result):
    r = result["totals"]
    def get(c, key):
        return c.get(key, 0)
    lines = [
        "# Hadoop real-log parser and context audit", "",
        "Source: Loghub Hadoop, Zhu et al. (ISSRE 2023), [dataset](https://zenodo.org/records/8196385), "
        "[repository](https://github.com/logpai/loghub).",
        "This is an aggregate parser audit, not event-level gold or model accuracy.", "",
        f"- Source-tree SHA-256: `{result['source_tree_sha256']}`",
        f"- Labeled applications: {result['labeled_applications']}; directories: {result['directories']}; "
        f"missing {result['labels_without_directory']}; unlabeled {result['directories_without_label']}.",
        f"- Parsed {r['records']:,} records from {r['physical_lines']:,} physical lines; "
        f"{get(r, 'unparsed_timestamp_lines'):,} unparsed timestamp-like lines, "
        f"{get(r, 'orphan_nonempty_lines'):,} orphan nonempty lines, {get(r, 'continuation_lines'):,} continuations.",
        f"- Host-name mentions: {get(r, 'files_no_host_mention')} files have none, "
        f"{get(r, 'files_one_host_mention')} have one distinct name, "
        f"{get(r, 'files_multiple_host_mentions')} have multiple names. "
        "A mentioned name is not verified source-host provenance.", "",
        f"## Prefix of {result['prefix_cutoff_records']} parsed records", "",
        "| Original job label | Apps | With ERROR/FATAL | First ERROR/FATAL after cutoff | Any ERROR/FATAL after cutoff |",
        "|---|---:|---:|---:|---:|",
    ]
    for k, c in result["by_original_label"].items():
        lines.append(f"| {k} | {c['applications']} | {get(c,'applications_with_error')} | "
                     f"{get(c,'applications_first_error_after_cutoff')} | {get(c,'applications_any_error_after_cutoff')} |")
    lines += ["", "ERROR/FATAL is a severity proxy, not a causal label. Even retaining all such lines "
              "does not prove that the original causal chain is present. The source labels describe "
              "job-level injected conditions, and a published label-quality discussion (Loghub issue #56) "
              "remains unresolved for this study. No model accuracy is estimated.", ""]
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--cutoff", type=int, default=200)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    result = run(a.root, a.cutoff)
    (a.out / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    text = report(result)
    (a.out / "report.md").write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
