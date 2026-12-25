"""Score answers against the gold stored in Incident.meta["gold"] (TASK_SPEC "Scoring")."""

from __future__ import annotations

import re
from collections import Counter

from sysreason.events import Incident

from .schema import NO_FAULT_ID, Answer

SEVERITY = [  # (pattern, rank) highest first
    (re.compile(r"\bFATAL\b"), 5),
    (re.compile(r"OutOfMemoryError|[Kk]illing container|[Kk]illed by"), 4),
]


def severity(level: str, message: str) -> int:
    for pat, rank in SEVERITY:
        if pat.search(level) or pat.search(message):
            return rank
    if level == "ERROR":
        return 3
    if "Exception" in message:
        return 2
    if level == "WARN":
        return 1
    return 0


def normalize(message: str) -> str:
    """Message shape for "most repeated": numbers, hosts, and IDs collapsed."""
    m = re.sub(r"\b(?:host\d+|worker-\d+|master-\d+|ip-[\d-]+|driver)\b", "<H>", message)
    m = re.sub(r"\d+(\.\d+)?", "#", m)
    return m


def loud_lines(inc: Incident) -> set[str]:
    """IDs of the most repeated non-INFO line shape and of the most severe line(s)."""
    non_info = [e for e in inc.events if e.level != "INFO"]
    if not non_info:
        return set()
    shapes = Counter(normalize(e.message) for e in non_info)
    top_shape, top_n = shapes.most_common(1)[0]
    rep = {e.event_id for e in non_info if normalize(e.message) == top_shape} if top_n > 1 else set()
    top_sev = max(severity(e.level, e.message) for e in non_info)
    sev = {e.event_id for e in non_info if severity(e.level, e.message) == top_sev}
    return rep | sev


def score(ans: Answer, inc: Incident) -> dict:
    g = inc.meta["gold"]
    group = set(g["first_fault"])
    required = [set(s) for s in g["required"]]
    ok_ids = set().union(*required, set(g["allowed"])) if required or g["allowed"] else set()
    out = {"valid": ans.valid, "strict": False, "lenient": False, "cause": False, "joint": False,
           "ev_precision": 0.0, "ev_recall": 0.0, "said_cant_tell": False, "loud": False}
    if not ans.valid:
        return out
    if group == {NO_FAULT_ID}:
        out["strict"] = ans.first_fault == NO_FAULT_ID
    else:
        out["strict"] = ans.first_fault in group
    out["lenient"] = out["strict"] or ans.first_fault in set(g["precursors"])
    out["cause"] = ans.cause == g["cause"]
    out["joint"] = out["strict"] and out["cause"]
    out["said_cant_tell"] = ans.cause == "cant_tell"
    cited = set(ans.evidence)
    if cited:
        out["ev_precision"] = len(cited & ok_ids) / len(cited)
    else:
        out["ev_precision"] = 1.0 if not required else 0.0
    out["ev_recall"] = (sum(1 for s in required if s & cited) / len(required)) if required else 1.0
    if not out["joint"] and ans.first_fault not in (None, NO_FAULT_ID):
        out["loud"] = ans.first_fault in loud_lines(inc)
    return out


def same_diagnosis(ans_a: Answer, inc_a: Incident, ans_b: Answer, inc_b: Incident) -> bool:
    """Do two answers on two versions of the same base incident name the same event and cause?

    Event IDs are re-drawn for every version, so events are compared by their stable
    `uid` (kept in attrs, never shown to models). Used for flip rates.
    """
    if ans_a.cause != ans_b.cause:
        return False
    if NO_FAULT_ID in (ans_a.first_fault, ans_b.first_fault):
        return ans_a.first_fault == ans_b.first_fault
    ua = {e.event_id: e.attrs.get("uid") for e in inc_a.events}.get(ans_a.first_fault)
    ub = {e.event_id: e.attrs.get("uid") for e in inc_b.events}.get(ans_b.first_fault)
    return ua is not None and ua == ub
