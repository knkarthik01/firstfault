"""Population checks behind the audit notes, over every item of a saved run's incidents.jsonl.

    python -m firstfault.audit_checks <run folder>/incidents.jsonl

The 50-item audit (runs/audit) is a sample; these counts say how many items share a flagged pattern:
  refused_by_shuffle_service  gold cant_tell where the first fault is a connection refused on port 7337
  early_timeout               a chain fetch failure reports a connect timeout sooner after the source executor's
                              loss than the timeout itself, so the attempt began while the executor was alive (a
                              heartbeat loss is dated back by its reported silence)
  red_herring_names_chain     a red herring on a chain host that also names another chain host
  swap_source_silent          an order or link swap whose source machine logs nothing after the first fault
  flood_duplicate_attempts    a flood that reports one task attempt lost under two task IDs
"""

import argparse
import collections
import json
import re
from pathlib import Path

FETCH_TIMEOUT = re.compile(r"Failed to get block\(s\) from (\S+?):\d+: java.io.IOException: Connecting to .* "
                           r"timed out \((\d+) ms\)")
LOST = re.compile(r"Lost executor \d+ on (\S+?):")
HOST = re.compile(r"\bhost\d+\b")
SOURCE = re.compile(r"from (host\d+|ip-[\d-]+|worker-\d+):")
ATTEMPT = re.compile(r"Lost task (\d+\.\d+) in stage (\S+) \(TID (\d+)\)")


def check(inc: dict) -> dict[str, bool]:
    """Which flagged patterns one incident shows."""
    meta, events = inc["meta"], inc["events"]
    by_id = {e["event_id"]: e for e in events}
    gold, variant = meta["gold"], meta["variant"]
    first = [by_id[i] for i in gold.get("first_fault", []) if i in by_id]
    chain = {i for step in gold.get("required", []) for i in step} | set(gold.get("allowed", []))
    chain_hosts = {by_id[i]["host"] for i in chain if i in by_id and by_id[i]["host"] != "driver"}
    for i in chain:
        if i in by_id:
            chain_hosts |= set(HOST.findall(by_id[i]["message"]))
    out = {}
    out["refused_by_shuffle_service"] = gold["cause"] == "cant_tell" and any(
        ":7337" in f["message"] and "Connection refused" in f["message"] for f in first)
    lost = {}
    for e in events:
        m = LOST.search(e["message"])
        if m:
            # a heartbeat timeout reports the loss long after the executor stopped answering
            hb = re.search(r"heartbeat timed out after (\d+) ms", e["message"])
            lost.setdefault(m.group(1), float(e["ts"]) - (int(hb.group(1)) / 1000 if hb else 0))
    out["early_timeout"] = False
    for e in events:
        m = FETCH_TIMEOUT.search(e["message"])
        if m and e["event_id"] in chain:
            src, ms = m.group(1), int(m.group(2))
            out["early_timeout"] = src in lost and 0 <= float(e["ts"]) - lost[src] < ms / 1000
            break
    out["red_herring_names_chain"] = False
    if variant == "red_herring" and first:
        t0 = float(first[0]["ts"])
        extra = [e for e in events if e["event_id"] not in chain and e["level"] in ("WARN", "ERROR")
                 and 0 < t0 - float(e["ts"]) <= 20.5]
        out["red_herring_names_chain"] = any(
            e["host"] in chain_hosts and set(HOST.findall(e["message"])) & (chain_hosts - {e["host"]}) for e in extra)
    out["swap_source_silent"] = False
    if variant in ("link_swap", "order_swap") and first:
        m = SOURCE.search(first[0]["message"])
        if m:
            out["swap_source_silent"] = not any(e["host"] == m.group(1) and float(e["ts"]) > float(first[0]["ts"])
                                                for e in events)
    out["flood_duplicate_attempts"] = False
    if variant == "flood":
        tids = collections.defaultdict(set)
        for e in events:
            m = ATTEMPT.search(e["message"])
            if m:
                tids[(m.group(1), m.group(2))].add(m.group(3))
        out["flood_duplicate_attempts"] = any(len(v) > 1 for v in tids.values())
    return out


def summarize(incidents: list[dict]) -> dict:
    """Counts per flag, overall and by story/variant."""
    totals, by = collections.Counter(), collections.defaultdict(collections.Counter)
    for inc in incidents:
        key = f"{inc['meta']['template']}/{inc['meta']['variant']}"
        for flag, hit in check(inc).items():
            if hit:
                totals[flag] += 1
                by[flag][key] += 1
    return {"items": len(incidents), "totals": dict(totals), "by_story_variant": {k: dict(v) for k, v in by.items()}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("incidents", type=Path, help="incidents.jsonl from a saved run folder")
    a = ap.parse_args(argv)
    incidents = [json.loads(line) for line in a.incidents.read_text(encoding="utf-8").splitlines() if line.strip()]
    print(json.dumps(summarize(incidents), indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
