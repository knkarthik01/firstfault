# 0013. Answering the publication review without new model runs

2026-11-22. Karthik asked for everything in the Nov 21 review that does not need a GPU; Claude did the work. No new model run: no GPU was available, weights cannot be downloaded in the work environment, and GitHub's CPU runners take about 13 minutes per call (decision 0007), about 78 hours for the new split below.

1. **The review's concern.** Most answer-changing test items need the answer `cant_tell` (118 of 160 order swaps, 118 of 160 link swaps, all 200 missing-evidence items). So a near-zero paired score mixes three failures: not finding the new first fault, naming the wrong cause, and not saying the logs can't tell. The review also asked for a stronger non-model baseline, a check of debatable labels, real logs, and narrower claims.
2. **Rule.** Everything here is exploratory and labeled so. The pre-registered test set, prompts, analyses and findings are unchanged (`tests/test_frozen_test_set.py` still checks the hash). Nothing was tuned on the test split. A dated amendment in `preregistration.md` lists the additions.
3. **Decomposition** (`firstfault/exploratory.py`, run by `firstfault.analyze`). For each test type: valid answers, the share of valid answers that found the first fault, and the share of those that also named the cause, plus `cant_tell` recall, false rate and precision.
4. **Swaps split by whether the new cause is knowable.** In this test set the knowable case is always `network`, a timeout or missing route to a live machine (42 base incidents per swap type). The table reports the rate of getting the swapped version right among bases whose original was right, because paired accuracy is capped by accuracy on the originals.
5. **Sensitivity to the audit's findings.** Each flagged pattern (`firstfault.audit_checks`) is counted, and the affected numbers are recomputed without the flagged items. H4 is split by whether Spark's generic loss message is in the log.
6. **S1, a text-only trace-back baseline** (`baselines.s1_trace_back`).
   - **What it reads.** Only what a model reads in F2: time order, host, level and message text. It never reads template IDs, roles, parsed values or links.
   - **What it does.** It applies TASK_SPEC's written rules: find the first visible failure, follow it to the machine it read from, and take the earliest line about that machine that reports a fault or a loss. The cause is what that line reports, from the same cause words the R-rules use.
   - **How it was tested.** It was written and checked on the development stories (100% on the first try), frozen, then run once on the test split (100% on every test type, paired included). It is in the gate report and the baselines table. The gate's surface-rule checks skip it, as they skip the oracle.
   - **Caveat.** Its cause words were written by someone who knew the whole message bank. So S1 shows that the benchmark's answers are fully determined by its written rules and visible text. It says nothing about how such rules would do on real logs; the pilot below speaks to that.
7. **Known-cause counterfactual split `kc`** (`firstfault/kc.py`). It has 120 base incidents with three versions each, built from its own seed with the held-out stories' fault messages. In each, two executors die for logged reasons: YARN kills one for memory and preempts the other.
   - **original:** the failed block came from executor X, so the answer is X's fault and cause.
   - **cause_swap:** the block came from executor Y, so the answer is Y's fault and the other cause.
   - **alive_swap:** the block came from a live machine whose connection timed out, so the answer is `network`.

   Both deaths are in every version with the same times and wording, and which one comes first is random. Results so far: the oracle and S1 score 100%, and the first-error rule scores 0% paired. `python -m firstfault.harness --split kc --n-base 120` runs a model on it; that is the next model run.
8. **Real-Spark pilot** (`inject/local_cluster.py`).
   - **Setup.** Spark 3.5.3's `local-cluster` master runs three real executors on one machine. The workload is JVM-only: a shuffle job whose reduce stage is slowed. Seven runs: no fault; SIGTERM or SIGKILL to an executor; dropped or rejected packets to its block manager; a reduce task out of memory; shuffle files on an 8 MB RAM disk.
   - **Processing.** `firstfault.spark_logs` now reads standalone executor logs and proposes a gold answer per run (unconfirmed). `--summary` scores R1, R2 and S1 on them.
   - **Limits.** There is no YARN (no NodeManager or container-kill lines), every executor shares one host, and timestamps have one-second resolution. It checks the generator's wording and the pipeline; it is not the pre-registered Hadoop check or a model evaluation.
   - **Results** (report Table 17, against proposed answers). The first-error rule gets 4 of 7, the loudest-line rule 5 of 7, and S1 1 of 7. S1 is misled by harmless start-up lines that contain cause words ("Created local directory"); it was not changed after seeing this.
   - **What it shows about the generator.** Three wordings differ from it. Fetches from a dead executor report `ExecutorDeadException`. Dropped packets read "has been quiet for N ms", not "timed out". And "Still have N requests outstanding", which the benchmark uses as harmless noise, appears inside a real network failure. All three are candidates for v2 (decision 0012).
9. **What stays open.**
   - Model runs on `kc` and on the pilot incidents.
   - Karthik's review of the 50 audit items and of the pilot's proposed answers.
   - A second engineer's review of the two cause rules.
   - Real faults on Spark on YARN.
