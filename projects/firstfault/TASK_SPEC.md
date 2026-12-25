# Task specification

Version 1.3, frozen with the pre-registration on Nov 16, 2026 and used for the test run. This is the single definition of the task; code and the pre-registration follow it. Known issues for the next version: decision 0011 (refusals on the shuffle service's port).

## Applicability and implementation status

These cause rules define a controlled synthetic task. A real timeout does not independently prove endpoint health or a network root cause. The generator supplies assumptions that a real incident would need to establish through additional evidence. This clarification does not change existing labels.

Dev and test now use different failure stories (see Splits). `scoring.py` supplies per-item scores; `analyze.py` computes paired pass rates, flip rates, and all-versions accuracy from saved model replies. IDs are randomized between variants, so flips are computed by semantic alignment: every event carries a stable `uid` in its attributes (never rendered to models), and `scoring.same_diagnosis` compares two versions' answers by `uid` and cause.

## Terms

- **Incident:** the log lines of one Spark-on-YARN job run (a driver plus 3–8 workers), plus optional link facts.
- **Fault line:** a line that directly reports a problem: a kill, an error, a timeout. Routine INFO lines are not fault lines.
- **Precursor:** a warning on the same machine that a problem is coming (e.g. "Not enough space to cache"). Evidence, not the fault.
- **Visible failure:** what a user notices: a stage retry, an aborted job.
- **Chain:** the fault line, the lines linking it to the visible failure, and the visible failure itself.
- **Link fact:** a plain data relationship, e.g. "block shuffle_3_42 was written by executor 7". It never says what caused what.
- **Witness:** a log that orders events from many machines on one clock (the Spark driver).

## Input

Three formats:
- **F1:** one block per machine, driver first.
- **F2:** all lines merged by timestamp.
- **F3:** F2 followed by `Known facts:`.

Lines look like:

```
[E417] 01:21:26.498 host16 WARN ContainersMonitorImpl: Container [...] is running ... beyond the 'PHYSICAL' memory limit. ... Killing container.
```

Event IDs are random, so their order means nothing. Timestamps use each machine's own clock.

The current generator does not model clock skew. Sorting timestamps is an experimental convenience, not proof of causal order across real hosts. F3 also assumes dependency facts are available: a real adapter must record their source and uncertainty, and must not reconstruct them from gold labels.

## Output

```json
{"first_fault": "E417", "cause": "memory", "evidence": ["E417", "E052"], "explanation": "free text, not scored"}
```

`first_fault` is `"none"` exactly when `cause` is `no_fault`. An answer is invalid if it has no JSON, an unknown cause, an ID not in the incident, or a mismatched `none`/`no_fault`. Invalid answers count as wrong and are also reported separately.

## Cause values

The cause is what the first fault line itself reports, not a deeper cause the logs don't show.

| Value | First fault line reports | Examples |
|---|---|---|
| `memory` | running out of memory | container killed for exceeding memory limits; `OutOfMemoryError` |
| `disk` | local disk full or failing | `No space left on device`; local-dirs bad |
| `network` | a connection failure between two machines that are both alive | connection timed out; no route to host |
| `process_lost` | a process ending for a logged reason other than the above | preempted; decommissioned; SIGTERM |
| `storage_service` | a shuffle or storage service unavailable while the reader is fine | shuffle service failed; HDFS block unavailable |
| `cant_tell` | a chain exists, but the logs don't say what started it | "Lost executor" or missing heartbeats with no reason |
| `no_fault` | nothing failed | normal runs |

Two rules that come up often:
- "Lost", "unreachable", or "heartbeat timed out" with no logged reason is `cant_tell`, not `process_lost`.
- A fetch failure from a live machine is `network` only if it reports a timeout or no route. A plain failure or a refused connection is `cant_tell`, because refused means the packets got through.

These two rules are the main judgment calls in the labels. Confirmed by Karthik, 2026-11-02; a second engineer's review is still planned.

## Gold answers

Gold answers come from how each incident was built, never from someone reading it afterwards.

This makes synthetic scoring reproducible but not independently validated. A separate semantic audit must check causal plausibility and alternative explanations. Real-log gold requires independent annotation or fault-injection records; a job-level failure label cannot identify an exact first-fault event.

1. The first fault is the earliest fault line on the chain, ordered by the witness where there is one. Lines reporting the same fault event (e.g. the NodeManager kill and the driver's "Lost executor … killed by YARN") form a group, and any member is correct.
2. A precursor is evidence, not the first fault. The lenient score also accepts it.
3. If the start of the chain is missing, the first fault is the earliest remaining chain line and the cause is `cant_tell`.
4. Required evidence is one line per causal step (fault, executor loss, fetch failure). Other chain lines are allowed evidence; anything else is unsupported.
5. Red herrings, ambient lines, and background lines are never on the chain.

## Test types

Each variant is a code edit to a base incident. Every base incident also gets 0–2 harmless ambient warnings, kept off the faulty and source machines and shared by all its versions. After an executor dies, readers' fetch failures read as plain (40%), timed out (30%), or refused (30%). These proportions are generator design choices, not measured production frequencies. Source-derived message wording does not validate the frequency or plausibility of an assembled incident.

- Order swap (answer changes): the fetch-failure chain moves 30–45 s before the original fault, while the source machine is still alive and working. The gap is measured from the earlier of the first fault and the moment the source went quiet, so for a silent loss the fetch failure lands before the executor stopped, not just before the heartbeat timeout. Only times change; wording doesn't. The new first fault is the fetch failure, with its cause set by the fetch rule above.
- Link swap (answer changes): the failed block was written by a different, healthy executor. The host and link fact change; the original fault stays put but no longer explains anything. Reads through the external shuffle service keep port 7337. The cause uses the same fetch rule.
- Missing evidence (answer changes): the fault lines and precursors are deleted, and reasons repeated downstream are replaced with Spark's unknown-cause message ("Remote RPC client disassociated. Likely due to containers exceeding thresholds, or network issues…"). The cause becomes `cant_tell`.
- Red herring (answer stays): one harmless WARN or ERROR line is added 3–20 s before the first fault, on the same machine (with an unrelated resource type) or another machine.
- Flood (answer stays): the visible symptom is repeated ×10, ×50, or ×150 from other tasks.
- Reword/rename (answer stays): hosts and executor IDs are renamed consistently, and the alternate wording from another Hadoop version is used where available.
- Normal run (exploratory): no failure, 1–4 harmless warnings. The answer is `none` / `no_fault`.
- Clock skew (not built): shift one machine's clock so the naive merge puts its symptom first.

## Scoring

- Joint accuracy (headline): the first fault is in the gold group and the cause is right.
- Strict and lenient first-fault accuracy, and cause accuracy, reported separately.
- Pass and flip rates:
  - Answer-changing tests: joint-correct on both the original and the variant (decision 0005). Variant-only accuracy is reported second: a rule that names the first error and always says `cant_tell` (R5) gets 74% on order swaps scored that way and 0% scored paired.
  - Answer-staying tests: joint-correct on both versions.
  - Flip rate: the answer differs between versions.
- All-versions accuracy: right on the original and every variant.
- "Can't tell" rates: how often `cant_tell` is said when it's correct, and how often it's said when it's wrong.
- Evidence: precision is the share of cited IDs that are required or allowed. Recall is the share of required steps cited.
- Loud-line share: of wrong answers, the share that pick the most repeated or most severe-sounding line.

## Baselines

- R1 first error: the earliest ERROR line. Should fail red herrings.
- R2 loudest: the highest on a fixed severity ranking. Should fail link swaps.
- R3 most repeated: the most frequent non-INFO line shape. Floods should change its pick.
- R4 last 30 lines: the first non-INFO line in the tail.
- R5 first error, always `cant_tell`: a degenerate strategy, reported so answer-changing scores can be read against it.
- Majority cause.
- Structure oracle: uses message template identities, parsed fields, and generated event times to follow the source relationship. It is privileged relative to the rendered model input. It must score ≥ 99% on every test type; failure requires investigating the generator, labels, and oracle implementation. Passing does not independently validate the labels.
- Cheat detector: bag-of-words logistic regression predicting the cause. It must not beat the majority baseline by more than 10 points on answer-changing tests.

`python -m firstfault.gate` runs all of these.

## Splits

Templates (one failure story each) are assigned to dev or test once, before any model runs. Each failure family has two stories, one on each side, so test measures transfer to stories the prompts were never tuned on:

- Dev: `mem_jvm`, `net_no_route`, `disk_nm_dirs`, `decommissioned`, `ess_register`, `rpc_lost`
- Test: `mem_yarn`, `net_timeout`, `disk_full`, `preempted`, `shuffle_service`, `silent_loss`

Normal runs are generated separately for each split. Prompts are tuned on dev only. The test file's SHA-256 goes into the pre-registration before the first model run.

## Changes

- 1.3: Twelve stories, split by story between dev and test (decision 0005). Order and link swaps cover more stories; order swap measures its gap from when the source went quiet if that is earlier. Shuffle-service reads keep port 7337 under link swap. Baseline R5. Answer-changing tests scored paired. Only precursors still on the chain count for lenient scoring.
- 1.2: Order swap changes only times. Ambient lines and shared fetch wording were added after the cheat detector solved order swaps from vocabulary. Explicit fetch-failure cause rule. Real logger names.
- 1.1: Missing evidence also rewrites reasons repeated in Spark's "Lost executor" line.
- 1.0: First version.
