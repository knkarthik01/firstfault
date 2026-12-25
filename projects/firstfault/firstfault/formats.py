"""Render an incident in the three input formats (TASK_SPEC "Input").

F1 raw: one block per machine (driver first, then alphabetical), each in its own time order.
F2 timeline: all lines merged by timestamp (ties: machine name, then event ID).
F3 timeline + links: F2 followed by the known link facts.
"""

from __future__ import annotations

from sysreason.events import Event, Incident

from .messages import BY_KEY


def _line(e: Event, with_host: bool = True) -> str:
    clock = e.attrs.get("clock") or f"{e.ts:.3f}"
    host = f" {e.host}" if with_host else ""
    return f"[{e.event_id}] {clock}{host} {e.level} {e.component}: {e.message}"


def _is_driver(e: Event) -> bool:
    m = BY_KEY.get(e.template_id)
    return (m.component if m else e.component) == "driver"


def f1_raw(inc: Incident, driver: str | None = None) -> str:
    groups = inc.by_host()
    hosts = sorted(groups)
    # The driver is found from what its lines are, not from its name: renamed versions call it anything.
    drv = driver or next((h for h in hosts if any(_is_driver(e) for e in groups[h])), None)
    order = ([drv] if drv in groups else []) + [h for h in hosts if h != drv]
    return "\n\n".join(f"=== {h} ===\n" + "\n".join(_line(e, with_host=False) for e in groups[h]) for h in order)


def f2_timeline(inc: Incident) -> str:
    return "\n".join(_line(e) for e in inc.timeline())


def f3_timeline_links(inc: Incident) -> str:
    facts = "\n".join(f"- {x}" for x in inc.links) or "- (none)"
    return f2_timeline(inc) + "\n\nKnown facts:\n" + facts


FORMATS = {"F1": f1_raw, "F2": f2_timeline, "F3": f3_timeline_links}
