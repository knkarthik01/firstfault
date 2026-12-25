from firstfault.schema import CAUSES, parse_answer


def test_parses_json_inside_prose():
    text = 'Here is my answer:\n{"first_fault": "E2", "cause": "Memory", "evidence": ["E2", "E3"], "explanation": "..."}'
    a = parse_answer(text, known_ids={"E1", "E2", "E3"})
    assert a.valid and a.first_fault == "E2" and a.cause == "memory" and a.evidence == ["E2", "E3"]


def test_rejects_unknown_cause_and_ids():
    a = parse_answer('{"first_fault": "E9", "cause": "gremlins", "evidence": []}', known_ids={"E1"})
    assert not a.valid
    assert "cause" in a.error and "unknown event IDs" in a.error


def test_no_json():
    a = parse_answer("I think it was memory.")
    assert not a.valid and a.error == "no JSON object found"


def test_cant_tell_is_a_cause():
    assert "cant_tell" in CAUSES


def test_no_fault_answer():
    a = parse_answer('{"first_fault": "none", "cause": "no_fault", "evidence": []}', known_ids={"E1"})
    assert a.valid and a.first_fault == "none"


def test_none_requires_no_fault_and_vice_versa():
    assert not parse_answer('{"first_fault": "none", "cause": "memory", "evidence": []}').valid
    assert not parse_answer('{"first_fault": "E1", "cause": "no_fault", "evidence": []}').valid


def test_takes_the_answer_after_a_timeline():
    text = ('Key events:\n[E1] {weird} 10:00 host1 kill\n[E2] fetch failed\n'
            '{"first_fault": "E1", "cause": "memory", "evidence": ["E1", "E2"], "explanation": "x"}')
    a = parse_answer(text, {"E1", "E2"})
    assert a.valid and a.first_fault == "E1" and a.evidence == ["E1", "E2"]
