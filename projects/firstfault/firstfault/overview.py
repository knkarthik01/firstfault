"""Draw the README figure: one generated incident, one lane per log, the lines that matter labeled.

    python -m firstfault.overview --out docs/figures/overview.svg

Everything drawn comes from `generator.build(["mem_yarn"], 1, 11, "example")`, the
same incident as notes/example_incident.md: times, hosts, and wording.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from . import generator as G

RED, AMBER, SLATE = "#b42318", "#b7791f", "#334155"
INK, MUTED, TICK, LANE, LINK = "#1f2937", "#64748b", "#cbd5e1", "#e2e8f0", "#2563eb"


def example():
    return next(i for i in G.build(["mem_yarn"], 1, 11, "example") if i.meta["variant"] == "original")


def clock(inc, t: float) -> str:
    e = inc.events[0]
    h, m, s = e.attrs["clock"].split(":")
    sec = int(round(int(h) * 3600 + int(m) * 60 + float(s) - e.ts + t))
    return f"{sec // 3600 % 24:02d}:{sec // 60 % 60:02d}:{sec % 60:02d}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="docs/figures/overview.svg")
    args = ap.parse_args(argv)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from .charts import save_svg

    plt.rcParams.update({"font.family": ["Inter", "DejaVu Sans"], "svg.hashsalt": "firstfault"})
    inc = example()
    tl = inc.timeline()
    first = {k: next(e for e in tl if e.template_id == k) for k in
             ("mem.nm_pmem_kill", "sym.lost_executor", "net.connect_timeout", "rec.resubmit_fetch")}
    kill, lost, fetch, resub = first.values()
    exec_id = kill.attrs["v"]["exec"]
    lane = {lost.host: 2, kill.host: 1, fetch.host: 0}          # driver, failing machine, reader
    names = {lost.host: "driver", kill.host: f"{kill.host} · executor {exec_id}",
             fetch.host: f"{fetch.host} · executor {fetch.attrs['v']['exec']}"}
    x0, x1 = kill.ts - 3.2, resub.ts + 3.0

    fig, ax = plt.subplots(figsize=(12, 3.5))
    fig.subplots_adjust(left=0.13, right=0.99, top=0.9, bottom=0.12)
    for host, y in lane.items():
        end = kill.ts if host == kill.host else x1
        ax.plot([x0, end], [y, y], color=LANE, lw=1.3, zorder=0)
    ax.plot([kill.ts, x1], [lane[kill.host]] * 2, color=LANE, lw=1.3, zorder=0, linestyle=(0, (1, 3)))
    # every other log line is a tick: the lines a reader has to look past
    keyed = {e.event_id for e in first.values()}
    for e in tl:
        if e.host in lane and x0 <= e.ts <= x1 and e.event_id not in keyed:
            y = lane[e.host]
            ax.plot([e.ts, e.ts], [y - 0.1, y + 0.1], color=TICK, lw=1.2, zorder=1)

    def dot(e, color, size=90, marker="o"):
        ax.scatter([e.ts], [lane[e.host]], s=size, color=color, marker=marker, zorder=4, linewidths=0)

    def label(x, y, head, sub, color, ha="left"):
        ax.text(x, y, head, fontsize=11.5, fontweight="semibold", color=color, ha=ha, va="center")
        ax.text(x, y - 0.24, sub, fontsize=9.5, color=MUTED, ha=ha, va="center")

    dot(kill, RED, 130)
    dot(lost, RED, 70)
    dot(fetch, AMBER, 100)
    dot(resub, SLATE, 60, "s")
    label(kill.ts - 0.25, lane[kill.host] - 0.3, "Container killed: over its memory limit",
          f"{kill.host} NodeManager · WARN · where it started", RED, ha="right")
    label(lost.ts - 0.05, lane[lost.host] + 0.36, f"Lost executor {exec_id}",
          "driver · ERROR · same event, reported later", RED)
    label(fetch.ts + 0.2, lane[fetch.host] - 0.08, f"Failed to get block(s) from {kill.host}",
          f"{fetch.host} executor · ERROR · the loud one", AMBER)
    label(resub.ts + 0.2, lane[lost.host] - 0.28, "Stage resubmitted", "driver · what the user notices", SLATE)
    ax.annotate("", xy=(kill.ts, lane[kill.host]), xytext=(fetch.ts, lane[fetch.host]), zorder=3,
                arrowprops=dict(arrowstyle="-|>", color=LINK, lw=1.4, linestyle=(0, (3, 2.5)),
                                connectionstyle="arc3,rad=0.3", shrinkA=8, shrinkB=9, mutation_scale=12))
    ax.text((kill.ts + fetch.ts) / 2 + 0.35, 0.62, f"that block was written\nby executor {exec_id}", fontsize=9.5,
            color=LINK, ha="center", va="center", linespacing=1.25,
            bbox=dict(boxstyle="round,pad=0.2", facecolor="white", edgecolor="none"))

    ax.set_xlim(x0, x1)
    ax.set_ylim(-0.65, 2.7)
    ax.set_yticks(list(lane.values()), [names[h] for h in lane], fontsize=10.5, color=MUTED)
    ticks = list(range(int(x0) + 1, int(x1 - 0.5), 2))
    ax.set_xticks(ticks, [clock(inc, t) for t in ticks], fontsize=9, color=MUTED)
    ax.tick_params(length=0, pad=6)
    for side in ax.spines.values():
        side.set_visible(False)

    dest = Path(args.out)
    dest.parent.mkdir(parents=True, exist_ok=True)
    save_svg(fig, dest)
    print(f"Wrote {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
