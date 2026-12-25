"""Re-score saved gate predictions and plot baseline accuracy and test coverage."""

import argparse
import collections
import json
from pathlib import Path

from sysreason.events import read_jsonl
from .generator import dataset_hash
from .gate import VARIANTS
from .schema import Answer
from .scoring import score

METHODS = ["R1 first error", "R2 loudest", "R3 most repeated", "R4 last 30 lines", "R5 first error, always cant_tell",
           "Structure oracle", "S1 text-only trace-back"]
LABELS = ["Original", "Order swap", "Link swap", "Missing evidence", "Red herring", "Error flood", "Rename / reword", "Normal run"]


def save_svg(fig, path):
    fig.savefig(path, metadata={"Date": None})
    # Matplotlib adds spaces at SVG path line endings; keep pre-commit hooks clean.
    text = Path(path).read_text(encoding="utf-8")
    Path(path).write_text("\n".join(line.rstrip() for line in text.splitlines()) + "\n", encoding="utf-8")


def load_results(source):
    """Reject stale, incomplete, or mismatched artifacts before charting."""
    source = Path(source)
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    incidents = list(read_jsonl(source / "incidents.jsonl"))
    if dataset_hash(incidents) != manifest["test_sha256"]:
        raise ValueError("Dataset hash differs from manifest; rerun the gate.")
    by_id = {i.incident_id: i for i in incidents}
    if len(by_id) != len(incidents) or not all(i.meta.get("synthetic") is True for i in incidents):
        raise ValueError("Expected unique synthetic incidents.")
    values = collections.defaultdict(list)
    seen = set()
    for line in (source / "predictions.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        key = (row["incident_id"], row["method"])
        if key in seen or key[0] not in by_id:
            raise ValueError("Duplicate prediction or unknown incident.")
        seen.add(key)
        inc = by_id[key[0]]
        values[(key[1], inc.meta["variant"])].append(score(Answer(**row["answer"]), inc)["joint"])
    expected = {(i, m) for i in by_id for m in METHODS + ["Cheat detector"]}
    if seen != expected:
        raise ValueError("Incomplete or unexpected prediction methods; rerun the gate.")
    counts = collections.Counter(i.meta["variant"] for i in incidents)
    if any(not counts[v] for v in VARIANTS):
        raise ValueError("Every charted test type must have at least one item.")
    return manifest, values, counts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", default="runs/gate")
    ap.add_argument("--out", default="runs/gate/charts")
    args = ap.parse_args(argv)
    manifest, values, counts = load_results(args.source)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "svg.hashsalt": "firstfault"})
    dest = Path(args.out)
    dest.mkdir(parents=True, exist_ok=True)
    provenance = (f"Synthetic baseline checks · seed {manifest['seed']} · {manifest['n_base']} base incidents · "
                  f"hash {manifest['test_sha256'][:12]}\n"
                  "Joint accuracy = correct first fault AND cause. Oracle uses privileged fields. No LLM results.")
    data = [[100 * sum(values[(m, v)]) / len(values[(m, v)]) for v in VARIANTS] for m in METHODS]
    fig, ax = plt.subplots(figsize=(12, 4.7))
    im = ax.imshow(data, vmin=0, vmax=100, cmap="Blues", aspect="auto")
    ax.set_xticks(range(len(LABELS)), LABELS, rotation=20, ha="right")
    ax.set_yticks(range(len(METHODS)), METHODS)
    for y, row in enumerate(data):
        for x, value in enumerate(row):
            ax.text(x, y, f"{value:.0f}%", ha="center", va="center", color="white" if value >= 60 else "#172b4d")
    ax.set_title("Can simple rules survive a changed incident?", loc="left", pad=15, weight="bold")
    fig.colorbar(im, ax=ax, label="Joint accuracy (%)", shrink=.8)
    fig.text(.02, .02, provenance, fontsize=9, color="#44546a")
    fig.tight_layout(rect=(0, .13, 1, 1))
    save_svg(fig, dest / "baseline_accuracy.svg")
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(12, 4.8))
    bars = ax.barh(LABELS, [counts[v] for v in VARIANTS], color=["#64748b", "#2563eb", "#2563eb", "#2563eb", "#0f766e", "#0f766e", "#0f766e", "#64748b"])
    ax.invert_yaxis()
    ax.bar_label(bars, padding=5)
    ax.set_xlim(0, max(counts.values()) * 1.18)
    ax.set_xlabel("Generated items (matched variants are not independent incidents)")
    ax.set_title("Coverage: which tests still need more examples?", loc="left", pad=15, weight="bold")
    ax.axvline(150, color="#b45309", linestyle="--", linewidth=1)
    ax.text(151, 7.3, "150: planned minimum for order / link swaps", fontsize=9, color="#92400e")
    fig.text(.02, .02, provenance.split("\n")[0] + "\nBlue: answer should change · Teal: diagnosis should stay · Gray: reference / normal", fontsize=9, color="#44546a")
    fig.tight_layout(rect=(0, .12, 1, 1))
    save_svg(fig, dest / "coverage.svg")
    plt.close(fig)
    print(f"Re-scored {len(METHODS) + 1} methods from saved predictions; wrote two SVG charts to {dest}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
