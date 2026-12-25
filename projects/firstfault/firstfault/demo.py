"""A local, synthetic walkthrough; no model, API key, or downloads required."""

import argparse
import json
from pathlib import Path

from . import baselines as B
from . import generator as G
from .formats import f3_timeline_links
from .scoring import score


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="runs/demo")
    ap.add_argument("--seed", type=int, default=388)
    args = ap.parse_args(argv)
    # Dev stories only. Select a base incident with both a link swap and a red herring.
    items = G.build(G.DEV_TEMPLATES, len(G.DEV_TEMPLATES), args.seed, "dev")
    groups = {}
    for inc in items:
        groups.setdefault(inc.meta["base_id"], {})[inc.meta["variant"]] = inc
    versions = next(v for v in groups.values() if {"original", "link_swap", "red_herring"} <= v.keys())
    dest = Path(args.out)
    dest.mkdir(parents=True, exist_ok=True)
    sections = ["# FirstFault walkthrough (synthetic, dev split)", "",
                "Follow the failed data dependency back to its source. A loud unrelated error can be a distraction.",
                "The oracle below has privileged structured fields; it is a sanity check, not an LLM."]
    for variant in ("original", "link_swap", "red_herring"):
        inc = versions[variant]
        (dest / f"{variant}.txt").write_text(f3_timeline_links(inc) + "\n", encoding="utf-8")
        sections += ["", f"## {variant}", "",
                     "Expected: " + ("follow the changed dependency; revise the diagnosis." if variant == "link_swap"
                                     else "keep the original diagnosis despite the distraction." if variant == "red_herring"
                                     else "identify the source fault and its cause."),
                     "", f"Full input: `{variant}.txt`", "", "Gold labels:", "```json",
                     json.dumps(inc.meta["gold"], indent=2), "```", "",
                     "| Method | First fault | Cause | Joint correct |", "|---|---|---|---|"]
        answers = [("First error", B.r1_first_error(inc)), ("Loudest", B.r2_loudest(inc)),
                   ("Structure oracle", B.oracle(inc, {e.event_id: e.attrs["v"] for e in inc.events}))]
        for name, ans in answers:
            sections.append(f"| {name} | {ans.first_fault} | {ans.cause} | {score(ans, inc)['joint']} |")
    (dest / "walkthrough.md").write_text("\n".join(sections) + "\n", encoding="utf-8")
    print(f"Wrote {dest / 'walkthrough.md'} and three log inputs. No model was called.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
