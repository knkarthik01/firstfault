# Validation: what passes, what remains unproven

The gate checks that a synthetic benchmark behaves as designed before spending money on model runs. Passing it does not establish realism, novelty, or model reliability.

## Reproduce

Run the [quickstart](../../README.md#quickstart) commands from the repository root. The gate exits nonzero if any check fails. Charts re-score the saved answers with the current scorer, rather than copying numbers from Markdown. The manifest identifies the generated test dataset by SHA-256 and records Python and scikit-learn versions. Cheat-detector scores may vary with dependency versions even when the generated dataset hash is unchanged. Charts reject a mismatched dataset, duplicate predictions, missing predictions, or unknown incident IDs. Keep the incident, prediction, and manifest files together.

The optional chart dependency is unnecessary for tests, the demo, and the gate. Use `.[dev,baselines]` if you only need those commands.

## Implemented checks

| Check | Why it matters | What it cannot establish |
|---|---|---|
| Determinism, unique event IDs, valid gold references, bounded incident length | Dataset construction and scoring remain consistent | Realistic incident diversity |
| Order swap preserves the message multiset | Tests temporal sensitivity without changing the words | Every temporal edit is operationally realistic |
| Renames and distractors preserve the intended diagnosis | Makes unwanted sensitivity observable | General robustness beyond the implemented transformations |
| Structure oracle ≥99% on every represented type | Intended labels are recoverable using privileged structure | LLM performance or an independent review of the gold rules |
| Bag-of-words cause accuracy ≤ majority +10 points on answer-changing types | Detects some vocabulary shortcuts | Absence of other shortcuts; the majority class is strong here |
| First-error rule loses ≥20 points on red herrings | The distractor actually challenges the intended heuristic | Models will follow that heuristic |
| Loudest rule ≤10%, every rule ≤15% on link swaps | Dependency edits defeat the chosen simple rules | All competing approaches fail |
| Flood changes the repetition rule's pick on ≥80% of pairs | Repetition is a meaningful intervention | A corresponding model accuracy drop |
| Dev and test stories are disjoint; every family has a story on each side | Test measures transfer to stories the prompts never saw | Transfer to real incidents, or to stories unlike these twelve |
| ≥150 test items per answer-changing type (at `--n-base 240`) | Enough pairs for the planned McNemar comparisons | Independence: variants share base incidents |

Joint accuracy means correct first fault AND cause. It does not require correct evidence citations; evidence precision and recall are separate scores. The heatmap plots joint accuracy for rules and oracle, not cause-only cheat-detector accuracy.

Read answer-changing scores against R5, which names the earliest ERROR line and always says `cant_tell`. It scores 74% on order swaps when only the variant is scored, because most moved fetch failures are plain or refused and so are `cant_tell`. Scored paired (correct on the original too) it scores 0%. The gate report includes both views; paired scoring is the main outcome (decision 0005). The same imbalance makes the cheat-detector check weak: the majority cause on dev is `cant_tell`, so "no better than majority" allows 74% cause accuracy on order and link swaps.

## Split: held out by story, but thinly

Dev and test use different failure stories: twelve templates, two per failure family, one on each side (TASK_SPEC "Splits", decision 0005). Each family's test result therefore rests on a single story. Report results per story as well as pooled, and do not read a family-level difference as a property of the family rather than of its one test story. Increasing `--n-base` adds samples of the same stories, not new failure patterns.

Holding out stories already changes the gate: the bag-of-words cheat detector, trained on dev, got 88% cause accuracy on test originals when dev and test shared stories, and gets 38% now (majority 17%). Word overlap between stories had been doing most of its work.

## Before reporting model findings

Use the [operational evaluation protocol](OPERATIONS.md#6-validate-transfer-in-stages) for transfer experiments. Separate injected cause, observable evidence, and final job outcome: an injection can be recovered or absent from retained logs. Do not pool Hadoop job-level cause scores with synthetic event-level joint accuracy.

The current Hadoop parser uses naive local-time conversion, infers host identity from the first matching name, appends unrecognized lines to the prior record, and optionally truncates by earliest records. Audit timezone assumptions, source identity, parse coverage, and whether the causal window survived extraction. Synthetic parser unit tests do not measure these errors on real files.

- Audit 50 items, including ambiguous gold labels and causal plausibility; seek a second engineer's review.
- Run the Hadoop notebook and investigate the source-label limitations recorded in LOG.md. Parser tests on synthetic lines do not validate a real-log diagnosis task.
- The v1 model runs were completed in November 2026; see the paper and pre-registration. Freeze any new protocol before running models on its held-out split; keep mock predictions separate from model evidence.
- Save raw model outputs and predictions; report invalid answers, evidence scores, uncertainty, paired effects, and intervals that account for shared base incidents.

## If a check fails

Read the `FAIL` line in `runs/gate/report.md`. Confirm the same interpreter and installed extras are used, then reproduce with the documented seed and base count. Inspect the affected dev examples and implementation before changing a rule. Record a design change in LOG.md; follow the amendment policy once the pre-registration is frozen. Do not search test seeds or adjust thresholds simply to get a passing report.

Generated logs and prediction files belong under ignored `runs/` or `data/`; commit only code, documentation, and derived charts. The SVGs can be regenerated from a local run, and their footer records the seed and dataset hash prefix.

## Audit-corrected construction pilot

`python -m firstfault.audit_v2 --out runs/audit-v2` rebuilds a separately seeded
synthetic split with corrections to audited timeout, distractor, flood and
external shuffle service issues. The service-port label rule requires F3's
explicit service-port fact; frozen F2/P1 v1 prompts are unchanged. The adapted
oracle is a construction check, not human validation. These are still the
original six test story families, not new independently sampled failure
families. Do not pool its results with v1.

## Diverse known-cause construction pilot

`python -m firstfault.kc_diverse --out runs/kc-diverse` builds a separately
seeded set of matched triplets combining two memory mechanisms (YARN
container kill and JVM heap OOM) with three process-loss mechanisms
(preemption, decommission without migration, and SIGTERM). The original
YARN/preemption composition acts as a reference; the other combinations
add synthetic compositional variation, not independent real incidents.
The known-cause alternatives retarget the failed fetch to a second lost
executor or to a live host with an immediate no-route error. The construction
check reports metrics by composition and does not change the v1 or kc
builders. This set has not been independently reviewed or evaluated by LLMs.

## Real-log proposal status

`python -m firstfault.spark_logs runs/real-local/* --summary runs/real-summary`
keeps injection delivery, observed target marker and job outcome separate.
A failed injection, a workload without its target marker, or a failed
"normal" run cannot receive an automatically supported gold label. These
records retain their logs, but their baseline comparison fields are null.
A signal on another standalone executor is not a target marker. Even
supported proposed labels are **not human-validated model accuracy**.

## Hadoop parser/context audit

`python -m firstfault.hadoop_audit --root data/raw/loghub/Hadoop --out runs/hadoop-audit`
audits timestamp syntax, source-file host mentions, and retention of
severity markers in a fixed prefix, using the original job-level labels.
It reports aggregate results and the input-tree fingerprint without
redistributing Loghub data. Unknown timestamped records are preserved by
the updated parser instead of appended to earlier messages.
`hadoop.load_job(..., host_policy="container_id")` preserves container-log
identity rather than guessing the physical host from a mentioned hostname.
Legacy first-mention mode remains available for reproducibility only;
neither mode verifies source host or clock alignment. The label quality
discussion and lack of causal-event annotations prohibit interpreting a
job-level cause match as first-fault accuracy.

## Human-review packet

`python scripts/build_blind_audit.py /path/to/firstfault-blind-audit.html`
produces the same 50-item frozen test audit as the existing packet but
requires an independent first-fault and cause judgment before revealing the
generated label. Exported reviews use the existing A01--A50 item IDs, plus
the blinded diagnosis and dataset hash. It is offline; no results leave
the browser unless the reviewer exports and shares them.
