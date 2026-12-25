import collections
import json

import pytest

from firstfault import analyze, audit, harness
from firstfault import baselines as B
from firstfault import generator as G
from firstfault.formats import FORMATS
from firstfault.scoring import score


def test_prompts_carry_no_generator_only_fields():
    items = G.build(G.DEV_TEMPLATES, 6, 1, "dev")
    for inc in items[:30]:
        for fmt in FORMATS:
            for pid in ("P1", "P2"):
                system, user = harness.build_prompt(inc, fmt, pid)
                assert "{" + "incident}" not in user and "{format_note}" not in user
                for leak in ("precursor", "later_fault", "unrelated_fault", "herring", "uid", "template"):
                    assert leak not in user, (inc.incident_id, fmt, pid, leak)
                for i in inc.meta["gold"]["first_fault"]:
                    if i != "none":
                        assert f"[{i}]" in user          # the gold line is present, but nothing marks it


def test_prompts_spell_out_the_answer_format_and_repeat_it_after_the_logs():
    # A small model on dev copied "[E538]" and "disk: a local disk full or failing" into the
    # answer; the prompts name the exact cause words and repeat the instruction after the logs.
    from firstfault.schema import CAUSES
    inc = G.build(G.DEV_TEMPLATES, 2, 1, "dev")[0]
    for pid in ("P1", "P2"):
        _, user = harness.build_prompt(inc, "F2", pid)
        assert ", ".join(CAUSES) in user
        assert "no brackets" in user
        assert user.rstrip().endswith("in the format described above."), pid
    # P2's timeline is capped so it leaves room for the JSON inside the 1,024-token limit
    assert "at most ten lines" in harness.build_prompt(inc, "F2", "P2")[1]


def test_test_split_is_locked_until_the_preregistration_is_final(tmp_path, monkeypatch):
    draft = tmp_path / "prereg.md"
    draft.write_text("# Pre-registration\n\nStatus: draft.\n", encoding="utf-8")
    monkeypatch.setattr(harness, "PREREG", draft)
    with pytest.raises(SystemExit, match="locked"):
        harness.main(["--split", "test", "--estimate"])
    with pytest.raises(SystemExit, match="locked"):
        harness.main(["--split", "kc", "--estimate"])
    draft.write_text("Status: FINAL (2026-11-13)\n", encoding="utf-8")
    assert harness.prereg_is_final(draft)


def test_mock_run_is_scored_from_raw_replies_and_resumes(tmp_path):
    out = tmp_path / "run"
    args = ["--split", "dev", "--n-base", "6", "--model", "mock", "--formats", "F2", "--prompts", "P1", "P2",
            "--out", str(out), "--workers", "2"]
    assert harness.main(args) == 0
    n = len((out / "outputs.jsonl").read_text(encoding="utf-8").splitlines())
    assert harness.main(args) == 0                       # resume: nothing new
    assert len((out / "outputs.jsonl").read_text(encoding="utf-8").splitlines()) == n
    text, results = analyze.report([out])
    # The mock answers like the first-error rule; the analysis must agree with scoring that rule directly.
    items = G.build(G.DEV_TEMPLATES, 6, 388, "dev")
    direct = collections.defaultdict(list)
    for inc in items:
        direct[inc.meta["variant"]].append(score(B.r1_first_error(inc), inc)["joint"])
    entry = results["configs"]["dev|mock|F2|P1|0"]
    for v, xs in direct.items():
        assert abs(entry[v]["joint"] - 100 * sum(xs) / len(xs)) < 1e-9, v
    assert "5. P1 vs P2, order swap (F2, paired)" in text


def test_repeats_saved_as_separate_runs_are_compared_not_merged(tmp_path):
    runs = []
    for i in (1, 2):
        out = tmp_path / f"run-r{i}"
        assert harness.main(["--split", "dev", "--n-base", "2", "--model", "mock", "--formats", "F2",
                             "--prompts", "P1", "--out", str(out)]) == 0
        runs.append(out)
    with pytest.raises(SystemExit, match="--as-repeats"):
        analyze.report(runs)
    text, results = analyze.report(runs, as_repeats=True)
    assert "## Repeat agreement" in text
    agreement = results["repeat_agreement"]["dev|mock|F2|P1"]
    assert agreement["repeats"] == 2 and agreement["pct"] == 100.0   # the mock is deterministic


def test_audit_sample_covers_every_story_and_test_type(tmp_path):
    assert audit.main(["--split", "dev", "--n-base", "24", "--out", str(tmp_path)]) == 0
    rows = (tmp_path / "audit.csv").read_text(encoding="utf-8").splitlines()[1:]
    cells = {tuple(r.split(",")[2:4]) for r in rows}
    items = G.build(G.DEV_TEMPLATES, 24, 388, "dev")
    assert cells == {(i.meta["template"], i.meta["variant"]) for i in items}
    assert len(rows) == 50
    with pytest.raises(SystemExit, match="prompts are frozen"):
        audit.main(["--split", "test", "--out", str(tmp_path / "t")])


def test_openai_compatible_adapter_against_a_local_server(tmp_path):
    """The adapter sends the prompt, temperature, and extra body, and reads text and usage back."""
    import http.server
    import threading

    seen = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            seen["body"] = json.loads(self.rfile.read(int(self.headers["content-length"])))
            out = json.dumps({"choices": [{"message": {"content": '{"first_fault": "E1"}'}}],
                              "usage": {"prompt_tokens": 11, "completion_tokens": 3}}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        model = harness.OpenAICompatible("m", 64, 0.0, 10, f"http://127.0.0.1:{server.server_port}/v1",
                                         "max_tokens", {"chat_template_kwargs": {"enable_thinking": False}})
        reply = model("sys", "user", "x")
    finally:
        server.shutdown()
    assert seen["path"] == "/v1/chat/completions"
    assert seen["body"]["chat_template_kwargs"] == {"enable_thinking": False}
    assert seen["body"]["temperature"] == 0.0 and seen["body"]["messages"][1]["content"] == "user"
    assert (reply.text, reply.input_tokens, reply.output_tokens) == ('{"first_fault": "E1"}', 11, 3)


def test_looser_rule_never_scores_below_the_preregistered_rule(tmp_path):
    out = tmp_path / "run"
    assert harness.main(["--split", "dev", "--n-base", "3", "--model", "mock", "--formats", "F2",
                         "--prompts", "P1", "--out", str(out)]) == 0
    _, results = analyze.report([out])
    loose = results["looser_rule"]["dev|mock|F2|P1|0"]
    strict = results["configs"]["dev|mock|F2|P1|0"]
    for v in ("order_swap", "link_swap", "missing_evidence"):
        if loose.get(v) is not None:
            assert loose[v] >= strict[v]["paired"]


def test_audit_checks_count_every_item(tmp_path):
    from firstfault import audit_checks
    out = tmp_path / "run"
    assert harness.main(["--split", "dev", "--n-base", "2", "--model", "mock", "--formats", "F2",
                         "--prompts", "P1", "--out", str(out)]) == 0
    incidents = [json.loads(line) for line in (out / "incidents.jsonl").read_text(encoding="utf-8").splitlines()]
    summary = audit_checks.summarize(incidents)
    assert summary["items"] == len(incidents)
    assert all(0 <= n <= len(incidents) for n in summary["totals"].values())


def test_outcomes_split_every_answer_once(tmp_path):
    out = tmp_path / "run"
    assert harness.main(["--split", "dev", "--n-base", "3", "--model", "mock", "--formats", "F2",
                         "--prompts", "P1", "--out", str(out)]) == 0
    _, results = analyze.report([out])
    for v, e in results["configs"]["dev|mock|F2|P1|0"].items():
        o = e["outcomes"]
        assert abs(sum(o.values()) - 100) < 1e-6
        assert abs(o["right"] - e["joint"]) < 1e-6          # right = the registered joint score
        assert abs(o["right"] + o["event_only"] - e["line"]) < 1e-6


def test_ess_refused_needs_cant_tell_and_a_refusal_on_7337():
    from sysreason.events import Event, Incident

    def inc(cause, msg):
        e = Event(event_id="E1", ts=1.0, host="h1", level="ERROR", component="executor", message=msg)
        return Incident(incident_id="x", events=[e], meta={"gold": {"cause": cause, "first_fault": ["E1"]}})

    refused = "Failed to get block(s) from h2:7337: java.net.ConnectException: Connection refused: h2/10.0.0.2:7337"
    assert analyze.ess_refused(inc("cant_tell", refused))
    assert not analyze.ess_refused(inc("storage_service", refused))
    assert not analyze.ess_refused(inc("cant_tell", refused.replace("7337", "38860")))

def test_resume_rejects_different_decoding_settings(tmp_path):
    out = tmp_path / "run"
    args = ["--split", "kc", "--n-base", "1", "--model", "mock", "--out", str(out)]
    assert harness.main(args) == 0
    before = (out / "manifest.json").read_text()
    with pytest.raises(SystemExit, match="incompatible resume field temperature"):
        harness.main(args + ["--temperature", "0.5"])
    assert (out / "manifest.json").read_text() == before
