"""Loghub Hadoop: parse job logs into sysreason incidents for the real-log check.

Loghub's Hadoop set holds MapReduce jobs (WordCount, PageRank) that ran normally
or with an injected failure: machine down, network disconnection, or disk full.
Labels are per job, so the real-log check scores the *cause* only, plus a
hand-checked sample of first faults.

Download with scripts/fetch_loghub.py (or notebooks/data_check.ipynb in Colab). Raw logs
are never committed.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from sysreason.events import Event, Incident

LINE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) (?P<level>INFO|WARN|ERROR|FATAL|DEBUG) "
    r"\[(?P<thread>[^\]]*)\] (?P<cls>[\w.$]+): (?P<msg>.*)$")
APP = re.compile(r"application_\d+_\d+")
HOST = re.compile(r"\b(MININT-[A-Z0-9]+|msra-sa-\d+)\b", re.I)

# Injected failure -> acceptable FirstFault causes. "Machine down" leaves no logged
# reason on the downed machine, so `cant_tell` is as correct as `process_lost`.
LABEL_TO_CAUSES = {
    "normal": {"no_fault"},
    "machine down": {"process_lost", "cant_tell"},
    "network disconnection": {"network"},
    "disk full": {"disk"},
}


def parse_labels(text: str) -> dict[str, dict]:
    """Tolerant parser for abnormal_label.txt: '#' lines name the workload, 'Label:' lines name the label."""
    labels, workload, label = {}, None, None
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            workload = s.strip("# ").strip() or workload
            continue
        if ":" in s:
            head = s.split(":")[0].strip()
            if head and not APP.search(head):
                label = head.lower()
        for app in APP.findall(s):
            labels[app] = {"workload": workload, "label": label}
    return labels


def parse_lines(text: str, host: str) -> list[dict]:
    """Parse log lines; lines that don't start a record (stack traces) are appended to the previous one."""
    out: list[dict] = []
    for raw in text.splitlines():
        m = LINE.match(raw)
        if m:
            d = m.groupdict()
            d["t"] = datetime.strptime(d["ts"], "%Y-%m-%d %H:%M:%S,%f").timestamp()
            d["host"] = host
            out.append(d)
        elif out and raw.strip():
            out[-1]["msg"] += " | " + raw.strip()[:200]
    return out


def load_job(app_dir: Path, app_id: str, label: dict | None, max_lines: int | None = None) -> Incident:
    """All container logs of one application, merged into one incident.

    The machine name comes from the first MININT-/msra- host mentioned in each
    file; otherwise from the container ID.
    """
    rows: list[dict] = []
    for f in sorted(p for p in app_dir.rglob("*") if p.is_file()):
        text = f.read_text(errors="replace")
        hm = HOST.search(text)
        host = hm.group(1) if hm else f.stem
        rows += parse_lines(text, host)
    rows.sort(key=lambda r: r["t"])
    if max_lines:
        rows = rows[:max_lines]
    t0 = rows[0]["t"] if rows else 0.0
    events = [Event(f"H{i + 1}", round(r["t"] - t0, 3), r["host"], r["cls"].rsplit(".", 1)[-1], r["level"],
                    r["msg"], None, {"thread": r["thread"]}) for i, r in enumerate(rows)]
    lab = (label or {}).get("label")
    return Incident(app_id, events, meta={
        "synthetic": False, "source": "loghub:Hadoop", "workload": (label or {}).get("workload"),
        "injected": lab, "acceptable_causes": sorted(LABEL_TO_CAUSES.get(lab or "", set())),
    })
