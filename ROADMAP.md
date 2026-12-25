# Roadmap

FirstFault starts with one narrow question: when a Spark job fails, does a language model find the line that started it, or the line that shouts the loudest? The long-term goal is broader: AI that diagnoses failures in distributed systems well enough to be trusted, then repairs them, with every step measured.

Each stage below builds on the one before it. Status is kept current; dates are when something was done, not promises.

| Stage | Question it answers | Status |
|---|---|---|
| [0. Benchmark v1](#0-benchmark-v1) | Do small models follow the cause on controlled synthetic incidents? | Done (Dec 2026) |
| [1. Benchmark v2](#1-benchmark-v2) | Is the v1 result about refusing to say "can't tell", or about not following the change? | Next |
| [2. Real faults](#2-real-faults) | Do the synthetic results carry over to real cluster logs? | Kit written, not run on YARN |
| [3. More models and cost](#3-more-models-and-cost) | Do larger and reasoning models do better, and at what cost? | Waiting on a cost estimate |
| [4. Beyond Spark](#4-beyond-spark) | Does the matched-version method carry over to other systems? | Idea note written |
| [5. An open triage tool](#5-an-open-triage-tool) | Can a team check a model on its own kind of failures before trusting it? | Planned |
| [6. Repair](#6-repair) | Does a proposed fix actually make the failed job succeed? | Planned |

## The north star: cost per correct cause

Accuracy alone rewards guessing. The metric this project works toward is:

> **cost per correct cause** = total cost of diagnosing a set of incidents ÷ the number of incidents where the first fault and its cause are both right

Total cost counts model tokens and dollars, and eventually the engineer time spent following a wrong lead. "Can't tell" counts as correct when the logs really don't show the cause. So the metric rewards being right cheaply, and rewards saying "the logs don't show it" over sending someone to the wrong machine. A cheap model that guesses is expensive once its wrong guesses are counted.

## 0. Benchmark v1

Done. Synthetic Spark-on-YARN incidents from twelve failure stories (two per cause family, split between development and test); six matched changes; a validity gate (structure oracle, rule baselines, cheat detector, a text-only rule program that solves every item); a pre-registered test of Qwen3-4B and Phi-4-mini on 1,504 items; exploratory follow-ups ([decision 0013](docs/decisions/0013-review-followups-without-new-model-runs.md)); and the [paper](projects/firstfault/report/firstfault.pdf).

## 1. Benchmark v2

Most answer-changing items in v1 need the answer `cant_tell`, and the models almost never give it. So a near-zero score on order and link swaps mixes two failures: not finding the new first fault, and not admitting the logs can't tell. v2 separates them.

- **Run models on the known-cause split** (`firstfault.kc`, built and checked, no model run yet). Every item has a knowable cause, so a low score there means the model did not follow the change. One command: `python -m firstfault.harness --split kc --n-base 120`. Register the analysis as a dated amendment first.
- **Publish the test run's saved model replies** as a release asset, so every model number in the paper can be recomputed by anyone.
- **A second test set** with a second held-out story per failure family ([decision 0012](docs/decisions/0012-more-test-stories.md)). The v1 test set stays frozen.
- **Fix the labels the audit flagged:** a refusal on the shuffle service's port becomes `storage_service` ([decision 0011](docs/decisions/0011-shuffle-service-investigation.md)).
- **Wording gaps found on real Spark** ([decision 0013](docs/decisions/0013-review-followups-without-new-model-runs.md), item 8): `ExecutorDeadException`, "has been quiet for N ms", and "Still have N requests outstanding" inside a real network failure.
- **Human review** of the 50-item audit (so far an AI first pass) and a second engineer's review of the cause rules.

Good first contributions: a new failure story for the v2 test set; a reviewer pass over `notes/audit_first_pass.md`.

## 2. Real faults

Synthetic incidents are cleaner than real ones. The next validation injects known faults into real Spark jobs, so ground truth comes from the injection record rather than from a generator.

- **YARN kit** ([`inject/`](projects/firstfault/inject/)): memory-limit kill, killed executor, full disk, network delay and a shuffle-service outage on a Spark-on-YARN cluster, collected into incidents by `firstfault.spark_logs`. Written, not yet run on YARN.
- **One-machine pilot** without YARN: done (seven faults on Spark 3.5.3's `local-cluster`). It found the wording gaps above.
- **Public Hadoop jobs with injected failures** (Loghub): parser and data audit done, model run not yet ([decision 0010](docs/decisions/0010-hadoop-check-future-work.md)). These are MapReduce jobs, so the result measures transfer to another system.

Run fault injection only on machines you own or are explicitly authorized to test.

## 3. More models and cost

v1 tested two models of 4B parameters or fewer on free GPUs. Next: a larger open model, a reasoning model and frontier API models, chosen after scoping the cost of each run with `python -m firstfault.harness --estimate`. Every run reports cost per correct cause next to accuracy. A comparison with 3–5 Spark engineers answering the same incidents would give a human reference point.

## 4. Beyond Spark

The method is not specific to Spark: take one incident, change one thing whose effect on the right answer is known, and score pairs of answers. The [idea note](docs/ideas/first-fault-reasoning/) describes it in general terms. Candidates where one fault fans out into many loud symptoms: stream processors (Flink, Kafka consumers), Kubernetes workloads, Ray, and distributed databases. Each needs real log wording traced to source, gold answers known by construction, and its own gate. Shared code (events, statistics) lives in [`core/sysreason/`](core/sysreason/) so a new system can be a new project under `projects/`.

## 5. An open triage tool

A tool that, given a failed job's logs, names the first fault with cited evidence, or says the logs can't tell. Two measurements from v1 shape it:

- The first fault and its supporting lines are a median 6% of an incident's lines, so a filter before the model is where cost savings would come from. The risk is a filter that drops the quiet first line; the missing-evidence test checks for that.
- Restructuring logs alone (one merged timeline plus known data links) saves nothing: it is 1.5% longer than the plain timeline.

The tool would ship with FirstFault as its test suite, so a team can measure a model on failures like its own before relying on it.

## 6. Repair

From diagnosis to a proposed fix, judged the way SWE-bench judges code fixes: rerun the job after the fix. A repair counts only if the job then succeeds and the diagnosis behind it was right. A model that cannot say "can't tell" will confidently fix a cause it made up, which is why diagnosis is measured first.

## How decisions get made

Significant choices are recorded in [`docs/decisions/`](docs/decisions/), one short file each. Results that were planned before the data was seen are kept apart from exploratory ones; new test runs get a new pre-registration or a dated amendment. To propose a direction, open an issue.
