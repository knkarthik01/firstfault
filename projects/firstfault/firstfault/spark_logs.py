"""Turn logs from a real Spark-on-YARN run with one injected fault into a FirstFault incident.

    python -m firstfault.spark_logs <run folder> --out <run folder>/incident.jsonl

A run folder is what `inject/inject.py` writes:
  manifest.json   the injection record: fault type, target host, injection time (epoch seconds), command, app id,
                  and log_utc_offset_s, the logs' clock offset from UTC (Spark logs local time; default 0)
  driver.log      the driver's log (spark-submit stderr in client mode, or the AM container's stderr)
  yarn-logs.txt   `yarn logs -applicationId <id>` output (every container's stderr)
  nm/<host>.log   optional NodeManager logs, for kills and memory-limit lines YARN writes there
  executors/<id>.log  instead of yarn-logs.txt, for a standalone cluster (`inject/local_cluster.py`): each
                  executor's stderr, labeled with the machine's address and "executor <id>"

Lines become events in the same shape as the synthetic ones ("Class: message", host, level, seconds from the
first line), so the harness and scorer run unchanged. The gold answer is only *proposed*: the cause comes from
the injected fault, and the first fault is the earliest line after the injection that matches that fault's
signature. `meta.gold_status` stays "proposed" until a person checks it (OPERATIONS.md, real Spark lab), and
an injection that left no matching line gets no first fault at all. Real logs, so `meta.synthetic` is False.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path

from sysreason.events import Event, Incident

# Spark's default log4j pattern: "24/11/20 10:00:01 INFO Executor: message"
SPARK_LINE = re.compile(r"^(\d{2}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}) (TRACE|DEBUG|INFO|WARN|ERROR|FATAL) ([\w.$]+): (.*)$")
# Hadoop's default: "2024-11-20 10:00:01,234 WARN org.apache.hadoop...ContainersMonitorImpl: message"
HADOOP_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),(\d{3}) (TRACE|DEBUG|INFO|WARN|ERROR|FATAL) "
                         r"([\w.$]+): (.*)$")
CONTAINER = re.compile(r"^Container: (container_\S+) on (\S+?)(?:_\d+|:\d+)?$")

# What each injected fault should look like in the logs, and the cause the task's rules give it (TASK_SPEC).
# When no line matches, FALLBACK says what the logs still show: a loss with no logged reason is cant_tell.
FAULTS = {
    "memory_limit": ("memory", r"beyond the '(PHYSICAL|VIRTUAL)' memory limit|OutOfMemoryError|exceeding memory limits"),
    "sigterm": ("process_lost", r"RECEIVED SIGNAL TERM"),
    "kill_executor": ("process_lost", r"Killed by external signal"),  # 137 alone does not establish why the process died
    "disk_full": ("disk", r"No space left on device"),
    "network_delay": ("network", r"timed out|No route to host|has been quiet for \d+ ms"),
    "network_drop": ("network", r"timed out|No route to host|has been quiet for \d+ ms"),
    "shuffle_service_down": ("storage_service", r":7337.*Connection refused|Connection refused.*:7337"),
    # the standalone pilot (inject/local_cluster.py)
    "oom": ("memory", r"OutOfMemoryError"),
    "refused": ("cant_tell", r"Connection refused|Connection reset by peer"),   # packets got through (TASK_SPEC)
    "normal": ("no_fault", None),
}


FALLBACK = ("cant_tell", r"Lost executor \d+ on|Executor lost|no recent heartbeats")


def _short(cls: str) -> str:
    return cls.rsplit(".", 1)[-1]


def parse_spark(text: str, host: str, component: str) -> list[tuple[float, str, str, str, str]]:
    """(epoch seconds, host, component, level, "Class: message") per log line; continuation lines
    (stack traces) are counted onto the line they belong to."""
    out = []
    for raw in text.splitlines():
        m = SPARK_LINE.match(raw)
        if m:
            t = dt.datetime.strptime(m.group(1), "%y/%m/%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp()
            out.append([t, host, component, m.group(2), f"{_short(m.group(3))}: {m.group(4)}", 0])
        elif out and raw.strip():
            out[-1][5] += 1
    return [(t, h, c, lv, msg + (f" (+{n} stack lines)" if n else "")) for t, h, c, lv, msg, n in out]


def parse_hadoop(text: str, host: str, component: str) -> list[tuple[float, str, str, str, str]]:
    out = []
    for raw in text.splitlines():
        m = HADOOP_LINE.match(raw)
        if m:
            t = dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp()
            out.append((t + int(m.group(2)) / 1000, host, component, m.group(3), f"{_short(m.group(4))}: {m.group(5)}"))
    return out


def parse_yarn_logs(text: str, container_executors: dict | None = None) -> list[tuple[float, str, str, str, str]]:
    """Split `yarn logs` output by container and parse each container's log lines."""
    out, host, buf, component = [], None, [], "executor"
    container_executors = container_executors or {}

    def flush():
        if host and buf:
            out.extend(parse_spark("\n".join(buf), host, component))

    for raw in text.splitlines():
        m = CONTAINER.match(raw.strip())
        if m:
            flush()
            host, buf = m.group(2).split(":")[0], []
            ex = container_executors.get(m.group(1))
            component = f"executor {ex}" if ex is not None else "executor"
        elif raw.startswith(("LogType:", "LogLength:", "LogContents:", "Log Contents:", "LogLastModifiedTime:",
                             "End of LogType:", "LogAggregationType:", "=====")):
            continue
        else:
            buf.append(raw)
    flush()
    return out


def build_incident(run: Path) -> Incident:
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    lines = []
    if (run / "driver.log").exists():
        lines += parse_spark((run / "driver.log").read_text(encoding="utf-8", errors="replace"), "driver", "driver")
    if (run / "yarn-logs.txt").exists():
        lines += parse_yarn_logs((run / "yarn-logs.txt").read_text(encoding="utf-8", errors="replace"),
                                 manifest.get("container_executor_map"))
    for f in sorted((run / "executors").glob("*.log")) if (run / "executors").exists() else []:
        lines += parse_spark(f.read_text(encoding="utf-8", errors="replace"),
                             manifest.get("executor_host") or "localhost", f"executor {f.stem}")
    for f in sorted((run / "nm").glob("*.log")) if (run / "nm").exists() else []:
        lines += parse_hadoop(f.read_text(encoding="utf-8", errors="replace"), f.stem, "nodemanager")
    if not lines:
        raise SystemExit(f"{run}: no log lines parsed")
    lines.sort(key=lambda x: x[0])                       # stable: same-second lines keep file order
    t0 = lines[0][0]
    events = [Event(event_id=f"E{i + 1}", ts=round(t - t0, 3), host=h, component=c, level=lv, message=msg,
                    attrs={"source": "real"}) for i, (t, h, c, lv, msg) in enumerate(lines)]
    fault = manifest["fault"]
    cause, pattern = FAULTS[fault["type"]]
    first: list[str] = []
    # Log times are the cluster's local clock read as UTC; the manifest says how far that clock is from UTC.
    offset = manifest.get("log_utc_offset_s", 0)
    after = fault.get("injected_at", t0 - offset) + offset - t0 - 1.0   # 1 s of slack: timestamps are whole seconds
    target = fault.get("host")
    target_executor = fault.get("executor")
    injection_status = fault.get("injection_status")
    exit_code = manifest.get("exit_code")

    def about_target(e):
        if target is not None and e.host != target and target not in e.message:
            return False
        if target_executor is None:
            return True
        # Standalone executors share one host; a signal on a different
        # executor during shutdown is not evidence of the injected target.
        ex = re.escape(str(target_executor))
        return e.component == f"executor {target_executor}" or bool(
            re.search(rf"\bexecutor\s+{ex}\b", e.message, re.I))

    def earliest(pat):
        """Every matching line in the first second that has one: timestamps are whole seconds, so lines logged
        in the same second cannot be ordered, and the gold first fault is a group (TASK_SPEC)."""
        hits = [e for e in events if e.ts >= after and re.search(pat, e.message)
                and about_target(e)]
        return [e.event_id for e in hits if e.ts == hits[0].ts] if hits else []

    gold_status = "proposed"
    observed_marker = False
    if injection_status == "not_confirmed":
        cause, gold_status = "cant_tell", "injection_unconfirmed"
    elif fault["type"] == "normal" and exit_code not in (None, 0):
        cause, gold_status = "cant_tell", "unexpected_job_failure"
    elif pattern:
        first = earliest(pattern)
        observed_marker = bool(first)
        if not first and injection_status == "workload_attempted":
            cause, gold_status = "cant_tell", "target_marker_unobserved"
        elif not first and fault["type"] != "normal":
            cause, first = FALLBACK[0], earliest(FALLBACK[1])
            if not first:
                gold_status = "target_marker_unobserved"
    gold = {"first_fault": first or (["none"] if cause == "no_fault" else []), "cause": cause,
            "required": [first] if first else [], "allowed": [], "precursors": []}
    meta = {"synthetic": False, "source": "real", "fault": fault, "app_id": manifest.get("app_id"),
            "workload": manifest.get("workload"), "gold": gold, "gold_status": gold_status,
            "job_exit_code": exit_code, "observed_target_marker": observed_marker,
            "variant": "original", "base_id": run.name, "template": f"real-{fault['type']}",
            "note": "first fault proposed from the injection record; a person must confirm it before scoring"}
    return Incident(incident_id=f"real-{run.name}", events=events, links=list(manifest.get("links", [])), meta=meta)


def summarize(runs: list[Path]) -> dict:
    """Each run's proposed gold, and whether R1 (first error), R2 (loudest) and S1 (text-only trace-back) name the
    proposed first fault and cause. Exploratory: the gold is unconfirmed until a person checks it."""
    from . import baselines as B
    from .scoring import score
    out = []
    for run in runs:
        inc = build_incident(run)
        g = inc.meta["gold"]
        by_id = {e.event_id: e for e in inc.events}
        first = by_id.get(g["first_fault"][0]) if g["first_fault"] and g["first_fault"][0] != "none" else None
        row = {"run": run.name, "fault": inc.meta["fault"]["type"], "lines": len(inc.events),
               "first_fault": g["first_fault"], "cause": g["cause"],
               "gold_status": inc.meta["gold_status"],
               "injection_status": inc.meta["fault"].get("injection_status", "legacy_unrecorded"),
               "job_exit_code": inc.meta["job_exit_code"],
               "observed_target_marker": inc.meta["observed_target_marker"],
               "first_fault_text": f"{first.host} {first.level} {first.message}" if first else "(none)"}
        for name, fn in (("R1", B.r1_first_error), ("R2", B.r2_loudest), ("S1", B.s1_trace_back)):
            a = fn(inc)
            # No comparison against missing or unsupported proposed gold.
            # Even comparisons on supported proposals are not human-validated accuracy.
            row[name] = bool(score(a, inc)["joint"]) if inc.meta["gold_status"] == "proposed" else None
            picked = by_id.get(a.first_fault)
            row[f"{name}_answer"] = {"first_fault": a.first_fault, "cause": a.cause,
                                     "text": f"{picked.host} {picked.level} {picked.message}"[:200] if picked else None}
        out.append(row)
    return {"synthetic": False, "gold_status": "proposed_not_human_validated", "runs": out}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+", type=Path, help="run folders written by inject/inject.py or inject/local_cluster.py")
    ap.add_argument("--out", type=Path, help="incident.jsonl to write, one run only (default: <run>/incident.jsonl)")
    ap.add_argument("--summary", type=Path, help="also score R1, R2 and S1 on every run; write summary.json here")
    a = ap.parse_args(argv)
    if a.out and len(a.runs) > 1:
        raise SystemExit("--out takes one run")
    for run in a.runs:
        inc = build_incident(run)
        out = a.out or run / "incident.jsonl"
        out.write_text(json.dumps(inc.to_dict()) + "\n", encoding="utf-8")
        g = inc.meta["gold"]
        print(f"{inc.incident_id}: {len(inc.events)} lines; proposed first fault {g['first_fault'] or 'none found'}, "
              f"cause {g['cause']} (needs review)")
    if a.summary:
        a.summary.mkdir(parents=True, exist_ok=True)
        res = summarize(a.runs)
        (a.summary / "summary.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
        for r in res["runs"]:
            print(f"{r['run']}: gold {r['cause']}; R1 {r['R1']}, R2 {r['R2']}, S1 {r['S1']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
