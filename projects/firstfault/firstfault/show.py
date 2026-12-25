"""Show one base incident from saved runs: its warning and error lines, the gold answer, and each model's reply.

    python -m firstfault.show test-0033-preempted --runs runs/test/*-F2-P1P2
    python -m firstfault.show test-0033-preempted --runs runs/test/*-F2-P1P2 --variants red_herring

For a variant, lines are marked against the original by their stable identity (hidden from models):
  +  not in the original      -  in the original, deleted here      ~  same event, new wording
  *  a gold first-fault line
INFO lines are hidden unless a reply names one (or with --all). Verdicts come from firstfault.scoring,
the same code the analysis uses; nothing here changes a score.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import textwrap
from pathlib import Path

from sysreason.events import Incident

from .formats import _line
from .schema import parse_answer
from .scoring import score


def load_incidents(run: Path, base_id: str) -> dict[str, Incident]:
    """The base incident's versions in a run's incidents.jsonl, by variant (reads only matching lines)."""
    key = json.dumps(base_id)
    out = {}
    with (run / "incidents.jsonl").open(encoding="utf-8") as f:
        for line in f:
            if key in line:
                inc = Incident.from_dict(json.loads(line))
                if inc.meta.get("base_id") == base_id:
                    out[inc.meta["variant"]] = inc
    return out


def load_replies(run: Path, base_id: str) -> list[dict]:
    rows = []
    with (run / "outputs.jsonl").open(encoding="utf-8") as f:
        for line in f:
            if base_id in line:
                row = json.loads(line)
                if row.get("base_id") == base_id and not row.get("error"):
                    rows.append(row)
    return rows


def verdict(s: dict, ans) -> str:
    if not s["valid"]:
        return f"invalid ({ans.error})" if ans.error else "invalid"
    if s["joint"]:
        return "right"
    return f"event {'right' if s['strict'] else 'wrong'}, cause {'right' if s['cause'] else 'wrong'}"


def clip(text: str, width: int) -> str:
    return text if len(text) <= width else text[: max(width - 3, 1)] + "..."


def wrap(text: str, width: int, indent: int, max_lines: int | None = None) -> list[str]:
    """Wrap one line to the terminal, continuation lines indented; cap at max_lines with '...'."""
    lines = textwrap.wrap(text, width=max(width, 40), subsequent_indent=" " * indent,
                          break_long_words=True, break_on_hyphens=False) or [text]
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = clip(lines[-1] + " ...", width)
    return lines


def render(inc: Incident, original: Incident | None, replies: list[tuple[str, dict]], width: int,
         all_lines: bool = False) -> list[str]:
    gold = inc.meta["gold"]
    first = set(gold["first_fault"])
    named = {r["answer"].first_fault for _, r in replies}
    before = {e.attrs.get("uid"): e for e in original.events} if original and original is not inc else {}
    now = {e.attrs.get("uid") for e in inc.events}
    rows, shown_info = [], 0                      # rows: (sort time, marker, line)
    for e in inc.timeline():
        mark = "*" if e.event_id in first else " "
        if before:
            old = before.get(e.attrs.get("uid"))
            if old is None:
                mark = "+"
            elif old.message != e.message:
                mark = "~"
        if all_lines or e.level != "INFO" or e.event_id in named or mark in "+~":
            rows.append((e.ts, mark, _line(e)))
            shown_info += e.level == "INFO"
    for uid, e in before.items():
        if uid not in now and (all_lines or e.level != "INFO"):
            rows.append((e.ts, "-", "deleted: " + _line(e).split("] ", 1)[1]))
    rows.sort(key=lambda r: r[0])
    hidden = sum(1 for e in inc.events if e.level == "INFO") - shown_info
    ff = " or ".join(sorted(first))
    out = [f"{inc.meta['base_id']} - {inc.meta['variant']}  ({len(inc.events)} lines"
           + (f", {hidden} INFO hidden)" if hidden else ")"),
           f"gold: first fault {ff}, cause {gold['cause']}", ""]
    for _, m, ln in rows:
        out += wrap(f"{m} {ln}", width, 4)
    if replies:
        name_w = max(len(n) for n, _ in replies)
        out += ["", f"replies ({replies[0][1]['prompt']}):".ljust(name_w + 4) + f"{'event':<7}{'cause':<16}verdict"]
        for name, r in replies:
            a = r["answer"]
            out.append(clip(f"  {name:<{name_w}}  {a.first_fault or '-':<7}{a.cause or '-':<16}"
                            f"{verdict(r['scores'], a)}", width))
            if a.explanation:
                out += wrap(f'  {"":<{name_w}}  "{a.explanation}"', width, name_w + 5, max_lines=2)
    return out


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base_id", help="a base incident id, e.g. test-0033-preempted")
    ap.add_argument("--runs", nargs="+", type=Path, required=True, help="run folders written by firstfault.harness")
    ap.add_argument("--variants", nargs="+", default=["original"])
    ap.add_argument("--prompt", default="P1", help="which prompt's replies to show (default P1)")
    ap.add_argument("--all", action="store_true", help="show INFO lines too")
    a = ap.parse_args(argv)
    width = shutil.get_terminal_size((120, 24)).columns
    versions = load_incidents(a.runs[0], a.base_id)
    if not versions:
        ap.error(f"{a.base_id} is not in {a.runs[0] / 'incidents.jsonl'}")
    blocks = []
    for variant in a.variants:
        if variant not in versions:
            ap.error(f"{a.base_id} has no {variant} version (has: {', '.join(sorted(versions))})")
        inc = versions[variant]
        replies = []
        for run in a.runs:
            for row in load_replies(run, a.base_id):
                if row["incident_id"] == inc.incident_id and row["prompt"] == a.prompt:
                    ans = parse_answer(row["text"], {e.event_id for e in inc.events})
                    row.update(answer=ans, scores=score(ans, inc))
                    replies.append((f"{row['model']} {row['format']}", row))
        blocks.append("\n".join(render(inc, versions.get("original"), replies, width, a.all)))
    print("\n\n".join(blocks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
