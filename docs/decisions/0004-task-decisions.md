# 0004. Task details

2026-11-01. Accepted by Karthik, 2026-11-02.

1. Add baseline R4: the first non-INFO line in the last 30 lines, i.e. what `tail` shows. It's free and adds no planned comparisons.
2. Add normal runs (~10% of base incidents) where nothing failed; the answer is `none` / `no_fault`. Otherwise every item has a fault and a model can learn to always name one. Exploratory only; no variants.
3. Lines that report the same fault event (e.g. the NodeManager kill and the driver's "Lost executor … killed by YARN") form a group, and any one of them is correct.
4. `process_lost` needs a logged reason. "Lost" or "heartbeat timed out" alone is `cant_tell`.
5. Red-herring factors are location × severity. A herring on a related resource could pass for a real cause.
