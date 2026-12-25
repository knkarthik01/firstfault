"""Summarize one or more firstfault run directories as a Markdown comment.

Used by .github/workflows/cpu-model-run.yml to post dev-split results on a pull request, but it
works on any run directories written by firstfault.harness:

    python scripts/cpu_run_comment.py runs/cpu/* --meta meta.json --out comment.md

The comment has: run details, accuracy by test type and prompt, how invalid answers went
wrong, the firstfault.analyze report, and a compact JSON block with one record per scored
call. To recompute the tables from a comment saved as comment.md (for example when the run
artifacts are gone):

    python scripts/cpu_run_comment.py --from-comment comment.md --out tables.md
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from firstfault import analyze
from firstfault.schema import CAUSES

MAX_CHARS = 64000  # GitHub's comment limit is 65,536 characters


def records(run_dirs: list[Path]) -> list[dict]:
    out = []
    for d in run_dirs:
        _, by_id, rows = analyze.load_run(d)
        for r in rows:
            inc = by_id[r["incident_id"]]
            g, a, s = inc.meta["gold"], r["answer"], r["scores"]
            out.append({
                "id": r["incident_id"], "variant": inc.meta.get("variant"), "prompt": r["prompt"],
                "format": r["format"], "valid": s["valid"], "strict": s["strict"], "cause_ok": s["cause"],
                "joint": s["joint"], "loud": s.get("loud"), "pred_ff": a.first_fault, "pred_cause": a.cause,
                "gold_ff": g["first_fault"], "gold_cause": g["cause"],
                "out_tokens": r.get("output_tokens"), "seconds": r.get("seconds"),
                "reply": (r.get("text") or "")[:400].replace("\n", " "),
            })
    return out


def by_variant_table(recs: list[dict]) -> str:
    prompts = sorted({r["prompt"] for r in recs})
    groups = collections.defaultdict(list)
    for r in recs:
        groups[(r["variant"], r["prompt"])].append(r)
    variants = sorted({r["variant"] for r in recs})
    head = "| test type | " + " | ".join(f"{p} joint (valid)" for p in prompts) + " |"
    lines = [head, "|---|" + "---|" * len(prompts)]
    for v in variants:
        cells = []
        for p in prompts:
            g = groups.get((v, p), [])
            if not g:
                cells.append("–")
                continue
            joint = sum(x["joint"] for x in g)
            valid = sum(x["valid"] for x in g)
            cells.append(f"{joint}/{len(g)} ({valid} valid)")
        lines.append(f"| {v} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


SLIPS = (  # (label, test on a record); an answer can show several
    ("ran into the output-token cap", lambda r: (r.get("out_tokens") or 0) >= 1024),
    ("ID written with brackets, like [E538]", lambda r: (r["pred_ff"] or "").startswith("[")),
    ("log text in first_fault", lambda r: bool(re.search(r"\s", r["pred_ff"] or ""))),
    ("cause = a cause word plus its description",
     lambda r: _bad_cause(r) and (r["pred_cause"] or "").split(":")[0].strip() in CAUSES),
    ("cause = other text, such as a log message",
     lambda r: _bad_cause(r) and (r["pred_cause"] or "").split(":")[0].strip() not in CAUSES),
)


def _bad_cause(r: dict) -> bool:
    return bool(r["pred_cause"]) and r["pred_cause"] not in CAUSES


def slips_table(recs: list[dict]) -> str:
    """How invalid answers went wrong, per prompt, from the saved fields of each record."""
    prompts = sorted({r["prompt"] for r in recs})
    lines = ["| format slip | " + " | ".join(prompts) + " |", "|---|" + "---:|" * len(prompts)]
    for label, test in SLIPS:
        cells = [f"{sum(1 for r in recs if r['prompt'] == p and not r['valid'] and test(r))}" for p in prompts]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    cells = [f"{sum(not r['valid'] for r in recs if r['prompt'] == p)}/{sum(r['prompt'] == p for r in recs)}"
             for p in prompts]
    lines.append("| **invalid answers** | " + " | ".join(cells) + " |")
    # P2 asks for a timeline before the JSON; a reply that opens with the JSON skipped it
    cells = [f"{sum(_text_first(r) for r in recs if r['prompt'] == p)}/{sum(r['prompt'] == p for r in recs)}"
             for p in prompts]
    lines.append("| replies with text before the JSON (P2's timeline) | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _text_first(r: dict) -> bool:
    reply = (r.get("reply") or "").lstrip()
    return bool(reply) and not reply.startswith(("{", "```"))


def records_from_comment(text: str) -> list[dict]:
    """The per-call records saved in a comment this script wrote."""
    block = text.split("```json\n", 1)[1].split("\n```", 1)[0]
    return [json.loads(line) for line in block.splitlines() if line.strip()]


def build(run_dirs: list[Path], meta: dict) -> str:
    recs = records(run_dirs)
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.run([sys.executable, "-m", "firstfault.analyze", *map(str, run_dirs), "--out", tmp],
                              capture_output=True, text=True)
        report = (Path(tmp) / "report.md").read_text(encoding="utf-8") if proc.returncode == 0 else \
            f"firstfault.analyze failed:\n```\n{proc.stderr[-2000:]}\n```"
    secs = [r["seconds"] for r in recs if r["seconds"]]
    toks = [r["out_tokens"] for r in recs if r["out_tokens"]]
    parts = [
        "## CPU dev run (synthetic dev split only)",
        "",
        "| | |", "|---|---|",
        *[f"| {k} | {v} |" for k, v in meta.items()],
        f"| scored calls | {len(recs)} |",
        f"| seconds per call | median {sorted(secs)[len(secs) // 2]:.0f}, max {max(secs):.0f} |" if secs else "| seconds per call | – |",
        f"| output tokens per call | median {sorted(toks)[len(toks) // 2]} |" if toks else "| output tokens per call | – |",
        "",
        "### Joint accuracy (first fault and cause both right) by test type",
        "",
        by_variant_table(recs) if recs else "_no scored calls_",
        "",
        "### Why answers were invalid",
        "",
        slips_table(recs) if recs else "_no scored calls_",
        "",
        "<details><summary>firstfault.analyze report</summary>",
        "",
        report,
        "",
        "</details>",
        "",
    ]
    text = "\n".join(parts)
    # one record per call; drop reply excerpts first if the comment would be too long
    for keep_reply in (True, False):
        rows = [r if keep_reply else {k: v for k, v in r.items() if k != "reply"} for r in recs]
        block = "<details><summary>per-call records (JSON)</summary>\n\n```json\n" + \
            "\n".join(json.dumps(r, sort_keys=True) for r in rows) + "\n```\n</details>\n"
        if len(text) + len(block) <= MAX_CHARS:
            return text + block
    return text[:MAX_CHARS - 200] + "\n\n_(truncated; full outputs are in the run artifacts)_\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="*", type=Path)
    ap.add_argument("--meta", type=Path, help="JSON object of run details to show at the top")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--from-comment", type=Path,
                    help="recompute the accuracy and format-slip tables from a saved comment instead of run dirs")
    a = ap.parse_args(argv)
    if a.from_comment:
        recs = records_from_comment(a.from_comment.read_text(encoding="utf-8"))
        a.out.write_text(f"{len(recs)} records\n\n{by_variant_table(recs)}\n\n{slips_table(recs)}\n",
                         encoding="utf-8")
        return 0
    if not a.runs:
        ap.error("give run directories or --from-comment")
    meta = json.loads(a.meta.read_text(encoding="utf-8")) if a.meta else {}
    run_dirs = [d for d in a.runs if (d / "outputs.jsonl").exists()]
    text = build(run_dirs, meta) if run_dirs else "## CPU dev run\n\nNo run produced outputs.\n"
    a.out.write_text(text + log_tails([d for d in a.runs if d not in run_dirs]), encoding="utf-8")
    return 0


def log_tails(failed: list[Path], lines: int = 40) -> str:
    """Last lines of job.log / llama-server.log for runs that produced no outputs."""
    parts = []
    for d in failed:
        for name in ("job.log", "llama-server.log", "mem.log"):
            f = d / name
            if f.exists():
                tail = "\n".join(f.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
                parts.append(f"<details><summary>{d.name}/{name} (last {lines} lines)</summary>\n\n```\n{tail}\n```\n</details>\n")
    return "\n" + "\n".join(parts) if parts else ""


if __name__ == "__main__":
    sys.exit(main())
