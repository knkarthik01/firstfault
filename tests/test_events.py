import pytest

from sysreason.events import Event, Incident, read_jsonl, write_jsonl


def _incident():
    return Incident(
        incident_id="demo-001",
        events=[
            Event("e9", 4.0, "driver", "driver", "WARN", "Lost executor 7 on host7"),
            Event("e2", 3.0, "host7", "nodemanager", "WARN", "Container killed for exceeding memory limits"),
            Event("e5", 8.0, "host12", "executor", "ERROR", "Failed to fetch shuffle block 42 from host7"),
            Event("e1", 0.0, "host7", "executor", "INFO", "MemoryStore nearly full"),
        ],
        links=["block 42 was written by executor 7"],
        meta={"synthetic": True, "seed": 388},
    )


def test_timeline_sorted_by_time():
    assert [e.event_id for e in _incident().timeline()] == ["e1", "e2", "e9", "e5"]


def test_by_host_respects_requested_order():
    groups = _incident().by_host(host_order=["driver", "host7"])
    assert list(groups) == ["driver", "host7", "host12"]
    assert [e.event_id for e in groups["host7"]] == ["e1", "e2"]


def test_duplicate_ids_rejected():
    e = Event("x", 0.0, "h", "c", "INFO", "m")
    with pytest.raises(ValueError):
        Incident("bad", [e, e])


def test_jsonl_roundtrip(tmp_path):
    path = tmp_path / "incidents.jsonl"
    assert write_jsonl([_incident()], path) == 1
    [back] = list(read_jsonl(path))
    assert back.to_dict() == _incident().to_dict()


def test_renderings_contain_ids():
    inc = _incident()
    assert "[e5]" in inc.render_timeline()
    assert "=== host7 ===" in inc.render_by_host()
