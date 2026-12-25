import json
import sys
from pathlib import Path

import pytest

from firstfault import plan_runner

FAKE = Path(__file__).resolve().parent / "fake_openai_server.py"


def _args(tmp_path, *extra):
    return ["--plan", "smoke", "--out", str(tmp_path / "out"), "--server-cmd",
            f"{Path(sys.executable).as_posix()} {FAKE.as_posix()} --port {{port}}", "--revision", "test", "--server-wait", "30", *extra]


def test_smoke_plan_two_models_in_parallel(tmp_path):
    assert plan_runner.main(_args(tmp_path)) == 0
    out = tmp_path / "out"
    for model in ("qwen3-4b", "phi4-mini"):
        run = out / f"{model}-dev-2-F2-P1"
        assert (run / "outputs.jsonl").exists() and (run / "analysis" / "report.md").exists()
    status = json.loads((out / "status.json").read_text())
    assert {m: s["server"] for m, s in status.items()} == {"qwen3-4b": "up", "phi4-mini": "up"}
    assert "replies saved" in (out / "summary.md").read_text()


def test_deadline_skips_and_resume_copies(tmp_path):
    first = tmp_path / "first"
    assert plan_runner.main(_args(tmp_path, "--models", "phi4-mini", "--out", str(first))) == 0
    # a zero deadline starts nothing new, but resuming from the first output keeps its replies
    rc = plan_runner.main(_args(tmp_path, "--models", "phi4-mini", "--deadline-hours", "0",
                                "--resume-from", str(first)))
    assert rc == 1
    out = tmp_path / "out"
    assert (out / "phi4-mini-dev-2-F2-P1" / "outputs.jsonl").exists()
    assert "skipped: deadline" in (out / "summary.md").read_text()


def test_test_plan_refuses_before_freeze(tmp_path, monkeypatch):
    from firstfault import harness
    draft = tmp_path / "prereg.md"
    draft.write_text("Status: draft.\n", encoding="utf-8")
    monkeypatch.setattr(harness, "PREREG", draft)
    with pytest.raises(SystemExit, match="FINAL"):
        plan_runner.main(["--plan", "test", "--out", str(tmp_path / "x")])


def test_test_plan_matches_preregistration():
    names = [c.name("qwen3-8b") for c in plan_runner.plan_configs("test", "qwen3-8b", 240)]
    assert "qwen3-8b-test-240-F2-P1P2" in names
    assert "qwen3-8b-test-240-F1-P1-original+order_swap" in names
    assert "qwen3-8b-test-240-F3-P1-original+link_swap" in names
    assert sum(n.startswith("qwen3-8b-dev-40-F2-P1-r") for n in names) == 3
    assert not any("-r" in c.name("phi4-mini") for c in plan_runner.plan_configs("test", "phi4-mini", 240))


def test_failed_server_summary_shows_the_root_error_not_the_wrapper(tmp_path):
    from firstfault.plan_runner import error_lines
    log = tmp_path / "server.log"
    log.write_text(
        "$ vllm serve x\n"
        "(EngineCore pid=314) /usr/bin/ld: cannot find -lcuda: No such file or directory\n"
        "(EngineCore pid=314) collect2: error: ld returned 1 exit status\n"
        "(APIServer pid=194) RuntimeError: Engine core initialization failed. See root cause above.\n",
        encoding="utf-8")
    lines = error_lines(log)
    assert lines[0].startswith("/usr/bin/ld: cannot find -lcuda")
    assert not any("Engine core initialization failed" in line for line in lines)


def test_progress_line_counts_saved_replies(tmp_path):
    from firstfault.plan_runner import progress_line
    run = tmp_path / "qwen3-8b-dev-40-F2-P1P2"
    run.mkdir()
    (run / "outputs.jsonl").write_text("{}\n{}\n{}\n", encoding="utf-8")
    status = {"qwen3-8b": {"server": "up", "runs": [{"run": run.name, "result": "running"}]},
              "phi4-mini": {"server": "starting", "runs": []}}
    line = progress_line(status, tmp_path, 600)
    assert line.startswith("[10 min] ")
    assert "qwen3-8b: server up, 3 replies saved, on qwen3-8b-dev-40-F2-P1P2" in line
    assert "phi4-mini: server starting, 0 replies saved" in line


def test_run_stats_reports_speed_and_caps(tmp_path):
    import json as _json
    from firstfault.plan_runner import run_stats
    rows = [{"seconds": 10, "output_tokens": 100, "time": "2026-11-16T05:00:00+00:00"},
            {"seconds": 30, "output_tokens": 1024, "time": "2026-11-16T05:30:00+00:00"},
            {"seconds": 20, "output_tokens": 50, "time": "2026-11-16T06:00:00+00:00", "error": "timed out"}]
    (tmp_path / "outputs.jsonl").write_text("".join(_json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    s = run_stats(tmp_path)
    assert "median 20 s per call" in s and "3 calls per hour" in s
    assert "1 hit the token cap" in s and "1 call errors" in s


def test_failed_server_is_retried_with_fallback_flags(tmp_path):
    fail = f"{Path(sys.executable).as_posix()} -c \"import sys; print('RuntimeError: no kernel'); sys.exit(1)\""
    args = ["--plan", "smoke", "--out", str(tmp_path / "out"), "--server-cmd", fail, "--revision", "test",
            "--server-wait", "10", "--models", "phi4-mini", "--gpus", "0", "--vllm-fallback=--x"]
    assert plan_runner.main(args) == 1  # a server that never started is a failed plan
    log = (tmp_path / "out" / "logs" / "phi4-mini-server.log").read_text(encoding="utf-8")
    assert log.count("$ ") == 2 and "retrying with '--x'" in log
    status = json.loads((tmp_path / "out" / "status.json").read_text(encoding="utf-8"))
    assert status["phi4-mini"]["server"].startswith("failed to start")
    assert any("RuntimeError: no kernel" in line for line in status["phi4-mini"]["error"])


def test_known_cause_plan():
    configs = plan_runner.plan_configs("kc", "qwen3-4b", 120)
    assert len(configs) == 1
    assert configs[0].name("qwen3-4b") == "qwen3-4b-kc-120-F2-P1"
    assert configs[0].variants == []
