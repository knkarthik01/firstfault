import json
from pathlib import Path

import pytest

from firstfault import harness


def test_review_snapshot_requires_complete_matching_raw_replies(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from review_snapshot import verify_run

    run = tmp_path / "run"
    assert harness.main(["--split", "dev", "--n-base", "1", "--model", "mock",
                         "--out", str(run)]) == 0
    m = json.loads((run / "manifest.json").read_text())
    raw = run / "outputs.jsonl"
    lines = raw.read_text().splitlines()
    cfg = (m["label"], m["split"], m["formats"][0], tuple(m["prompts"]), m["dataset_sha256"], len(lines))
    assert verify_run(run, cfg, source=m["git_commit"]) == len(lines)
    raw.write_text("\n".join(lines[:-1]) + "\n")
    with pytest.raises(ValueError, match="incomplete reply coverage"):
        verify_run(run, cfg, source=m["git_commit"])
    raw.write_text("\n".join(lines + [lines[0]]) + "\n")
    with pytest.raises(ValueError, match="duplicate"):
        verify_run(run, cfg, source=m["git_commit"])
    rows = [json.loads(line) for line in lines]
    rows[0]["user_sha256"] = "tampered"
    raw.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    with pytest.raises(ValueError, match="instance prompt hash mismatch"):
        verify_run(run, cfg, source=m["git_commit"])
