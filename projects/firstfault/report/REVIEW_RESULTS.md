# FirstFault research v2 — author review checkpoint

**December 25, 2026.** AI-assisted review draft, not a new publication. The original November results,
registered test set and hypotheses are frozen. No new November inference was performed.

## Recovered November experiment

Reverified 9 original run folders (7,616 held-out replies and 750 dev-repeat replies;
8,366 total transport-success replies). The source commit recorded by all manifests is
`1f99b47773053133e46642a3cb86508f577c5dec` (in the private development repository; this public repository is a later clean snapshot). Dataset hashes, frozen prompt-template hashes, rendered instance hashes and
full expected reply keys match. No transport failures were present; invalid model answers remain wrong.
The test analysis was regenerated from the replies with the existing scorer.

### Original headline configuration (F2/P1, fp16 GPU)

| Model | Original joint accuracy | Order swap both correct | Link swap both correct |
|---|---:|---:|---:|
| qwen3-4b | 135/240 (56.2%) | 1/160 (0.6%) | 1/160 (0.6%) |
| phi4-mini | 81/240 (33.8%) | 5/160 (3.1%) | 1/160 (0.6%) |

These are event-and-cause joint scores, not event-only scores. A paired pass requires both
versions correct. The complete original bootstrap intervals, comparisons, and sensitivity analyses
are in the regenerated November analysis, not replaced by the December pilots.

Dev repeats (not an independent held-out evaluation):
- 245/245 all-valid items have the same diagnosis across 3 repeats; 244/250 identical reply texts.

### Archive and rebuild

Original archive: `firstfault-november-original-runs.zip` (recovered from the original Kaggle notebook).
Original ZIP SHA-256: `6935d3b4ea5f13b877d1a9baa3e4397bf000decfe1c517ab0835582039a6c735`.

The raw archive and December evidence are preserved separately for the author but are not in Git.
Public release of those assets is still required for independent end-to-end reproduction.
The November standalone Spark pilot's separate raw trace archive was not recovered; do not substitute
later CI traces in its original table or claim a byte-identical full manuscript rebuild.

See [rebuild instructions](README.md#december-review-checkpoint) for the commands.

---

# December validation supplement

**Follow-up research branch, 25 December 2026.** Exploratory evidence; not a revised v1 publication.

## 1. Frozen benchmark and construction checks

The original November v1 split, prompts and registered comparisons remain unchanged. New experiments are append-only amendments. The December evidence reported here uses no paid inference or compute.

| Check | Measured result | Interpretation |
|---|---|---|
| Frozen v1 | 1,504 items; 10/10 gates pass | Deterministic replication, not human realism |
| Known-cause KC | 360 items | No gold abstention |
| Audit-corrected v2 | 752/752 adapted-oracle joint-correct | Separate seed, similar story families |
| Diverse KC v2 | 360 items; 6 compositions | Five alternative combinations plus reference |

Each new split is independent of the frozen v1 generation path. The corrected service-port policy requires explicit F3 facts. The diverse split reuses existing log motifs; it is not evidence of generalization to independent real incidents.

### Known-cause paired correctness

Both the original and edited version must be correct. Same denominators within a construction split.

| Method | KC cause swap | KC alive swap | Diverse cause swap | Diverse alive swap |
|---|---:|---:|---:|---:|
| R1 first error | 0/120 | 0/120 | 0/120 | 0/120 |
| R2 loudest | 0/120 | 0/120 | 0/120 | 0/120 |
| R3 most repeated | 0/120 | 0/120 | 0/120 | 0/120 |
| R4 last 30 lines | 0/120 | 0/120 | 0/120 | 0/120 |
| R5 first error, always cant_tell | 0/120 | 0/120 | 0/120 | 0/120 |
| S1 text-only trace-back | 120/120 | 120/120 | 120/120 | 120/120 |
| Structure oracle | 120/120 | 120/120 | 120/120 | 120/120 |

The strong text-only traceback comparator shows that the synthetic construction is mechanically solvable, not that the baseline transfers to real systems.

### Task/stage identity construction check

240 items, 120 base pairs. Each task has three prior failed attempts; only the selected task gets a fourth failed attempt and abort. Half share an index across different stages, half have different indices in the same stage. The disk cause is unchanged; only the event identity changes.

| Method | Original | Task swap | Both correct (95% CI) |
|---|---:|---:|---|
| R1 first error | 56/120 | 64/120 | 0/120 [0.0–3.1%] |
| R2 loudest | 56/120 | 64/120 | 0/120 [0.0–3.1%] |
| R3 most repeated | 56/120 | 64/120 | 0/120 [0.0–3.1%] |
| R4 last 30 lines | 9/120 | 5/120 | 0/120 [0.0–3.1%] |
| R5 first error, always cant_tell | 0/120 | 0/120 | 0/120 [0.0–3.1%] |
| S1 text-only trace-back | 120/120 | 120/120 | 120/120 [96.9–100.0%] |
| Original structure oracle | 56/120 | 64/120 | 0/120 [0.0–3.1%] |
| Task/stage construction oracle | 120/120 | 120/120 | 120/120 [96.9–100.0%] |

The original structure oracle does not follow task identity for aborts; a task/stage-aware construction oracle addresses that specific limitation. The frozen text-only S1 is unchanged. These are mechanical construction scores, not model evaluations or independently validated realism. Task retries on the same host are a stylized assumption.

Task-pair dataset SHA-256: 7f4a8b197ade96b2801457f03cfc4b99fe022b8ced713d469aa1c2ac92669975.

## 2. Open-weight model feasibility pilots

Registered 12-base subset: 36 planned calls per configuration; dataset SHA-256 1743913e54345e7969bad0f2b53acbb3ba9c0a71bc9cced9243661d1286b9e60. Greedy F2/P1, 1024-token cap, pinned Q4_K_M GGUF weights and llama.cpp. These CPU configurations are not the original FP16 GPU configurations. Wilson 95% intervals are calculated over complete pairs. The exploratory sample does not establish statistical significance or a parameter-count scaling trend.

| Model | Observed / planned | Original | Cause swap | Alive swap | Paired cause swap (95% CI) | Paired alive swap (95% CI) |
|---|---:|---:|---:|---:|---|---|
| phi4-mini-q4-cpu | 36/36 | 2/12 | 4/12 | 2/12 | 0/12 [0.0–24.2%] | 1/12 [1.5–35.4%] |
| qwen3-4b-q4-cpu | 36/36 | 1/12 | 6/12 | 0/12 | 0/12 [0.0–24.2%] | 0/12 [0.0–24.2%] |
| qwen3-8b-q4-cpu | 3/36 | 0/1 | 1/1 | 0/1 | 0/1 [0.0–79.3%] | 0/1 [0.0–79.3%] |

### Descriptive secondary outcomes (observed calls only)

| Model | Valid | Event | Cause | Evidence P | Evidence R | Joint | Event only | Wrong event | Invalid | Failed calls |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| phi4-mini-q4-cpu | 69.4% | 27.8% | 27.8% | 20.2% | 15.3% | 8 | 2 | 15 | 11 | 0 |
| qwen3-4b-q4-cpu | 100.0% | 22.2% | 27.8% | 30.6% | 18.1% | 7 | 1 | 28 | 0 | 0 |
| qwen3-8b-q4-cpu | 100.0% | 33.3% | 33.3% | 33.3% | 11.1% | 1 | 0 | 2 | 0 | 0 |

Configuration provenance: Qwen3-8B official GGUF (revision 7c41481f57cb95916b40956ab2f0b139b296d974); Qwen3-4B official GGUF (revision bc640142c66e1fdd12af0bd68f40445458f3869b); Phi-4-mini-instruct Unsloth GGUF (revision 78eb92a46fc37e6b524df991ed9aca9bc6aa7b80). The local 8B manifest recorded the pre-commit v1 git HEAD while the harness changes were in the working tree; the research branch and run command preserve those changes. CI manifests record the actual checkout. Weight and backend hashes are retained in the evidence bundle.

Missing or failed calls are not converted into incorrect model answers; denominator shortfalls remain visible. Available-case intervals do not address informative missingness. The primary 120-base GPU study was not completed by these CPU pilots.

## 3. Real Spark system experiments

Injection delivery, observed target markers, and the final job outcome are separate. Real-log first-fault labels are proposals and require human validation. A recovered injection can still produce a real fault.

### Local standalone attempts

| Run | Delivery | Marker | Proposed gold status | ID | Cause | Records | Fetch mentions | Outcome |
|---|---|---|---|---|---|---:|---:|---|
| kill_executor-1 | not_confirmed | False | injection_unconfirmed | — | — | 454 | 0 | exit 1 |
| normal-1 | not recorded | False | proposed | none | no_fault | 615 | 0 | completed |
| oom-1 | workload_attempted | False | target_marker_unobserved | — | — | 337 | 0 | exit 1 |
| sigterm-1 | signal_delivered | True | proposed | E478 | process_lost | 779 | 22 | exit 1 |

Fetch-error mentions are wording evidence, not a count of independent causal chains.

Agreement with **unreviewed proposals**, not real-world accuracy: R1 1/2, R2 1/2, S1 1/2.

The frozen S1 traceback rule selected a routine disk-directory creation line in at least one fault run. Its perfect synthetic construction result does not transfer to these logs.

### Repeated standalone CI attempts

| Run | Delivery | Marker | Proposed gold status | ID | Cause | Records | Fetch mentions | Outcome |
|---|---|---|---|---|---|---:|---:|---|
| kill_executor-1 | signal_delivered | False | proposed | E459 | cant_tell | 831 | 13 | completed |
| normal-1 | not_applicable | False | proposed | none | no_fault | 607 | 0 | completed |
| normal-2 | not_applicable | False | proposed | none | no_fault | 602 | 0 | completed |
| oom-1 | workload_attempted | True | proposed | E477 | memory | 2720 | 21 | exit 1 |
| sigterm-1 | signal_delivered | True | proposed | E486 | process_lost | 835 | 3 | completed |
| sigterm-2 | signal_delivered | True | proposed | E487 | process_lost | 834 | 3 | completed |

Fetch-error mentions are wording evidence, not a count of independent causal chains.

Agreement with **unreviewed proposals**, not real-world accuracy: R1 3/6, R2 4/6, S1 2/6.

The frozen S1 traceback rule selected a routine disk-directory creation line in at least one fault run. Its perfect synthetic construction result does not transfer to these logs.

### Containerized Spark-on-YARN attempt 1, one physical host

No run manifests available; setup or execution not established.

Setup failure retained in `setup-or-run-error.txt` (no application outcome or score).

### Containerized Spark-on-YARN attempt 2, one physical host

Topology: Spark 3.5.3, Hadoop 3.3.6, 3 distinct container IPs, 2 running NodeManagers, 1 physical host. Two live DataNodes observed: yes.

| Run | Delivery | Marker | Proposed gold status | ID | Cause | Records | Fetch mentions | Outcome |
|---|---|---|---|---|---|---:|---:|---|
| normal-1 | not_applicable | False | proposed | none | no_fault | 464 | 0 | completed |
| sigterm-1 | signal_delivered | True | proposed | E297 | process_lost | 647 | 13 | completed |

Fetch-error mentions are wording evidence, not a count of independent causal chains.

sigterm-1: proposed target marker E297 (worker1, executor 1) at +13 s precedes E350, a FetchFailed referencing its BlockManager at +17 s. Final result marker observed: True. Relative log time is not subsecond injection telemetry.

Agreement with **unreviewed proposals**, not real-world accuracy: R1 2/2, R2 1/2, S1 1/2.

The frozen S1 traceback rule selected a routine disk-directory creation line in at least one fault run. Its perfect synthetic construction result does not transfer to these logs.

### Two additional worker-targeted YARN pairs

Topology: Spark 3.5.3, Hadoop 3.3.6, 3 distinct container IPs, 2 running NodeManagers, 1 physical host. Two live DataNodes observed: yes.

| Run | Delivery | Marker | Proposed gold status | ID | Cause | Records | Fetch mentions | Outcome |
|---|---|---|---|---|---|---:|---:|---|
| normal-1 | not_applicable | False | proposed | none | no_fault | 465 | 0 | completed |
| normal-2 | not_applicable | False | proposed | none | no_fault | 464 | 0 | completed |
| sigterm-1 | signal_delivered | True | proposed | E312 | process_lost | 647 | 15 | completed |
| sigterm-2 | signal_delivered | True | proposed | E332 | process_lost | 667 | 19 | completed |

Fetch-error mentions are wording evidence, not a count of independent causal chains.

sigterm-1: proposed target marker E312 (worker1, executor 1) at +14 s precedes E341, a FetchFailed referencing its BlockManager at +19 s. Final result marker observed: True. Relative log time is not subsecond injection telemetry.

sigterm-2: proposed target marker E332 (worker2, executor 2) at +14 s precedes E351, a FetchFailed referencing its BlockManager at +18 s. Final result marker observed: True. Relative log time is not subsecond injection telemetry.

Agreement with **unreviewed proposals**, not real-world accuracy: R1 2/4, R2 0/4, S1 2/4.

The frozen S1 traceback rule selected a routine disk-directory creation line in at least one fault run. Its perfect synthetic construction result does not transfer to these logs.

## 4. Hadoop parser and context audit

Loghub Hadoop: 55 labeled applications; 180,896 recognized records from 394,310 physical lines. 178 of 978 log files mention multiple host names; a mentioned host does not establish source identity. The standard grammar missed 1 timestamp-like record(s).

At a prefix cutoff of 200 records, 21/21 applications with ERROR/FATAL contain their first such record after the cutoff. Severity is not causality. Job-level labels are not adjudicated causal-event annotations; no accuracy is estimated.

Source: Loghub, Zhu et al. (ISSRE 2023), https://zenodo.org/records/8196385. Label quality: https://github.com/logpai/loghub/issues/56. Raw logs are excluded.

## 5. Remaining validity and reproducibility limits

- The December evidence tree alone does not reconstruct the November manuscript. A separate recovered November model archive is verified by scripts/review_snapshot.py; the original standalone Spark pilot raw traces are still needed for its original table. Do not replace missing values with later runs.
- The CPU pilots are a small matched sample with quantized weights. They do not replace the registered 120-base original-precision GPU experiment.
- Real-log labels remain proposed. Independent engineer review of the frozen 50-item sample and real traces is necessary; the offline blinded review packet is ready but not completed.
- New story compositions reuse log motifs and do not sample independent operational incidents. Containerized YARN runs on a single CI physical host.

## Reproducibility

- v1 SHA-256: 834d617e60dc16aa8c69cd9ac3fd86bcbbb6b3254886ed2f23b7390a0d5a49ed
- KC SHA-256: 7776df689df8d29d6478e3a6067b271bbb1e5a8f7c719356d5fbb36ed71ce47b
- Audit-corrected SHA-256: 6cac4866b5c6dcf1dcf59b3f576c5ddfe35f0b9e1be7908b6a38852eaf8ac763
- Diverse KC SHA-256: 8ea8dbb2b9ca271c0074f8af302b036e57f319db33ef8fb5014048c32a4ea009
- Research branch commands: make test; firstfault.gate; firstfault.kc; firstfault.audit_v2; firstfault.kc_diverse; firstfault.spark_logs; firstfault.hadoop_audit. Workflows and pinned model settings are versioned. Preserve raw artifact folders and manifests together. Regenerate with python scripts/report_v2.py --root runs/research-v2 --out runs/research-v2/supplement.md.


## Outstanding for the expanded follow-up (outside the v1 preprint)

- Full registered known-cause GPU cohort: no results in this snapshot. Additional hosted-model experiments follow a [separate prospective protocol](https://github.com/knkarthik01/firstfault/tree/research/hosted-reasoning-cohort); no results are claimed.
- Independent blinded engineer review of the synthetic sample and real-trace proposals.
- External authors must be able to obtain the raw model-reply and evidence archives; current snapshot is review-ready, not fully publicly reproducible.
- Expanded follow-up manuscript and author review, including AI assistance and relevant author affiliation disclosures.
