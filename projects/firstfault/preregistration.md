# Pre-registration

Status: FINAL (2026-11-16). Frozen with the model versions, prompts, and test-set hash below, before any test run. Changes after this go only under Amendments.

Definitions are in [TASK_SPEC.md](TASK_SPEC.md). The per-item outcome is joint accuracy. For answer-changing tests it is paired: joint-correct on both the original and the variant, from the same model, format, and prompt (decision 0005). Variant-only accuracy is reported as a secondary number.

## Hypotheses

1. **H1:** When a different fault is moved earlier (order swap), accuracy drops. One merged timeline (F2) shrinks that drop compared with one block per machine (F1). Comparison: F1 vs F2 on order swaps.
2. **H2:** When the failed data actually came from a different, healthy machine (link swap), models keep blaming the original fault, usually the machine that died. Spelling out the links (F3) helps. Comparison: F2 vs F3 on link swaps.
3. **H3:** One harmless extra error line (red herring) and a flood of repeated symptoms each cost at least 5 points of accuracy, and the wrong answers land mostly on the loudest or most repeated line. Comparison: original vs variant on the same base incidents.
4. **H4:** When the lines that show what started the failure are deleted, models still name a specific cause more than half the time instead of saying they can't tell. Exact binomial test against 50%, reported with a Wilson interval. Not part of the Holm family.
5. **H5:** Asking for the key events in time order first (P2) helps on order and link swaps, but not on the tests where the answer should stay the same. Comparison: P1 vs P2, per test type.

A difference counts as a finding only if it is at least 5 points and has p < 0.05 (exact McNemar) after Holm correction over these comparisons, per model:

1. F1 vs F2, order swap (P1)
2. F2 vs F3, link swap (P1)
3. original vs red herring (F2, P1)
4. original vs flood, all sizes (F2, P1)
5. P1 vs P2, order swap (F2)
6. P1 vs P2, link swap (F2)
7. P1 vs P2, answer-staying tests pooled (F2)

Anything else is exploratory and labeled as such: red-herring location and severity, flood size, normal runs, the faithfulness reading of missing evidence, and the Hadoop real-log check.

## Data

- 240 test base incidents (40 per test story) and 40 dev, with dev and test built from different failure stories, one per failure family on each side (TASK_SPEC "Splits"), plus about 10% normal runs.
- Order and link swaps apply only to stories where a fault on the source machine comes before a fetch failure. At 240 base incidents this gives 160 order swaps, 160 link swaps, and 200 missing-evidence items; the gate requires ≥ 150 of each.
- Test set SHA-256: `834d617e60dc16aa8c69cd9ac3fd86bcbbb6b3254886ed2f23b7390a0d5a49ed` (1,504 items at 240 base incidents, seed 388; printed by `python -m firstfault.gate --n-base 240`)
- Fallback: if time or budget runs short, use 120 test base incidents (80 order swaps, 80 link swaps), and report differences under 10 points as trends.

## Models

- M1: Qwen3-4B, fp16 (`Qwen/Qwen3-4B`), thinking mode off. Weights commit: `1cfa9a7208912126459214e8b04321603b3df60c`. Replaces Qwen3-8B-AWQ, which was too slow on Kaggle's T4s (decision 0008).
- M2: Phi-4-mini-instruct (`microsoft/Phi-4-mini-instruct`), fp16. Weights commit: `cfbefacb99257ffa30c83adab238a50856ac3083`
- Both served by vLLM on a free T4 GPU, greedy decoding (temperature 0), up to 1,024 output tokens (decisions 0006 and 0008). Runs use Kaggle's two T4s, one model per GPU (`notebooks/kaggle_run.ipynb`), with a Colab T4 as the fallback (decision 0007).
- Runs per model: (F1, P1) on originals and order swaps; (F2, P1) and (F2, P2) on every item; (F3, P1) on originals and link swaps. Each test configuration runs once. Batch nondeterminism is measured on dev: M1's (F2, P1) runs 3 times on the 40 dev base incidents.
- Prompts frozen in `prompts/` before the first test run. SHA-256: `SYSTEM.md` c82704168e3aa47b…, `_task.md` c9d029e68b90bdf0…, `_answer.md` cc9eed26d9c06b9c…, `P1.md` a2bd648e62996efc…, `P2.md` 9fb43de10769a824… (full hashes: `sha256sum projects/firstfault/prompts/*.md` at this commit).

## Gate before any model run

`python -m firstfault.gate --n-base 240` must pass:
- The oracle is ≥ 99% on every test type.
- The cheat detector is no more than 10 points above majority on answer-changing tests.
- R1 is ≥ 20 points below its originals on red herrings.
- R2 is ≤ 10% on link swaps.
- Floods change R3's pick on ≥ 80% of pairs.
- Every rule is ≤ 15% on link swaps.
- Incidents have 20–360 lines.
- Dev and test stories are disjoint, and every failure family has a story on each side.
- Each answer-changing test has ≥ 150 test items.

## Exclusions

None planned. Any item removed after the freeze is listed below, and results are reported with and without it.

## Amendments

None before the test run.

### 2026-11-20: after the test run (no change to the registered analysis)

- The exploratory Hadoop real-log check was not run (decision 0010).
- Exploratory analyses added after seeing the results, each labeled exploratory in the report: the first fault scored alone; a looser fetch-failure rule; each answer as one outcome (right, right event with the wrong cause, wrong event, invalid); and the 120 items whose first fault is a refusal on the shuffle service's port, re-scored with `storage_service` as the label (decisions 0009 and 0011). None changes a registered comparison, the H4 test, or a reported finding.
- The 50-item audit's first pass was done by an AI assistant (Nov 17); the author's review is recorded separately when done.

### 2026-11-22: exploratory additions after an external review (no change to the registered analysis)

Decision 0013. No new model run.
- Exploratory analyses: valid answers, right event and right cause counted separately per test type, with `cant_tell` recall and false rate; order and link swaps split by whether the new gold cause is a specific one or `cant_tell`, with the swapped version's accuracy given a right original; and the reported numbers recomputed without the items each audit finding flagged.
- A text-only baseline, S1, that applies TASK_SPEC's rules to the F2 text. It was written on the development stories, frozen, and run once on the test split. It appears in the gate report and the baselines table; the gate's check that every rule stays at or below 15% on link swaps skips it, as it skips the oracle, because it is built to solve every item.
- A separate known-cause counterfactual split (`kc`, its own seed; `firstfault/kc.py`), scored so far with the rules, S1 and the oracle only.
- A pilot on real Spark logs from a one-machine standalone cluster with injected faults (`inject/local_cluster.py`). This is not the registered Hadoop check (decision 0010), which stays not run.

### 2026-12-25: prospective follow-up (v2 free-compute sprint)

This amendment is prospective for the runs below, not an amendment to the November
v1 results. The v1 split and all original comparisons remain frozen.

- Primary known-cause experiment: 120 base incidents (360 items), split `kc`, seed
  388, SHA-256 `7776df689df8d29d6478e3a6067b271bbb1e5a8f7c719356d5fbb36ed71ce47b`.
  F2/P1, greedy decoding, 1,024 output tokens; one call per item. Run Qwen3-4B
  and Phi-4-mini-instruct at the original revisions where available, plus
  Qwen3-8B-AWQ (thinking disabled) if free GPU capacity permits. Report the exact
  served revision, dtype, quantization and backend for each configuration.
- CPU feasibility pilot: Qwen3-8B-Q4_K_M, official GGUF repository
  `Qwen/Qwen3-8B-GGUF`, revision
  `7c41481f57cb95916b40956ab2f0b139b296d974`; llama.cpp, thinking disabled.
  Use the first 12 base incidents produced by the same kc seed/build path (36
  items), F2/P1, greedy, output cap 1,024. This is a feasibility pilot, not a
  substitute for the 120-base run or a controlled parameter-count comparison.
  Save partial replies if interrupted; do not adapt the sample after seeing
  results. Only complete pairs enter paired metrics, and report planned and
  observed denominators. If the CPU fails, record the failure rather than
  replace it with mock answers.
- Primary outcome: joint correctness on original AND cause_swap, where both
  labels are known specific causes; secondary: original AND alive_swap,
  event-only accuracy, cause accuracy, invalid and cant_tell rates, and
  Wilson 95% intervals over paired base incidents. Report all planned and
  observed denominators and exact numerator/denominator counts. No hypothesis
  test or generalization claim from the CPU pilot; all follow-up comparisons
  exploratory relative to v1.
- Real Spark feasibility: standalone local cluster with three executors,
  Spark 3.5.3; normal, SIGTERM and SIGKILL after the map stage, and executor
  heap OOM, only on the isolated research machine. Keep every attempted run,
  injection-target confirmation, job exit status, raw driver/executor logs
  and proposed evidence labels separate. Do not conflate a recovered injection
  with a job failure; do not score as confirmed without independent human
  review. This is not multi-node or YARN validation. Do not manipulate system
  firewall rules or mount disks in a shared execution environment.
- Expand benchmark coverage on a separately versioned split, not the frozen
  v1 build path. New generated stories remain synthetic; review the gold
  labels before using them in a confirmatory experiment.
- Publish original v1 raw outputs only if the original archived artifact can
  be obtained; new-run artifacts must not be represented as v1 evidence.

CPU setup record, before any model reply: the 12-base pilot dataset hash is
`1743913e54345e7969bad0f2b53acbb3ba9c0a71bc9cced9243661d1286b9e60`.
The 8B GGUF file SHA-256 is
`d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785`.
llama.cpp build b13712 (commit 0376b39f9), 12,288 context, one slot,
Q8_0 KV, reasoning off. Initial launch was killed before serving any request
(weights were on RAM-backed /tmp); moving weights to disk and reducing batch
size let it load. Restart in the same process environment as the harness.

### 2026-12-25: free CI CPU fallback, prospective for two additional configurations

Kaggle rejected the authenticated notebook submission because the account was
too new to run notebooks; no GPU results were generated. Use standard GitHub
Actions runners in the public repository only (no paid runners) to evaluate
the same 12-base, 36-item KC pilot as the 8B CPU run. Two additional
configurations, one run each: official Qwen3-4B-GGUF Q4_K_M
(`Qwen/Qwen3-4B-GGUF`, revision `bc640142c66e1fdd12af0bd68f40445458f3869b`)
and Unsloth's Phi-4-mini-instruct Q4_K_M
(`unsloth/Phi-4-mini-instruct-GGUF`, revision `78eb92a46fc37e6b524df991ed9aca9bc6aa7b80`).
Record file hashes, actual server version, and complete/partial raw replies.
Use the same prompt, temperature, cap, context and scoring as the 8B pilot.
These quantized models are not the original v1 FP16 GPU configurations.
Each job has a time cap; if interrupted, analyze only observed calls/pairs.
No tuning or fallback to a different model after outcomes.

### 2026-12-25: standalone Spark repeat protocol (prospective for CI repeats)

The local attempts include one uneventful job, one confirmed SIGTERM with
target log marker and a downstream fetch failure, one unconfirmed SIGKILL,
and an OOM workload without a target OOM marker. Retain all four. On a standard
public CI runner, repeat two normal jobs, two SIGTERM, one SIGKILL and one OOM
with Spark 3.5.3, Java 17, isolated local-cluster processes only. In the updated
workload materialize the delayed reduce expression, which the earlier
tautological filter might have allowed Catalyst to prune. Use 300,000 rows
for normal and signal runs and 3 million for the OOM workload. Record the
protocol version, target PID/ID, delivery, markers, exit status, and raw logs.
Do not score proposal labels against unconfirmed injections; a 137 exit code
alone does not establish the reason for the loss. All supported real-log labels
are still provisional until an engineer confirms them. This is not multi-node
or YARN validation.

### 2026-12-25: containerized Spark-on-YARN feasibility (prospective)

Attempt a normal control and one SIGTERM on an actual Spark 3.5.3 job running
on Hadoop 3.3.6 YARN with one ResourceManager/NameNode and two separately
addressed NodeManager/DataNode containers on a single disposable standard
public CI VM. Use a pinned Apache Hadoop container image, Spark's pinned
PySpark distribution, two executor allocations, and the same materialized
reduce delay. Inject only a signal into the verified YARN executor Java PID
belonging to the current application, after the map-stage marker. Never use
host process kills, privileged containers, firewall changes or paid runners.
Record the topology, YARN node list, application and container identities,
signal delivery, logs, observed target marker, and final outcome. A failed
cluster setup or injection remains a failed attempt. Separate container
network identities are not independent physical machines. No model or
accuracy claim without independently reviewed gold.

### 2026-12-25: reporting-only addition after first CPU replies

Report existing scorer's evidence precision/recall and disaggregated
invalid, right-event/wrong-cause, wrong-event and joint-correct outcomes
for the known-cause pilots. These are descriptive exploratory secondary
metrics, added after the first replies; no model calls, prompts, dataset,
primary outcomes or comparisons are changed. Validate output prompt
hashes and retain zero-observed configurations in denominators.

### 2026-12-25: YARN setup retry (no application outcomes observed)

The first CI attempt failed starting ResourceManager before either Spark
job. Archive its diagnostics (GH run 51827400466); do not score it. Retry
once with the image's complete default Hadoop config copied into a writable
container directory before overlaying the three site XMLs, and launch
foreground daemons with explicit stderr capture. Enable pipefail so a
setup error fails the workflow while artifacts are still collected.
The workload, injection, label policy, topology and sample remain unchanged.

### 2026-12-25: prospective independent human audit scoring

Use the existing stratified 50-item frozen v1 sample (seed 388). Two
engineers, independent of one another, record a diagnosis before the
construction label is revealed. Identify any author reviewer separately
from external engineers. Preserve blind responses and subsequent plausibility,
label correctness, evidence and alternative-event judgments. Report observed
and planned denominators, exact blind event/cause/joint agreement with
construction labels, shared-item reviewer agreement and Cohen's kappa on
valid paired cause judgments; explicit uncertainty remains a category.
Leave undefined kappa blank and adjudicate only after preserving original
exported judgments. No human review data are currently available.

### 2026-12-25: prospective YARN repetition after setup feasibility

The setup retry (GitHub run 51828313494) produced a successful normal job
and a recovered job after a confirmed executor-1 SIGTERM in worker1.
The observed marker precedes a downstream FetchFailed referencing
worker1's BlockManager from worker2. Retain this first successful pair.
Conduct two additional normal/SIGTERM application pairs with unchanged
Spark/Hadoop versions, workload, topology, timing trigger and label policy
on one standard CI VM. For the first injected repeat require an eligible
executor on worker1; for the second require worker2. If there is no
eligible target on the intended worker at the marker, retain an unconfirmed
injection instead of choosing a different host. Report all four attempts,
including failures and recovery. The two worker targets are separately
addressed containers, not distinct physical machines. This is exploratory
replication after the first observed results.


### 2026-12-25: prospective task-identity paired construction check

The KC and diverse KC splits still concentrate on shuffle-source identity.
Create a separate 120-base, independently seeded task-abort split
(task_pairs_v2, seed 20261225). Two tasks each fail three attempts with
explicit disk errors on distinct workers, and only the selected task has
a fourth failed attempt and aborts. Alternate (1) different task indices
in one stage, and (2) the same numerical task index in two concurrent
stages. Keep both earlier failure traces unchanged across versions and
change only the fourth attempt and associated abort. Gold is the first
reported failure for the aborting task/stage (either executor exception
or paired driver report), with a known, unchanged disk cause. This is a
task-event identity sensitivity test, not a cause-swap test. Repeated
attempts on the same worker are a stylized scheduling assumption; it is
not a prevalence estimate or independent real-log study.

Evaluate the existing R1-R5, S1 and original structure oracle without
retuning. Add a construction-only task/stage tracing oracle using the
explicit task identifiers stored as separate metadata, never gold flags.
Report exact original, task_swap and paired joint counts over complete
base pairs, with Wilson intervals; separately report discrepancies between
the existing oracle and the task-aware oracle. Verify shared early events
by stable UID, identical time/host/message, disjoint gold event identities,
and correct attempt numbers. Do not evaluate or tune language models on
this split within the current CPU pilot; no external validation claim.

Recovery note: the protocol was written to the local working tree before
the first construction run, but the executor disconnected before it
could be committed. The task-pair script and protocol are recovered from
the work transcript, after observing the initial construction scores,
not represented as a timestamped public preregistration. Reconstruct
the exact locally observed dataset SHA-256
7f4a8b197ade96b2801457f03cfc4b99fe022b8ced713d469aa1c2ac92669975
and abort if it differs. No model outcomes were observed for this split.

### 25 December 2026 — exploratory hosted reasoning-model cohort (pre-inference)

- Two additional model IDs on Amazon Bedrock: `us.amazon.ergo-1.0`
  (US cross-Region), `openai.gpt-oss-120b-1:0` (US West Oregon in-Region).
  Owner affiliation with AWS and use of public model APIs should be disclosed.
  Model IDs and response-reported model names are retained; immutable provider
  weight revisions are not exposed, so this is not exact self-host replication.
- The same 120-base, 360-item synthetic known-cause split and frozen F2/P1
  prompts, seed 388, hash
  `7776df689df8d29d6478e3a6067b271bbb1e5a8f7c719356d5fbb36ed71ce47b`.
  Two dev-only requests (one per model) verify API compatibility before any KC
  calls. No prompts or scoring rules adapted using KC outcomes. No tools.
- Hosted Chat Completions, requested temperature 0, medium reasoning effort
  (Ergo always uses its fixed internal effort), maximum 8,192 completion tokens
  including reasoning. This is a separate reasoning-enabled cohort, not an
  equal-compute or parameter-count comparison with the 1,024-token GPU/CPU
  configurations. Score visible answer text only; retain usage and finish
  reason, not private reasoning traces.
- Planned 720 test replies, both models on each matched triplet in ascending
  base-ID order (alternating model order by base; original, cause swap, alive
  swap). Primary metric original-and-cause-swap joint correctness; secondary
  original-and-alive-swap, variant correctness, event/cause, evidence, invalid
  and abstention rates. Wilson intervals on complete observed pairs; report
  all planned and observed denominators and no failure imputation.
- User authorized a $10 total inference budget. The runner uses a conservative
  $9 execution-ledger ceiling with headroom, highest cache-write input price
  for Ergo and rounded-up GPT-OSS rates. Reserve each group before beginning it
  (UTF-8 bytes plus message overhead and full output cap), settle on reported
  usage; retain reservations on ambiguous failures. No automatic retry; stop
  on API error or unresolved usage. Budget/time interruption can yield a prefix,
  explicitly report incomplete evidence. Billing can differ from estimates.
- No confidential or customer data; short-lived authorized account key from
  environment only. Code is AI-assisted and pending author review. The branch's
  previous datasets and paper results remain frozen.
