from firstfault.messages import BY_KEY, LOST_EXECUTOR_REASONS, MESSAGES, PLACEHOLDERS, ROLES, by_role
from firstfault.schema import CAUSES


def test_keys_unique():
    assert len(BY_KEY) == len(MESSAGES)


def test_roles_causes_and_placeholders_valid():
    for m in MESSAGES:
        assert m.role in ROLES, m.key
        assert m.cause is None or m.cause in CAUSES, m.key
        assert m.fields() <= PLACEHOLDERS, (m.key, m.fields() - PLACEHOLDERS)
        assert m.level in {"INFO", "WARN", "ERROR", "FATAL"}, m.key
        assert m.verified == (not m.source.startswith("modeled:")), m.key


def test_every_fault_cause_has_fault_messages():
    for cause in ("memory", "disk", "network", "process_lost", "storage_service"):
        assert by_role("fault", cause), cause


def test_render_fills_all_placeholders():
    values = {f: "X" for f in PLACEHOLDERS}
    for m in MESSAGES:
        out = m.render(**values)
        assert "{" not in out and "}" not in out, m.key
    for r in LOST_EXECUTOR_REASONS.values():
        assert "{" not in r.format(**values)


def test_most_wording_is_verified():
    share = sum(m.verified for m in MESSAGES) / len(MESSAGES)
    assert share >= 0.85
