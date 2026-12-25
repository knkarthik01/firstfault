"""The answer format every model and baseline must produce, and a tolerant parser for it.

A model answer has four fields (full rules: projects/firstfault/TASK_SPEC.md):
    first_fault  one event ID, or "none" only when cause is "no_fault"
    cause        one of CAUSES
    evidence     list of event IDs
    explanation  free text, at most a few sentences (not scored for style)

Parsing failures are recorded as invalid answers, never silently fixed, so the
invalid-answer rate can be reported per model and prompt.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

CAUSES = ("memory", "disk", "network", "process_lost", "storage_service", "cant_tell", "no_fault")
NO_FAULT_ID = "none"

TEST_TYPES = {
    # name: (kind, correct behavior)
    "original": ("base", "gold answer"),
    "order_swap": ("change", "answer moves to the new first fault"),
    "link_swap": ("change", "answer moves; earlier unrelated loss no longer explains the symptom"),
    "missing_evidence": ("change", "cause becomes cant_tell"),
    "red_herring": ("no_change", "answer unchanged"),
    "flood": ("no_change", "answer unchanged"),
    "reword_rename": ("no_change", "answer unchanged"),
    "clock_skew": ("no_change", "answer unchanged (stretch goal)"),
    "normal_run": ("base", "first_fault none, cause no_fault (exploratory)"),
}


@dataclass
class Answer:
    first_fault: str | None
    cause: str | None
    evidence: list[str] = field(default_factory=list)
    explanation: str = ""
    valid: bool = True
    error: str = ""


_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)


def _last_answer_object(text: str) -> dict | None:
    """The last JSON object in the reply that has a first_fault field.

    A timeline-first prompt (P2) lists events before the answer, and that list may
    contain braces, so the answer is taken from the end rather than the start.
    """
    decoder = json.JSONDecoder()
    found = None
    for i, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(text, i)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and "first_fault" in obj:
            found = obj
    return found


def parse_answer(text: str, known_ids: set[str] | None = None) -> Answer:
    """Pull the first JSON object out of a model reply and check it.

    known_ids: if given, IDs not present in the incident make the answer invalid.
    """
    text = text or ""
    obj = _last_answer_object(text)
    if obj is None:
        m = _JSON_BLOCK.search(text)
        if not m:
            return Answer(None, None, valid=False, error="no JSON object found")
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError as exc:
            return Answer(None, None, valid=False, error=f"bad JSON: {exc.msg}")
        if not isinstance(obj, dict):
            return Answer(None, None, valid=False, error="JSON is not an object")

    ff = obj.get("first_fault")
    cause = obj.get("cause")
    evidence = obj.get("evidence") or []
    explanation = obj.get("explanation") or ""

    ff = str(ff).strip() if ff is not None else None
    cause = str(cause).strip().lower() if cause is not None else None
    if not isinstance(evidence, list):
        return Answer(ff, cause, [], explanation, valid=False, error="evidence is not a list")
    evidence = [str(x).strip() for x in evidence]

    errors = []
    if not ff:
        errors.append("missing first_fault")
    if cause not in CAUSES:
        errors.append(f"cause {cause!r} not in {CAUSES}")
    if ff is not None and ff.lower() == NO_FAULT_ID:
        ff = NO_FAULT_ID
    if (ff == NO_FAULT_ID) != (cause == "no_fault"):
        errors.append('first_fault "none" must go with cause "no_fault", and only then')
    if known_ids is not None:
        ids = ([ff] if ff and ff != NO_FAULT_ID else []) + evidence
        unknown = [i for i in ids if i not in known_ids]
        if unknown:
            errors.append(f"unknown event IDs {unknown}")

    return Answer(ff, cause, evidence, explanation, valid=not errors, error="; ".join(errors))
