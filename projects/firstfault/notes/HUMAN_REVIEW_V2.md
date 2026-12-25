# Independent human label review

**Prospective protocol, 25 December 2026.** The 50-item v1 sample was
selected previously by the registered stratified procedure (seed 388).
Its offline review form records an independent guess before revealing the
generated answer. Neither a generated label nor an AI review counts as
human judgment.

1. Recruit two independently working engineers familiar with Spark/YARN.
   Include the author as a reviewer only if clearly identified as such;
   do not count the author as an independent external expert. Use unique
   pseudonyms and separate browser profiles/devices.
2. Give each engineer the same offline HTML and cause definitions, but do
   not discuss individual items or show aggregate results. The form is
   workflow-blinded, not cryptographically secure; do not inspect its source
   or revisit the generated label before recording the independent diagnosis.
3. For every item, commit a first fault and cause, or mark uncertainty.
   Include evidence IDs and optional reason. Reveal the generated label,
   then separately judge plausibility, defensibility of first fault,
   cause correctness, evidence coverage, and alternative defensible events.
4. Export each engineer's JSON independently. Preserve all rows, including
   uncertainty and negative findings; no changes to the frozen v1
   benchmark. Reviewers should confirm that their own export is accurate.
5. Analyze against the exact frozen test hash; report counts over observed
   and planned items, blind joint/event/cause match against the construction
   labels, judgments, and pairwise exact agreement. Compute Cohen's kappa
   over shared valid cause judgments (including explicit unsure); leave
   undefined kappa blank. A match is not external gold accuracy.
6. Adjudicate disagreements after preserving both blind judgments. Record
   alternative defensible causes, and propose any v2 label policy changes
   separately rather than rewriting this sample post hoc.

From the repository root:

```bash
python scripts/build_blind_audit.py runs/firstfault-blind-audit.html
python scripts/analyze_blind_audit.py --incidents runs/research-v2/gate/incidents.jsonl \
  --reviews reviewer-A.json reviewer-B.json --out runs/research-v2/human-review/summary.json
```

No human judgments have been received at writing. Do not report a reviewer
agreement or label validity percentage until there are actual exports. A
separate review of real Spark traces must consider injection delivery,
target identity, causal chronology and whether an event occurred during
failure or routine job shutdown. These are two different validation tasks.
