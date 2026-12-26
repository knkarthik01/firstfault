# Plan

## Question

When a Spark job fails, does a language model find the line that started it, or the line that shouts the loudest? My bet is that models lean on the loud lines. If so, their answers will move when nothing important changed (one harmless extra error, a flood of repeated symptoms, renamed hosts) and stay put when the cause did change (a different fault comes first, the failed data came from another machine, or the lines that show the start are gone).

Why it matters: most of the job failures I have debugged looked worse than they were. One executor dies, and a few minutes later the logs are full of fetch failures from every machine that needed its data. The real problem is almost always upstream of the noise. If a model is going to help with triage, it has to do what a good on-call engineer does: put the events in order, follow the data back to where it came from, and say "can't tell" when the logs don't show the start. A model that chases the loudest line sends people to the wrong machine.

## Design

The practical target is an evidence-supported next investigation after a failed job. The [operational protocol](OPERATIONS.md) specifies incident packets, realistic ambiguity, staged transfer validation, and engineer-facing outcomes. Implemented and run: the generator, scoring, baselines and gate, the model harness, the pre-registered test run, the analysis, the report, and the Hadoop parser. Not yet run: the transfer checks on real logs (decision 0010; the injection kit is in `inject/`).

- **Data:** synthetic incidents from `firstfault.generator`, with wording taken from Spark 3.5.3 and Hadoop 3.3.6 source. The real-log check uses Loghub's Hadoop jobs, which have injected failures (machine down, network disconnect, disk full) labeled per job.
- **Test types:** order swap, link swap, missing evidence (the answer should change); red herring, flood, reword/rename (it shouldn't); plus normal runs where nothing failed. Exact construction is in TASK_SPEC, "Test types".
- **Input formats:** F1, each machine's log as a separate block; F2, one merged timeline; F3, the timeline plus link facts ("block X was written by executor 7").
- **Prompts:** P1, answer directly; P2, list the key events in order first. Both live in `prompts/` and share one task description, which includes the cause rules. P2 is a compared prompt variant, not a proposed method: the study evaluates behavior; it does not propose a reasoning method.
- **Models, as run:** two open-weight models from different families, Qwen3-4B (thinking off) and Phi-4-mini-instruct, in fp16, served by vLLM on Kaggle's free 2× T4 ([decision 0006](../../docs/decisions/0006-open-weight-models.md), [decision 0008](../../docs/decisions/0008-qwen3-4b-and-t4-serving.md): Qwen3-8B AWQ was too slow on a T4); no API spend. `notebooks/kaggle_run.ipynb` runs `firstfault.plan_runner`, which serves each model, runs `firstfault.harness`, and refuses the test split until the pre-registration is FINAL. Greedy decoding; the exact weights commit is in each run's manifest. Results describe small open models, not frontier ones.
- **Size and statistics, as run:** 240 test base incidents (40 per test story) with their variants, and 40 dev, from different failure stories ([decision 0005](../../docs/decisions/0005-held-out-stories.md)). Paired McNemar tests with Holm correction; bootstrap intervals resampling base incidents. Recompute power for each eligible comparison using its actual pair count and a documented disagreement assumption. The gate builds a larger dev set (120 base incidents) to train the cheat detector; its item count is not the independent sample size.
- **Compute, as run:** 3,808 test calls per model plus Qwen3-4B's three dev repeats, in one Kaggle session on Nov 16–17 (379 F2 calls an hour for Qwen3-4B, 723 for Phi-4-mini; no failed calls). No money spent.
- **Baselines:**
  - Four keyword rules: first error, loudest line, most repeated, last 30 lines.
  - R5, a degenerate rule (first error, always `cant_tell`) that shows how far refusing to name a cause gets on each test type.
  - A majority-class baseline.
  - A structure oracle that should be about 100%.
  - A bag-of-words "cheat detector" that must not solve the answer-changing tests.

## Timeline (v1)

| Date | Milestone |
|---|---|
| Nov 1 | At least 2 templates per failure family; dev/test split by template (done) |
| Nov 2 | Scoring and label rules decided (done); model harness and analysis script built |
| Nov 3–12 | Prompt development on dev stories only (CPU format checks, then the Kaggle dev check) (done) |
| Nov 16 | Prompts frozen; test set hashed; pre-registration frozen (done, three days late after the GPU switch) |
| Nov 16–17 | Test run; both models scored; failure analysis (done) |
| Nov 17 | Audit of 50 items: AI first pass done (Karthik's own review optional; flags in `notes/audit_first_pass.md`) |
| Nov 19 | Shuffle-service rule kept for this report (decision 0009); Hadoop real-log check is future work (decision 0010) |
| Nov 19 | First complete version of the report (done) |
| Nov 22 | Exploratory follow-ups from an external review (decision 0013, done) |
| Nov 26 | Report rewritten for clarity, no number changed (done) |
| Dec 25 | Repository public (decision 0014) |

## Risks

- A task-level initiating fault is not necessarily the underlying root cause or an actionable repair. Report that distinction explicitly.
- Clock synchronization and dependency facts are assumed by the synthetic task. Real adapters must establish their provenance and uncertainty.
- Public Hadoop logs describe MapReduce jobs, not a direct validation of Spark-on-YARN accuracy. Report domain transfer separately.
- Recovered failures complicate `no_fault`: success of a job alone is insufficient to assign that label.
- Synthetic incidents may be cleaner than real ones. The Hadoop check and, later, real Spark fault injection address this.
- The gold labels encode one engineer's view of Spark. A second engineer should review TASK_SPEC's cause values and gold rules.
- Free GPU time is not guaranteed. Runs resume from Google Drive; Kaggle's free GPUs and the 120-incident fallback are the backups.
- Model weights and serving software change. Record the weights commit and vLLM version, and save every raw output.
- Much of the code and text was drafted with AI tools. Mitigation: tests, the gate, wording traced to source, a hand audit, and my review of every change ([AI_USE.md](../../AI_USE.md)).

## December research v2 checkpoint

The [generated review results](report/REVIEW_RESULTS.md) supersede the v1 *status* below, not the original
protocol or historical results. The original model-reply archive has been recovered and rescored;
standalone and containerized Spark-on-YARN repeats, open Hadoop parser/context checks, additional
synthetic known-cause and task/stage splits, and small quantized CPU feasibility studies have been
completed or attempted, with failed and incomplete cases retained. These do not establish model
accuracy on real production logs. The original-precision known-cause GPU cohort, independent engineer
review and public release of reproducibility archives remain outstanding. The hosted reasoning-model
cohort is deferred to the [separate research branch](https://github.com/knkarthik01/firstfault/tree/research/hosted-reasoning-cohort); it is not part of the v1 manuscript or its registered evaluation.

## Next

The longer view, from this benchmark to repair, is in [ROADMAP.md](../../ROADMAP.md). The concrete next steps:


- Inject real faults (memory limit, killed executor, full disk, network delay) on a Spark-on-YARN cluster, so ground truth comes from real logs. The kit is ready (`inject/`, `firstfault.spark_logs`); it needs a cluster you control. A one-machine pilot without YARN ran on Nov 22 (decision 0013).
- Run both models on the known-cause split (`python -m firstfault.harness --split kc --n-base 120`), the direct test of whether the swaps' floor is abstention or tracking (decision 0013).
- A second test set with a second held-out story per family, plus the audit's fixes (decisions 0011 and 0012); the frozen v1 test set is locked by a test.
- Add more models, including a reasoning-tuned one.
- Have 3–5 Spark engineers answer 30 incidents as a human comparison.
- Publish the test run's saved model replies, so every model number in the report can be recomputed by anyone.
- Possible venues for a fuller paper: PVLDB Experiment, Analysis & Benchmark papers (they require a public reproducibility package) and NeurIPS Evaluations & Datasets; a practitioner talk.
