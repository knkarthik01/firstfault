"""How big is each input format, and how much of a log does a diagnosis actually need?

Construction measurements on the synthetic dev split only (no model calls, no test stories):

- prompt size per input format (F1 per-machine blocks, F2 merged timeline, F3 timeline + link facts),
  in approximate tokens (about 4 characters per token, the same estimate the harness uses);
- the share of log lines that are gold causal or evidence lines (first fault, required and allowed
  evidence), i.e. an upper bound on what a perfect line filter could drop.

Usage, from the repository root:
    python scripts/measure_input_size.py            # 40 dev base incidents, seed 388
    python scripts/measure_input_size.py --n-base 10
"""
from __future__ import annotations

import argparse
import statistics as st
import sys

from firstfault import harness as H
from firstfault.formats import FORMATS


def measure(n_base: int = 40, seed: int = 388, prompt: str = "P1") -> dict:
    items = H.build_items("dev", n_base, seed, None)
    tokens = {f: [H.approx_tokens("\n".join(H.build_prompt(inc, f, prompt))) for inc in items] for f in FORMATS}
    shares, lines = [], []
    for inc in items:
        gold = inc.meta["gold"]
        if gold["cause"] == "no_fault":
            continue
        needed = {e for group in gold["required"] for e in group} | set(gold["allowed"]) | set(gold["first_fault"])
        shares.append(len(needed) / len(inc.events))
        lines.append(len(inc.events))
    return {
        "items": len(items),
        "tokens": {f: {"mean": st.mean(v), "median": st.median(v), "max": max(v), "total": sum(v)}
                   for f, v in tokens.items()},
        "f3_vs_f2": sum(tokens["F3"]) / sum(tokens["F2"]),
        "f1_vs_f2": sum(tokens["F1"]) / sum(tokens["F2"]),
        "fault_items": len(shares),
        "lines_median": st.median(lines),
        "needed_share_median": st.median(shares),
        "needed_share_mean": st.mean(shares),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n-base", type=int, default=40)
    ap.add_argument("--seed", type=int, default=388)
    a = ap.parse_args(argv)
    r = measure(a.n_base, a.seed)
    print(f"dev items (all variants): {r['items']}")
    for f, t in r["tokens"].items():
        print(f"{f}: mean {t['mean']:,.0f}  median {t['median']:,.0f}  max {t['max']:,}  total {t['total']:,} tokens")
    print(f"F3 vs F2: {r['f3_vs_f2']:.3f}x   F1 vs F2: {r['f1_vs_f2']:.3f}x")
    print(f"items with a fault: {r['fault_items']}; median lines per item: {r['lines_median']:.0f}")
    print(f"gold causal/evidence lines as a share of all lines: median {r['needed_share_median']:.1%}, "
          f"mean {r['needed_share_mean']:.1%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
