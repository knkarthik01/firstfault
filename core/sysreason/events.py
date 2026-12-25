"""Common format for log events and incidents, shared by every project.

An *event* is one log line plus the structured fields we can read from it.
An *incident* is a bundle of events from several machines describing one
failure (or a normal run), plus optional plain facts about data links
(for example "block 42 was written by executor 7").

Design rules
------------
- Keep the original text. Structured fields are added beside it, never in place of it.
- Event IDs carry no meaning. Generators should randomize them so ID order leaks nothing.
- Observed order (timestamps) is kept separate from any claim about cause.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Iterator


@dataclass(frozen=True)
class Event:
    event_id: str
    ts: float                      # seconds since incident start, in the *host's* clock
    host: str                      # machine name as it appears in logs
    component: str                 # e.g. driver, executor, nodemanager, datanode
    level: str                     # INFO, WARN, ERROR, FATAL
    message: str                   # original line text (without timestamp prefix)
    template_id: str | None = None # message template, if known
    attrs: dict = field(default_factory=dict)  # parsed values: block_id, task_id, stage_id, ...


@dataclass
class Incident:
    incident_id: str
    events: list[Event]
    links: list[str] = field(default_factory=list)  # plain facts, no cause-and-effect wording
    meta: dict = field(default_factory=dict)        # provenance: source, seed, template, synthetic flag

    def __post_init__(self) -> None:
        ids = [e.event_id for e in self.events]
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            raise ValueError(f"incident {self.incident_id}: duplicate event IDs {sorted(dupes)}")

    # ---- views used as model inputs -------------------------------------------------

    def timeline(self) -> list[Event]:
        """All events merged and sorted by timestamp (ties broken by host, then ID)."""
        return sorted(self.events, key=lambda e: (e.ts, e.host, e.event_id))

    def by_host(self, host_order: list[str] | None = None) -> dict[str, list[Event]]:
        """Events grouped per machine, each group in that machine's own time order."""
        groups: dict[str, list[Event]] = {}
        for e in sorted(self.events, key=lambda e: (e.ts, e.event_id)):
            groups.setdefault(e.host, []).append(e)
        if host_order:
            ordered = {h: groups[h] for h in host_order if h in groups}
            ordered.update({h: v for h, v in groups.items() if h not in ordered})
            return ordered
        return groups

    def render_timeline(self) -> str:
        return "\n".join(f"[{e.event_id}] t={e.ts:.3f} {e.host} {e.level} {e.message}" for e in self.timeline())

    def render_by_host(self, host_order: list[str] | None = None) -> str:
        blocks = []
        for host, evs in self.by_host(host_order).items():
            lines = [f"=== {host} ==="]
            lines += [f"[{e.event_id}] t={e.ts:.3f} {e.level} {e.message}" for e in evs]
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)

    # ---- serialization -----------------------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "incident_id": self.incident_id,
            "events": [asdict(e) for e in self.events],
            "links": list(self.links),
            "meta": dict(self.meta),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Incident":
        return cls(
            incident_id=d["incident_id"],
            events=[Event(**e) for e in d["events"]],
            links=list(d.get("links", [])),
            meta=dict(d.get("meta", {})),
        )


def write_jsonl(incidents: Iterable[Incident], path: str | Path) -> int:
    """Write incidents one per line with stable key order. Returns the count written."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8") as f:
        for inc in incidents:
            f.write(json.dumps(inc.to_dict(), sort_keys=True, ensure_ascii=False) + "\n")
            n += 1
    return n


def read_jsonl(path: str | Path) -> Iterator[Incident]:
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield Incident.from_dict(json.loads(line))
