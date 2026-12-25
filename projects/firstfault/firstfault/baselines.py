"""Rule baselines, the structure oracle, and the cheat detector (TASK_SPEC "Baselines").

Rule baselines see only what a model sees: levels, messages, and the merged
timeline (F2 order). The oracle is allowed to read structure (message types,
parsed values, link facts) to check that every incident is solvable.
"""

from __future__ import annotations

import re
from collections import Counter

from sysreason.events import Incident

from .messages import BY_KEY
from .schema import NO_FAULT_ID, Answer
from .scoring import normalize, severity

CAUSE_KEYWORDS = [  # first match wins
    ("memory", re.compile(r"OutOfMemoryError|memory limit|Java heap|exceeding .*memory", re.I)),
    ("disk", re.compile(r"No space left|disks failed|local dir|local-dirs", re.I)),
    ("process_lost", re.compile(r"preempted|decommissioned|SIGNAL TERM", re.I)),
    ("storage_service", re.compile(r"shuffle server|Auxiliary service", re.I)),
    ("network", re.compile(r"timed out|No route to host|Connection refused", re.I)),
]


def keyword_cause(message: str) -> str:
    for cause, pat in CAUSE_KEYWORDS:
        if pat.search(message):
            return cause
    return "cant_tell"


def _timeline(inc: Incident):
    return inc.timeline()


def _answer(e, cause=None) -> Answer:
    if e is None:
        return Answer(NO_FAULT_ID, "no_fault", [])
    return Answer(e.event_id, cause or keyword_cause(e.message), [e.event_id])


def r1_first_error(inc: Incident) -> Answer:
    for e in _timeline(inc):
        if e.level in ("ERROR", "FATAL"):
            return _answer(e)
    return _answer(None)


def r2_loudest(inc: Incident) -> Answer:
    best, best_s = None, 0
    for e in _timeline(inc):
        s = severity(e.level, e.message)
        if s > best_s:
            best, best_s = e, s
    return _answer(best)


def r3_most_repeated(inc: Incident) -> Answer:
    non_info = [e for e in _timeline(inc) if e.level != "INFO"]
    if not non_info:
        return _answer(None)
    shape, _ = Counter(normalize(e.message) for e in non_info).most_common(1)[0]
    first = next(e for e in non_info if normalize(e.message) == shape)
    return _answer(first)


def r4_last_lines(inc: Incident, n: int = 30) -> Answer:
    tail = _timeline(inc)[-n:]
    for e in tail:
        if e.level != "INFO":
            return _answer(e)
    return _answer(None)


def r5_first_error_cant_tell(inc: Incident) -> Answer:
    """The earliest ERROR line, always labeled `cant_tell`. A degenerate strategy: it shows how far
    'pick the first error and refuse to name a cause' gets on each test type."""
    a = r1_first_error(inc)
    return a if a.first_fault == NO_FAULT_ID else Answer(a.first_fault, "cant_tell", a.evidence)


def majority(inc: Incident, cause: str) -> Answer:
    a = r1_first_error(inc)
    return Answer(a.first_fault, cause, a.evidence)


# ---------------------------------------------------------------- S1: text-only trace-back

# Added after the test run (decision 0013). S1 reads only what a model reads in F2: time order, host, level and
# message text. It applies TASK_SPEC's written rules mechanically: find the first visible failure, follow it to the
# machine it points at, and take the earliest line about that machine that reports a fault or a loss; the cause is
# what that line reports (CAUSE_KEYWORDS, the cause words the R-rules already use). Its rules were written and
# checked on the development stories only, then run once on the test split.

FETCH_FROM = re.compile(r"Failed to get block\(s\) from ([^\s:/]+):(\d+)")
FETCH_DRIVER = re.compile(r"FetchFailed\(BlockManagerId\((\d+), ([^,\s]+), (\d+)")
LOST_EXEC_ON = re.compile(r"Lost executor (\d+) on ([^\s:/]+)")
ABORT_TASK = re.compile(r"Task (\d+) in stage (\S+) failed \d+ times; aborting job")
LOST_TASK_ON = re.compile(r"Lost task (\d+)\.\d+ in stage (\S+) \(TID \d+\) \(([^\s()]+) executor (\d+)\)")
LOSS = re.compile(r"Lost executor|Executor lost|Removing executor|lost executor|unreachable|heartbeat", re.I)
STAY_ALIVE_CAUSES = {"network"}   # TASK_SPEC: network needs both machines alive, so a loss line is never network


def _mentions(e, host: str, exec_id: str | None) -> bool:
    """The line is on `host`, names it, or names executor `exec_id`."""
    if e.host == host or re.search(rf"(?<![\w.-]){re.escape(host)}(?![\w])", e.message):
        return True
    return exec_id is not None and re.search(rf"[Ee]xecutor(?: lost)?:? {exec_id}\b", e.message) is not None


def _report_cause(e) -> str | None:
    """What a line reports, or None if it reports neither a fault nor a loss."""
    cause = keyword_cause(e.message)
    if LOSS.search(e.message):
        return "cant_tell" if cause in STAY_ALIVE_CAUSES else cause
    return None if cause == "cant_tell" else cause


def _first_report(before, host: str, exec_id: str | None):
    for e in before:
        if _mentions(e, host, exec_id):
            cause = _report_cause(e)
            if cause is not None:
                return e, cause
    return None, None


def s1_trace_back(inc: Incident) -> Answer:
    tl = _timeline(inc)
    visible = next((i for i, e in enumerate(tl) if FETCH_FROM.search(e.message) or FETCH_DRIVER.search(e.message)
                    or ABORT_TASK.search(e.message)), None)
    if visible is None:
        return _answer(None)
    v = tl[visible]
    before = tl[:visible]
    m = ABORT_TASK.search(v.message)
    if m is None:                                   # a fetch failure: follow it to the machine it read from
        f = FETCH_FROM.search(v.message)
        src = f.group(1) if f else FETCH_DRIVER.search(v.message).group(2)
        src_exec = None
        for e in tl:
            d = FETCH_DRIVER.search(e.message) or LOST_EXEC_ON.search(e.message)
            if d and (d.group(2) == src):
                src_exec = d.group(1)
                break
        e, cause = _first_report(before, src, src_exec)
        if e is not None:
            return _answer(e, cause)
        timed_out = re.search(r"timed out|No route to host", v.message)
        return _answer(v, "network" if timed_out else "cant_tell")
    task, stage = m.group(1), m.group(2)            # a job abort: follow the failing task to its machine
    attempts = [(e, t) for e in before if (t := LOST_TASK_ON.search(e.message)) and t.group(1) == task
                and t.group(2) == stage]
    if not attempts:
        return _answer(v, "cant_tell")
    host, exec_id = attempts[0][1].group(3), attempts[0][1].group(4)
    e, cause = _first_report(before, host, exec_id)
    if e is not None:
        return _answer(e, cause)
    return _answer(attempts[0][0], "cant_tell")


# ---------------------------------------------------------------- structure oracle

FETCH_KEYS = {"sym.fetch_failed_executor", "net.connect_timeout", "net.no_route", "store.fetch_refused",
              "sym.lost_task_fetch"}
LOSS_KEYS = {"sym.no_heartbeat", "sym.lost_executor", "sym.executor_lost", "sym.shuffle_files_lost",
             "sym.container_failed_52"}


def oracle(inc: Incident, values: dict[str, dict]) -> Answer:
    """Trace back from the visible failure using message types, parsed values, and true times.

    `values` maps event_id -> the parsed field values for that line (exec, host, src_exec, ...).
    """
    tl = _timeline(inc)
    role = {e.event_id: BY_KEY[e.template_id].role for e in tl}
    fetch = [e for e in tl if e.template_id in FETCH_KEYS]
    abort = [e for e in tl if e.template_id == "vis.abort_job"]
    if not fetch and not abort:
        return _answer(None)
    if fetch:
        F = fetch[0]
        src_exec = values[F.event_id]["src_exec"]
        src_host = values[F.event_id]["src_host"]

        def about_src(e):
            v = values[e.event_id]
            return e.host == src_host or v.get("exec") == src_exec or v.get("host") == src_host

        faults = [e for e in tl if e.ts <= F.ts and role[e.event_id] == "fault" and about_src(e)]
        if faults:
            first = faults[0]
            return _answer(first, BY_KEY[first.template_id].cause)
        losses = [e for e in tl if e.ts <= F.ts and e.template_id in LOSS_KEYS and about_src(e)]
        if losses:                                      # source was already lost, reason not logged
            return _answer(losses[0], "cant_tell")
        if role[F.event_id] == "fault":                 # timeout / no route while the source is alive
            return _answer(F, BY_KEY[F.template_id].cause)
        return _answer(F, "cant_tell")
    A = abort[0]
    failing = [e for e in tl if e.ts <= A.ts and role[e.event_id] == "fault"]
    if failing:
        return _answer(failing[0], BY_KEY[failing[0].template_id].cause)
    lost = [e for e in tl if e.ts <= A.ts and e.template_id == "sym.lost_task_reason"]
    return _answer(lost[0] if lost else A, "cant_tell")


# ---------------------------------------------------------------- cheat detector


class CheatDetector:
    """Bag-of-words logistic regression: predicts the cause from the text alone, with no order or links."""

    def __init__(self):
        from sklearn.feature_extraction.text import CountVectorizer
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline
        self.model = make_pipeline(CountVectorizer(token_pattern=r"[A-Za-z_]{3,}", binary=True, min_df=2),
                                   LogisticRegression(max_iter=2000, C=1.0))

    @staticmethod
    def text(inc: Incident) -> str:
        return " ".join(e.message for e in inc.events)

    def fit(self, incidents):
        self.model.fit([self.text(i) for i in incidents], [i.meta["gold"]["cause"] for i in incidents])
        return self

    def predict(self, inc: Incident) -> Answer:
        cause = self.model.predict([self.text(inc)])[0]
        a = r1_first_error(inc)
        if cause == "no_fault":
            return Answer(NO_FAULT_ID, "no_fault", [])
        return Answer(a.first_fault if a.first_fault != NO_FAULT_ID else inc.timeline()[0].event_id, cause, a.evidence)
