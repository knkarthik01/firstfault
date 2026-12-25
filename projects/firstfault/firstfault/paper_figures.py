"""Paper figures for the report, drawn from analysis results (results.json) with matplotlib.

    python -m firstfault.paper_figures --analysis runs/analysis-test --out runs/report/figures

Writes vector PDFs sized for a NeurIPS page (5.5 in text width):
  accuracy.pdf     accuracy by test type, 95% intervals (replaces the accuracy table in the main text)
  analysis.pdf     locating vs naming, saying cant_tell, and flip rates
  landscape.pdf    cited evaluations by year and by what they do, with this project's next steps

Colors follow a validated two-slot categorical palette (blue, orange; CVD and normal-vision checks pass);
prompt is a second encoding (filled = P1, hollow = P2), so identity never rests on color alone.
Every plotted number comes from results.json; the landscape panel plots publication years of cited work.
"""

import argparse
import json
from pathlib import Path

MODELS = [("phi4-mini", "Phi-4-mini", "#2a78d6"), ("qwen3-4b", "Qwen3-4B", "#eb6834")]
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e4e3df"
STAY = [("original", "Original"), ("red_herring", "Red\nherring"), ("flood", "Flood"), ("reword_rename", "Rename /\nreword")]
CHANGE = [("order_swap", "Order\nswap"), ("link_swap", "Link\nswap"), ("missing_evidence", "Missing\nevidence")]

# Cited work by year and by what its evaluation does (refs.bib keys in comments); lane 0 is the top row.
# (x, lane, label, placement) with placement one of above / below / left; hollow points after 2026 are plans.
LANDSCAPE = [
    (2023.0, 0, "Ahmed et al.\n(ICSE)", "above"),                          # ahmed2023
    (2024.0, 0, "RCACopilot\n(EuroSys)", "above"),                         # chen2024rcacopilot
    (2024.5, 0, "RCAEval", "below"),                                        # pham2024rcaeval
    (2025.0, 0, "OpenRCA, AIOpsLab,\nITBench", "above"),                   # xu2025openrca, chen2025aiopslab, jha2025itbench
    (2026.0, 0, "DistDebug-Bench", "above"),                               # distdebug2026
    (2026.0, 1, "Riddell et al., Kim et al., Cai et al.", "left"),        # riddell2026, kim2026, cai2026
    (2024.0, 3, "SWE-bench (code)", "left"),                               # jimenez2024swebench
]
THIS_WORK = (2026.0, 2, "FirstFault (this work)")
PLANNED = [(2027.15, 2, "real Spark faults"), (2027.15, 3, "failed Spark jobs,\nchecked by rerun")]
LANES = ["Scores the\nfinal answer", "Studies the\nreasoning", "Varies one input\nproperty", "Repairs and\nreruns"]


def _setup():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 7.5, "axes.titlesize": 8, "axes.labelsize": 7.5,
        "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7, "axes.edgecolor": GRID,
        "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "axes.linewidth": 0.6,
        "xtick.major.width": 0.6, "ytick.major.width": 0.6, "pdf.fonttype": 42, "svg.hashsalt": "firstfault",
    })
    return plt


def _style(ax, ylabel=None):
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.tick_params(length=0)
    if ylabel:
        ax.set_ylabel(ylabel)


def _key(model: str, prompt: str, fmt: str = "F2") -> str:
    return f"test|{model}|{fmt}|{prompt}|0"


def accuracy_figure(res: dict, path: Path) -> None:
    """Dot plot with 95% intervals: answer-staying types (accuracy on the version) and answer-changing
    types (paired accuracy), for each model and prompt, F2."""
    plt = _setup()
    fig, axes = plt.subplots(1, 2, figsize=(5.5, 2.0), sharey=True, gridspec_kw={"width_ratios": [4, 3.1]})
    offsets = {("phi4-mini", "P1"): -0.24, ("phi4-mini", "P2"): -0.08, ("qwen3-4b", "P1"): 0.08,
               ("qwen3-4b", "P2"): 0.24}
    for ax, variants, title, metric in ((axes[0], STAY, "Answer should stay (accuracy on the version)", "joint"),
                                        (axes[1], CHANGE, "Answer should change (paired)", "paired")):
        for model, name, color in MODELS:
            for prompt in ("P1", "P2"):
                cfg = res["configs"].get(_key(model, prompt))
                if not cfg:
                    continue
                xs, ys, lo, hi = [], [], [], []
                for i, (v, _) in enumerate(variants):
                    c = cfg.get(v)
                    if not c or c.get(metric) is None:
                        continue
                    ci = c.get(f"{metric}_ci") or [c[metric], c[metric]]
                    xs.append(i + offsets[(model, prompt)])
                    ys.append(c[metric])
                    lo.append(c[metric] - ci[0])
                    hi.append(ci[1] - c[metric])
                ax.errorbar(xs, ys, yerr=[lo, hi], fmt="o", ms=4.2, color=color, ecolor=color, elinewidth=0.9,
                            capsize=0, mfc=color if prompt == "P1" else "white", mew=1.1,
                            label=f"{name}, {prompt}")
        ax.set_xticks(range(len(variants)), [label for _, label in variants])
        ax.set_xlim(-0.6, len(variants) - 0.4)
        ax.set_title(title, loc="left", color=INK, pad=4)
        _style(ax)
    axes[0].set_ylim(0, 75)
    axes[0].set_yticks([0, 25, 50, 75])
    axes[0].set_ylabel("Accuracy (%)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=4, frameon=False, bbox_to_anchor=(0.5, -0.02),
               handletextpad=0.3, columnspacing=1.4)
    fig.tight_layout(rect=(0, 0.08, 1, 1), w_pad=1.2)
    fig.savefig(path, metadata={"CreationDate": None})
    plt.close(fig)


def analysis_figure(res: dict, path: Path) -> None:
    """(a) the outcome of each answer, (b) saying cant_tell when it is the answer,
    (c) diagnoses changed by a harmless edit. F2."""
    plt = _setup()
    from matplotlib.patches import Patch
    fig, axes = plt.subplots(1, 3, figsize=(5.5, 2.15), gridspec_kw={"width_ratios": [2.1, 1.25, 1.45]})
    # (a) stacked outcomes per answer, P1: model by hue, outcome by lightness; invalid hatched
    ax = axes[0]
    types = [("original", "Original"), ("red_herring", "Red herring"), ("order_swap", "Order swap"),
             ("link_swap", "Link swap"), ("missing_evidence", "Missing evid.")]
    parts = [("right", 1.0, None), ("event_only", 0.45, None), ("wrong_event", None, None), ("invalid", None, "////")]
    for j, (model, name, color) in enumerate(MODELS):
        cfg = res["configs"].get(_key(model, "P1"), {})
        for i, (v, _) in enumerate(types):
            o = cfg.get(v, {}).get("outcomes")
            if not o:
                continue
            y, left = i + (-0.2 if j == 0 else 0.2), 0.0
            for k, alpha, hatch in parts:
                w = o[k]
                if k == "wrong_event":
                    kw = {"color": GRID}
                elif k == "invalid":
                    kw = {"facecolor": "white", "edgecolor": "#b9b7b1", "hatch": hatch, "linewidth": 0.0}
                else:
                    kw = {"color": color, "alpha": alpha}
                ax.barh(y, w, left=left, height=0.36, **kw)
                left += w
    ax.set_yticks(range(len(types)), [label for _, label in types])
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Share of answers (%), P1")
    ax.set_title("(a) Outcome of each answer", loc="left", color=INK, pad=4)
    for side in ("top", "right", "bottom"):
        ax.spines[side].set_visible(False)
    ax.tick_params(length=0)
    # (b) cant_tell recall
    ax = axes[1]
    labels, vals, colors, fills, texts = [], [], [], [], []
    for model, name, color in MODELS:
        for prompt in ("P1", "P2"):
            s = res["summary"].get(_key(model, prompt), {}).get("said_cant_tell", {}).get("cant_tell")
            if not s or not s["n"]:
                continue
            labels.append(f"{name}\n{prompt}")
            vals.append(100 * s["k"] / s["n"])
            colors.append(color)
            fills.append(color if prompt == "P1" else "white")
            texts.append(f"{s['k']}/{s['n']}")
    ys = range(len(vals))
    ax.barh(list(ys), vals, height=0.55, color=fills, edgecolor=colors, linewidth=1.0)
    for y, v, t in zip(ys, vals, texts):
        ax.text(v + 1.5, y, t, va="center", fontsize=6.5, color=INK2)
    ax.set_yticks(list(ys), labels, fontsize=6.5)
    ax.invert_yaxis()
    ax.set_xlim(0, 50)
    ax.set_xticks([0, 25, 50])
    ax.set_xlabel("Said cant_tell when right (%)")
    ax.set_title("(b) Abstaining", loc="left", color=INK, pad=4)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.tick_params(length=0)
    # (c) flip rate on answer-staying tests
    ax = axes[2]
    stay = [("red_herring", "Herring"), ("flood", "Flood"), ("reword_rename", "Reword")]
    offsets = {("phi4-mini", "P1"): -0.27, ("phi4-mini", "P2"): -0.09, ("qwen3-4b", "P1"): 0.09,
               ("qwen3-4b", "P2"): 0.27}
    for model, name, color in MODELS:
        for prompt in ("P1", "P2"):
            cfg = res["configs"].get(_key(model, prompt), {})
            xs = [i + offsets[(model, prompt)] for i, (v, _) in enumerate(stay) if cfg.get(v, {}).get("flip") is not None]
            ys = [cfg[v]["flip"] for v, _ in stay if cfg.get(v, {}).get("flip") is not None]
            ax.bar(xs, ys, width=0.16, color=color if prompt == "P1" else "white", edgecolor=color, linewidth=1.0)
    ax.set_xticks(range(len(stay)), [label for _, label in stay])
    ax.set_ylim(0, 100)
    ax.set_yticks([0, 50, 100])
    ax.set_ylabel("Diagnoses changed (%)")
    ax.set_title("(c) Harmless edits", loc="left", color=INK, pad=4)
    _style(ax)
    handles = [Patch(color=c, label=n) for _, n, c in MODELS] + [
        Patch(color=INK2, label="(a) right"), Patch(color=INK2, alpha=0.45, label="(a) right event, wrong cause"),
        Patch(color=GRID, label="(a) wrong event"),
        Patch(facecolor="white", edgecolor="#b9b7b1", hatch="////", label="(a) invalid"),
        Patch(facecolor=INK2, edgecolor=INK2, label="(b, c) P1"), Patch(facecolor="white", edgecolor=INK2, label="(b, c) P2")]
    fig.legend(handles=handles, loc="lower center", ncol=4, frameon=False, bbox_to_anchor=(0.5, -0.015),
               handlelength=1.0, handletextpad=0.35, columnspacing=0.9, fontsize=6.3)
    fig.tight_layout(rect=(0, 0.12, 1, 1), w_pad=0.9)
    fig.savefig(path, metadata={"CreationDate": None})
    plt.close(fig)


def landscape_figure(path: Path) -> None:
    """Cited evaluations by year and by what they do, with this work's next steps in a shaded band."""
    plt = _setup()
    fig, ax = plt.subplots(figsize=(5.5, 1.75))
    accent = "#2a78d6"
    ax.axvspan(2026.55, 2027.95, color="#f3f2ef", linewidth=0, zorder=0)
    ax.text(2027.25, -0.72, "next", ha="center", va="center", fontsize=6.5, color=INK2, style="italic")
    for lane in range(len(LANES)):
        ax.plot([2022.75, 2027.95], [lane, lane], color=GRID, linewidth=0.6, zorder=1)
    offset = {"above": (0, 5, "center", "bottom"), "below": (0, -5, "center", "top"),
              "left": (-6, 0, "right", "center")}
    for x, lane, label, where in LANDSCAPE:
        ax.plot(x, lane, "o", ms=4.5, color=INK2, mfc="white", mew=1.0, zorder=3)
        dx, dy, ha, va = offset[where]
        ax.annotate(label, (x, lane), xytext=(dx, dy), textcoords="offset points", ha=ha, va=va,
                    fontsize=5.9, color=INK2, linespacing=1.05)
    x0, lane0, label0 = THIS_WORK
    path_x, path_y = [x0] + [x for x, _, _ in PLANNED], [lane0] + [lane for _, lane, _ in PLANNED]
    ax.plot(path_x, path_y, color=accent, linewidth=0.9, linestyle=(0, (2, 2)), zorder=2)
    ax.plot(x0, lane0, "o", ms=6, color=accent, zorder=4)
    ax.annotate(label0, (x0, lane0), xytext=(-7, 0), textcoords="offset points", ha="right", va="center",
                fontsize=6.3, color=INK, weight="bold")
    for x, lane, label in PLANNED:
        ax.plot(x, lane, "o", ms=5, color=accent, mfc="white", mew=1.1, zorder=4)
        ax.annotate(label, (x, lane), xytext=(7, 0), textcoords="offset points", ha="left", va="center",
                    fontsize=5.9, color=INK2, linespacing=1.05)
    ax.set_yticks(range(len(LANES)), LANES, fontsize=6.5)
    ax.set_ylim(len(LANES) - 0.45, -0.95)
    ax.set_xlim(2022.6, 2027.95)
    ax.set_xticks([2023, 2024, 2025, 2026], ["2023", "2024", "2025", "2026"])
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)
    ax.tick_params(length=0)
    fig.tight_layout()
    fig.savefig(path, metadata={"CreationDate": None})
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--analysis", type=Path, required=True, help="folder with results.json from firstfault.analyze")
    ap.add_argument("--out", type=Path, default=Path("runs/report/figures"))
    a = ap.parse_args(argv)
    res = json.loads((a.analysis / "results.json").read_text(encoding="utf-8"))
    a.out.mkdir(parents=True, exist_ok=True)
    accuracy_figure(res, a.out / "accuracy.pdf")
    analysis_figure(res, a.out / "analysis.pdf")
    landscape_figure(a.out / "landscape.pdf")
    print(f"Wrote accuracy.pdf, analysis.pdf and landscape.pdf to {a.out}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
