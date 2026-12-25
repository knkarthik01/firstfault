import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "measure_input_size.py"


def _load():
    spec = importlib.util.spec_from_file_location("measure_input_size", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_measure_small_dev_sample():
    r = _load().measure(n_base=4, seed=388)
    assert r["items"] > 0 and r["fault_items"] > 0
    assert set(r["tokens"]) == {"F1", "F2", "F3"}
    # F3 adds link facts to the F2 timeline, so it is never shorter
    assert r["tokens"]["F3"]["total"] >= r["tokens"]["F2"]["total"]
    assert 0 < r["needed_share_median"] <= 1
