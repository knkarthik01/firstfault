import importlib.util
import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "cpu_run_comment.py"


def _load():
    spec = importlib.util.spec_from_file_location("cpu_run_comment", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_comment_from_mock_runs(tmp_path):
    runs = []
    for prompt in ("P1", "P2"):
        out = tmp_path / f"mock-{prompt}"
        subprocess.run([sys.executable, "-m", "firstfault.harness", "--split", "dev", "--n-base", "1",
                        "--model", "mock", "--formats", "F2", "--prompts", prompt, "--out", str(out)],
                       check=True, capture_output=True)
        runs.append(out)
    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"model": "mock"}), encoding="utf-8")
    comment = tmp_path / "comment.md"
    assert _load().main([*map(str, runs), "--meta", str(meta), "--out", str(comment)]) == 0
    text = comment.read_text(encoding="utf-8")
    assert "Joint accuracy" in text and "P1 joint" in text and "P2 joint" in text
    assert len(text) <= 65536
    block = text.split("```json\n", 1)[1].split("\n```", 1)[0]
    recs = [json.loads(line) for line in block.splitlines()]
    assert recs and {"variant", "prompt", "joint", "pred_ff", "gold_ff"} <= set(recs[0])
    assert "Why answers were invalid" in text
    tables = tmp_path / "tables.md"
    assert _load().main(["--from-comment", str(comment), "--out", str(tables)]) == 0
    assert f"{len(recs)} records" in tables.read_text(encoding="utf-8")


def test_format_slips_are_counted_on_invalid_answers_only():
    mod = _load()
    base = {"prompt": "P1", "out_tokens": 90}
    recs = [
        {**base, "valid": False, "pred_ff": "[E538]", "pred_cause": "disk: a local disk full or failing"},
        {**base, "valid": False, "pred_ff": "E5 11:49:09 host1", "pred_cause": "java.lang.OutOfMemoryError"},
        {**base, "valid": True, "pred_ff": "E7", "pred_cause": "memory"},
    ]
    rows = {line.split(" | ")[0].strip("| "): line.rsplit(" | ", 1)[-1].strip(" |")
            for line in mod.slips_table(recs).splitlines()[2:]}
    assert rows["ID written with brackets, like [E538]"] == "1"
    assert rows["log text in first_fault"] == "1"
    assert rows["cause = a cause word plus its description"] == "1"
    assert rows["cause = other text, such as a log message"] == "1"
    assert rows["**invalid answers**"] == "2/3"


def test_no_outputs_gives_short_note(tmp_path):
    comment = tmp_path / "comment.md"
    assert _load().main([str(tmp_path / "missing"), "--out", str(comment)]) == 0
    assert "No run produced outputs" in comment.read_text(encoding="utf-8")
