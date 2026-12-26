"""Verify recovered November replies and generate a no-inference review snapshot.

Run with the original archive extracted and the December evidence tree available.
No data, model replies, credentials or private notebook URLs enter the output.
"""
from __future__ import annotations

import argparse
import json
from itertools import product
from pathlib import Path

from firstfault import analyze, harness
from report_v2 import report as december_report

NOV_SOURCE = "1f99b47773053133e46642a3cb86508f577c5dec"
NOV_ARCHIVE_SHA = "6935d3b4ea5f13b877d1a9baa3e4397bf000decfe1c517ab0835582039a6c735"
# Frozen recovered manifests: label, split, format, prompts, dataset digest, number of replies.
CONFIGS = {
    f"{label}-test-240-{suffix}": (label, "test", fmt, prompts, digest, n)
    for label in ("qwen3-4b", "phi4-mini")
    for suffix, fmt, prompts, digest, n in (
        ("F1-P1-original+order_swap", "F1", ("P1",), "eefe766bc2fd749eeffdb8c86a14a9f9e467152012577106f8576d9c43b31db5", 400),
        ("F2-P1P2", "F2", ("P1", "P2"), "834d617e60dc16aa8c69cd9ac3fd86bcbbb6b3254886ed2f23b7390a0d5a49ed", 3008),
        ("F3-P1-original+link_swap", "F3", ("P1",), "4041f6dbd653bddaef5388fbdbeaa22b5a99ee41d21e2d662901f77450f7b7c4", 400),
    )
}
CONFIGS.update({
    f"qwen3-4b-dev-40-F2-P1-r{i}": (
        "qwen3-4b", "dev", "F2", ("P1",),
        "b2860b8d18d594812deaefd2e9230bd72d60a3a00e3d45f7c6788e4692e07f66", 250,
    )
    for i in range(1, 4)
})


def verify_run(run: Path, config: tuple, source: str = NOV_SOURCE) -> int:
    label, split, fmt, prompts, digest, count = config
    manifest, incidents, scored = analyze.load_run(run)
    if (manifest["label"], manifest["split"], manifest["formats"], set(manifest["prompts"]),
            manifest["dataset_sha256"], manifest["repeats"], manifest["git_commit"]) != (
            label, split, [fmt], set(prompts), digest, 1, source):
        raise ValueError(f"{run.name}: manifest differs from registered archive")
    for pid in prompts:
        if harness.sha("\n".join(harness.load_prompt(pid))) != manifest["prompts"][pid]:
            raise ValueError(f"{run.name}: template prompt hash mismatch")
    expected = set(product(incidents, (fmt,), prompts, (label,), (0,)))
    seen = set()
    for line in (run / "outputs.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        key = (row["incident_id"], row["format"], row["prompt"], row["model"], row["repeat"])
        if key not in expected or key in seen or row.get("error"):
            raise ValueError(f"{run.name}: unexpected, duplicate or failed reply: {key}")
        seen.add(key)
        _, user = harness.build_prompt(incidents[row["incident_id"]], fmt, row["prompt"])
        if (row["prompt_sha256"] != manifest["prompts"][row["prompt"]]
                or row["user_sha256"] != harness.sha(user)):
            raise ValueError(f"{run.name}: instance prompt hash mismatch")
    if seen != expected or len(scored) != count or len(seen) != count:
        raise ValueError(f"{run.name}: incomplete reply coverage")
    return len(scored)


def verify(root: Path) -> dict[str, int]:
    saved = {p.parent.name for p in root.glob("*/manifest.json")}
    if saved != CONFIGS.keys():
        raise ValueError("Original archive must contain exactly the nine expected run folders")
    return {name: verify_run(root / name, conf) for name, conf in sorted(CONFIGS.items())}


def paired_cell(metrics: dict) -> str:
    return f"{round(metrics['paired'] * metrics['n'] / 100)}/{metrics['n']} ({metrics['paired']:.1f}%)"


def render(november: Path, december: Path) -> str:
    verified = verify(november)
    test = [november / name for name in verified if CONFIGS[name][1] == "test"]
    dev = [november / name for name in verified if CONFIGS[name][1] == "dev"]
    _, rescored = analyze.report(test)
    _, repeated = analyze.report(dev, as_repeats=True)
    test_n = sum(verified[p.name] for p in test)
    dev_n = sum(verified[p.name] for p in dev)
    lines = [
        "# FirstFault research v2 — author review checkpoint", "",
        "**December 25, 2026.** AI-assisted review draft, not a new publication. The original November results,",
        "registered test set and hypotheses are frozen. No new November inference was performed.", "",
        "## Recovered November experiment", "",
        f"Reverified {len(verified)} original run folders ({test_n:,} held-out replies and {dev_n:,} dev-repeat replies;",
        f"{sum(verified.values()):,} total transport-success replies). The source commit recorded by all manifests is",
        f"`{NOV_SOURCE}` (in the private development repository; this public repository is a later clean snapshot). Dataset hashes, frozen prompt-template hashes, rendered instance hashes and",
        "full expected reply keys match. No transport failures were present; invalid model answers remain wrong.",
        "The test analysis was regenerated from the replies with the existing scorer.", "",
        "### Original headline configuration (F2/P1, fp16 GPU)", "",
        "| Model | Original joint accuracy | Order swap both correct | Link swap both correct |",
        "|---|---:|---:|---:|",
    ]
    for model in ("qwen3-4b", "phi4-mini"):
        c = rescored["configs"][f"test|{model}|F2|P1|0"]
        o = c["original"]
        lines.append(f"| {model} | {round(o['joint'] * o['n'] / 100)}/{o['n']} ({o['joint']:.1f}%) | "
                     f"{paired_cell(c['order_swap'])} | {paired_cell(c['link_swap'])} |")
    lines += ["", "These are event-and-cause joint scores, not event-only scores. A paired pass requires both",
              "versions correct. The complete original bootstrap intervals, comparisons, and sensitivity analyses",
              "are in the regenerated November analysis, not replaced by the December pilots.", "",
              "Dev repeats (not an independent held-out evaluation):"]
    for row in repeated["repeat_agreement"].values():
        lines.append(f"- {row['same']}/{row['n']} all-valid items have the same diagnosis across "
                     f"{row['repeats']} repeats; {row['same_text']}/{row['n_text']} identical reply texts.")
    lines += ["", "### Archive and rebuild", "",
              "Original archive: `firstfault-november-original-runs.zip` (recovered from the original Kaggle notebook).",
              f"Original ZIP SHA-256: `{NOV_ARCHIVE_SHA}`.", "",
              "The raw archive and December evidence are preserved separately for the author but are not in Git.",
              "Public release of those assets is still required for independent end-to-end reproduction.",
              "The November standalone Spark pilot's separate raw trace archive was not recovered; do not substitute",
              "later CI traces in its original table or claim a byte-identical full manuscript rebuild.", "",
              "See [rebuild instructions](README.md#december-review-checkpoint) for the commands.", "",
              "---", "", december_report(december).replace(
                  "# FirstFault: research validation supplement", "# December validation supplement", 1), "",
              "## Outstanding for the expanded follow-up (outside the v1 preprint)", "",
              "- Full registered known-cause GPU cohort: no results in this snapshot. Additional hosted-model experiments follow a [separate prospective protocol](https://github.com/knkarthik01/firstfault/tree/research/hosted-reasoning-cohort); no results are claimed.",
              "- Independent blinded engineer review of the synthetic sample and real-trace proposals.",
              "- External authors must be able to obtain the raw model-reply and evidence archives; current snapshot is review-ready, not fully publicly reproducible.",
              "- Expanded follow-up manuscript and author review, including AI assistance and relevant author affiliation disclosures.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--november", required=True, type=Path)
    parser.add_argument("--december", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    text = render(args.november, args.december)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
