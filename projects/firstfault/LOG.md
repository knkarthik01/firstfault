# Lab log

Dated notes, newest at the bottom. Pull-request numbers (#3, #28, …) and commit hashes refer to the original development repository, which is not public; the code they describe is all here.

## 2026-10-31

- Scoped the project as a behavioral evaluation: a systematic test set with defined changes and the expected behavior for each (decision 0003).
- Loghub:
  - Hadoop has job-level labels for injected failures (machine down, network disconnect, disk full). That's the only labeled set that fits the task.
  - HDFS v1 is labeled only normal/anomaly. Spark is unlabeled.
- Hadoop 2k sample: 147 of 150 ERROR lines are the same "ERROR IN CONTACTING RM"; the two FATAL lines are NoRouteToHost. A good example of a flood.
- Zenodo and Hugging Face are blocked from the build environment, so downloads go through `notebooks/data_check.ipynb` in Colab.

## 2026-11-01

- Related work: see `related_work.md`. Closest is Riddell et al. 2026 (failure taxonomy from agent traces). Nothing controlled, and nothing on Spark/Hadoop.
- Wrote `TASK_SPEC.md` and a draft pre-registration. Decision 0004: baseline R4, normal runs with `no_fault`, gold first-fault groups.
- Message bank: 46 templates; 43 checked against Spark 3.5.3 / Hadoop 3.3.6 source by file and line. Spark's "Lost executor" line repeats the kill reason, so missing evidence has to rewrite it as well as delete lines.
- Generator v0: 7 templates (2 memory, network, disk, preemption, shuffle service, silent loss) plus normal runs; all test types except clock skew.
- First gate run found two problems:
  - The cheat detector got order-swap causes right from words alone: "timed out" only appeared in network incidents, and order swap was deleting precursor lines. Fixed by mixing fetch wording across failure types, adding ambient warnings, and making order swap change only times.
  - The oracle missed 32% of link swaps. A timeout to a live machine is really `network`. Added an explicit fetch-failure rule.
- The gate now passes at 200 test base incidents (`notes/gate_report.md`):
  - Oracle 100% on every test type.
  - All rules 0% on link swaps.
  - R1 30% on red herrings vs 66% on originals.
  - Floods change R3's pick on 94% of pairs.
  - Cheat detector 48 points below majority on order swaps and 36 below on link swaps.
- Evening:
  - Added the walkthrough (`firstfault.demo`) and saved gate artifacts (incidents, predictions, manifest).
  - Charts are re-scored from those saved predictions, so no number is copied by hand.
  - CI now runs on Ubuntu (Python 3.10) and Windows (3.12).
  - Added OPERATIONS.md and VALIDATION.md, and softened the novelty claim.
- Every event now carries a stable `uid`, so answers on different versions of an incident can be compared (`scoring.same_diagnosis`); flip rates need it. The dataset hash changed to `3b0cf723…`; scores did not.
- Night: held-out split (decision 0005).
  - Five new stories, so every family has two: JVM out of heap, no route to host, NodeManager disk check, decommissioned executor (its key line is INFO, not ERROR), failed shuffle-service registration, and a generic "RPC client disassociated" loss. New stories went to dev; test keeps six of the original seven.
  - Order and link swaps now cover the shuffle-service and silent-loss stories too: 160 each at 240 test base incidents (was 86 and 114 at 200). The ≥ 150 minimum and the split are gate checks now.
  - Bug caught while extending order swap: for a silent loss, measuring the gap from the heartbeat timeout put the "live machine" fetch failure after the executor had already stopped. The gap is now measured from when the source went quiet.
  - Held-out stories cut the cheat detector's cause accuracy on test originals from 88% to 38% (majority 17%). Shared stories had been giving it most of its words.
  - New degenerate baseline R5 (earliest error, always `cant_tell`): 74% on order swaps, because most moved fetch failures are plain or refused. 0% when the original must also be right. Proposed paired scoring for answer-changing tests (0005, item 4).
  - ×150 floods on the longest disk incidents reached 351 lines, so the line bound went from 330 to 360. It is a cost limit, not a validity check.
  - Gate passes at 240 test base incidents; hash `48315d79…` (`notes/gate_report.md`). Oracle still 100% on every test type in both splits.
- Wrote `AI_USE.md`: which AI tools did what, and how their output was checked.

## 2026-11-02

- Label bug, found while drawing the overview figure: after an order or link swap, the old fault's early-warning line was still listed under `precursors`, so lenient scoring would have accepted it. Only lines still on the chain count now. Joint accuracy never used it; gate scores are unchanged. Test hash is now `834d617e…`.
- Decided: answer-changing tests are scored paired; both cause rules stay; decision 0004 accepted. The pre-registration freezes on Nov 13 together with model versions, prompts, and the test hash. Prompts get frozen before the hand audit, because the audit reads test stories.
- Built the model harness (`firstfault.harness`), the analysis script (`firstfault.analyze`), the audit packet (`firstfault.audit`), and prompts P1/P2. Tested end to end with a stand-in model that answers like the first-error rule; the analysis reproduces that rule's scores exactly. The harness refuses the test split until the pre-registration says FINAL.
- Two bugs found on the way: F1 put the driver's block first only when its name sorted first, which fails after renaming (now found from what its lines are); and the answer parser took the first `{...}` in a reply, which a timeline-first (P2) reply could break (now the last object with a `first_fault`).
- Planned runs come to about 25M input tokens for the API model and 13.7M for the open-weight one (estimated from dev, 4 characters per token).
- No API spend: both models are open-weight on free Colab GPUs: Qwen3-8B (4-bit AWQ, thinking off) and Phi-4-mini-instruct (decision 0006). Built `notebooks/open_weight_run.ipynb` (vLLM server, prompt-length check with the model's own tokenizer, harness, analysis). The harness now passes server-specific options (`--extra-body`) and records the weights commit. Checked end to end against a stand-in OpenAI-compatible server; not yet run on a GPU.

## 2026-11-08

- Hadoop data check run on CPU (PR #3, `notes/data-check/`): all 55 labeled applications have log files, none unlabeled. Labels: Normal 11, Machine down 28, Network disconnection 7, Disk full 9. Median 2,100–3,600 physical lines per application; one network-disconnection application has over 100,000.
- Loghub issue #56 proposes six PageRank label corrections; the maintainer acknowledged possible errors but did not reproduce them. Original labels kept. Cause accuracy on these labels needs an explicit audit policy before it is reported.

## 2026-11-09

- Measured input size per format on dev (`scripts/measure_input_size.py`, no model calls): F1 3,577, F2 3,753, F3 3,812 approximate tokens per prompt on average. F3 is 1.5% longer than F2, so restructuring alone doesn't save tokens. Gold causal and evidence lines are a median 6% of an incident's lines (mean 11%, 246 items with a fault), so a line filter is where any cost saving would come from.
- Wrote a project-neutral idea note with a small diagram (`docs/ideas/first-fault-reasoning/`) for reuse beyond this project.
- Second literature search: added DistDebug-Bench (Nov 2, concurrent), Kim et al. (symptom-as-cause in 39.9% of OpenRCA agent runs), COCA and LogSieve to `related_work.md`.

## 2026-11-11

- Free Colab GPU time ran out before the first dev run finished. Two replacements: dev format checks on GitHub's CPU runners with llama.cpp and Phi-4-mini Q4_K_M (decision 0007, PR #6), and a Kaggle notebook that runs both models at once, one per T4, with a deadline and resume (PR #7, tested against a stand-in server).
- The first CPU jobs were stopped by the runner with nothing saved, most likely for lack of memory. An 8-bit key/value cache and smaller batches fixed it (3.6 of 7 GB), and jobs now post progress and per-call records to the PR, since run artifacts can't be downloaded from the cloud workspace.

## 2026-11-12

- First CPU dev check (4 dev base incidents, F2, P1 and P2, 40 calls, no floods): 39 of 40 answers invalid, nearly all for format. 33 wrote IDs with brackets (`[E538]`), 22 copied a cause word with its description, 9 wrote log text as the cause, 2 looped on the evidence list until the 1,024-token cap. P2 never wrote its timeline. Tables recomputable with `scripts/cpu_run_comment.py --from-comment` from the report comment on PR #6.
- Prompt fix on dev (PR #8): exact cause words, IDs without brackets, at most five evidence IDs, and the instruction repeated after the logs. The parser stays strict. Recheck: P1 7 of 8 valid (the eighth looped on its evidence list). P2 then wrote its timeline but listed every line and ran out of tokens (5 of 5), so the timeline is capped at ten plain-text lines. P2 recheck (1 base incident, 6 calls): all 6 wrote the timeline and 3 were valid. Of the other three, one copied whole log lines into the timeline and ran out of tokens (now asked for a few words per line; on the 3 items that failed, none then hit the cap and the order swap came out right, but 2 of 3 were still invalid and the model still copied whole lines), one cited an event ID that isn't in the incident, and one repeated a line until the cap. No more CPU checks, to save GitHub Actions minutes; the recheck records are in the jobs' progress comments on PR #6.
- CPU speed: about 10 input tokens per second, median 13 minutes per call. CPU runs stay format checks; prompt tuning on 40 dev bases and the test run go to Kaggle.
- Gate passes at 240 test base incidents; the test-set hash is filled into the pre-registration draft, and its GPU line now says Kaggle (PR #9).

## 2026-11-15/16

- Kaggle smoke run: both vLLM servers failed. On a T4 vLLM 0.19 picked FlashInfer, whose kernels compile on first use, and the link step could not find `-lcuda`. Fixed by pointing `LIBRARY_PATH` at the CUDA stub library; the rerun used Triton attention instead and passed (12 replies per model).
- GPU dev check (Kaggle, 40 dev base incidents, F2, P1 and P2, Triton attention), recomputable with `firstfault.analyze` from the saved run:
  - Phi-4-mini finished 500 calls in 2.5 h. Invalid 39% (P1) and 38% (P2): P1 mostly cited event IDs that are not in the incident; P2 hit the 1,024-token cap 76 times, by copying whole log lines or repeating one.
  - Qwen3-8B-AWQ answered 311 of 500 in 11 h before the deadline; 54 calls timed out. Decoding stalled near 0–12 tokens/s with 5 requests running. Invalid 4–5%.
  - Both models: joint accuracy on originals 25–47%, paired accuracy on the answer-changing tests near 0%, a specific cause named on 100% of missing-evidence answers, and flip rates of 30–76% on the answer-staying tests.
- Changes (dev only): the answer format asks to copy IDs exactly and never make one up; P2's timeline lines must not repeat. Back to FlashInfer by default, calls time out after 30 minutes instead of 10 (a timeout triggers a retry, which adds load), a `speed` plan (4 dev base incidents, P1 and P2) to measure seconds per call before a long run, and Qwen3-4B (fp16) as a fallback model if Qwen3-8B-AWQ stays too slow on a T4. Switching models would change the draft pre-registration and needs Karthik's decision.

- Speed check (Kaggle, 4 dev base incidents, F2, P1 and P2, FlashInfer now starts): Qwen3-4B 407 calls per hour, median 63 s per call, invalid P1 0% and P2 29% (7 P2 timelines hit the token cap); Phi-4-mini 691 calls per hour, invalid 33% on both prompts (made-up event IDs; 5 P2 timelines hit the cap). Remaining invalid answers are model errors that the prompts already address, so the prompts are frozen as they are.
- Pre-registration frozen (Nov 16): M1 Qwen3-4B (decision 0008), weights commits from the speed-check manifests, prompt hashes recorded. Test size: the full 240 base incidents. At these speeds Phi-4-mini needs about 6 hours and Qwen3-4B about 9–10 hours for the test configurations; Qwen's three dev repeats run last and may need a short resumed session.

- Report DRAFT (Nov 16): every section written, with preliminary results from the GPU dev check (Qwen3-8B before the switch, Phi-4-mini, before the last two prompt edits), labeled as development-split and exploratory. On dev, paired accuracy on the answer-changing tests was 0–9%, harmless changes flipped 30–76% of diagnoses, 46–82% of wrong first faults were the loudest or most repeated line, and every valid missing-evidence answer named a specific cause. Tables rebuild with `report_assets --analysis runs/analysis-dev --example-runs ... --preliminary ...` (report/README.md). The test run started the same evening.

## 2026-11-17

- Test run done (Kaggle, 2× T4, Nov 16 23:20 to Nov 17 09:00 UTC; run folders in that notebook version's `firstfault-runs.zip`, a copy of the downloaded results zip is kept outside the repo). Every planned configuration finished with no call errors: 3,808 replies per model plus Qwen3-4B's three dev repeats (250 each). Manifests match the pre-registration: weights `1cfa9a7` and `cfbefac`, test-set hash `834d617e…`, git `1f99b47`.
- Analysis (`firstfault.analyze`, commands in report/README.md):
  - Findings (≥ 5 points, Holm p < 0.05): red herring and flood both cut accuracy for both models (Phi-4-mini 34% → 24% and 18%; Qwen3-4B 56% → 44% and 47%); P2 is worse than P1 on the pooled answer-staying tests (−6 and −20 points).
  - No finding: F1 vs F2 and F2 vs F3 (paired accuracy 1–3% everywhere), P1 vs P2 on order and link swaps.
  - H4: specific cause on 131/131 (Phi-4-mini) and 152/194 (Qwen3-4B) valid missing-evidence answers.
  - Invalid: Phi-4-mini 31% (P1, 469 of 472 cite IDs not in the log) and 41% (P2); Qwen3-4B 3% and 33%. Almost all P2 invalids hit the 1,024-token cap (399 and 480).
  - Repeats: 244 of 250 replies identical across the three runs; same diagnosis on all 245 items valid in every run. The repeats are separate run folders with `repeat` 0, so `analyze` got `--as-repeats` and now refuses to merge two folders that answer the same items.
  - Exploratory, added to `analyze` and Table `tab:line`: right first-fault line regardless of cause, and how often a model says `cant_tell` when that is the gold cause. Phi-4-mini said it once in 404 valid answers, Qwen3-4B 76 times in 575. Phi-4-mini found the right line on 56–74% of order swaps but still scored wrong on the cause, so the near-zero paired scores mix two failures.
- Report DRAFT updated with the test results (tables rebuilt from `runs/analysis-test`); dev results stay only as development history in Setup. Content ends on page 8.
- Report revised into research-paper style: formal task and metric definitions, a hypotheses-and-outcomes table, the seven comparisons with both models side by side, 95% bootstrap intervals in the accuracy table, a discussion section, and an appendix with every test configuration. Every reference marked "Check" verified against its arXiv, ACM, IEEE or proceedings page; two claims in Related work reworded to match the papers (Li et al.: 4 of 50 sampled failures; Cai et al.: a reasoning dimension, not "evidence checkpoints"). Content still ends on page 8.
- Report figures: `firstfault.paper_figures` draws accuracy with 95% intervals (Figure 2), where the points are lost (Figure 3: event vs. event and cause, abstaining, flip rates), and a trends-and-vision figure (Figure 4: cited evaluations by year and what they measure; the path from diagnosis to repair). The tables they replace moved to Appendix B. New Section 8, "Trends and vision", with six new references checked against their source pages (Ahmed et al. ICSE 2023, RCACopilot EuroSys 2024, RCAEval, AIOpsLab MLSys 2025, ITBench ICML 2025, SWE-bench). The repair roadmap stages are a proposed agenda, labeled as such. Content ends on page 8.
- Section 8 rewritten as "Trends and outlook" in plainer prose, and Figure 4 redrawn as one timeline: cited evaluations by year and by what they do (score the answer, study the reasoning, vary one input property, repair and rerun), with SWE-bench as the code-repair reference and this project's next steps (real Spark faults; repair checked by rerun) in a shaded band. The staggered roadmap boxes are gone.

- Evening: first pass of the 50-item audit by Claude (`notes/audit_first_pass.md`; judgments in `runs/audit/audit_ai.csv`, Karthik's `audit.csv` untouched). No label contradicts the rules; 6 causes unsure, all one rule (a fetch refused by the shuffle service is `cant_tell`, though `storage_service` is defensible; 120 test items). `firstfault.audit_checks` counts the flagged patterns over all 1,504 items, including 150 items with a 120-s timeout reported seconds after a kill (labels unaffected).
- Exploratory re-score with a looser fetch-failure rule (`analyze.looser_causes`): Phi-4-mini's order swaps alone rise from 14–19% to 54–66%, but paired accuracy on order and link swaps stays at or below 8% for both models (missing evidence: at most 14%), so the main result does not depend on the `cant_tell` rule. In the report as Table `tab:looser` and Appendix C.
- Housekeeping: decision 0007 marked applied, PLAN status and AI_USE updated.

- Briefing deck (`report/deck/`): 12 slides plus 3 appendix slides, native charts and tables, numbers read from the analysis by `deck_numbers.py`. Building it caught one overstatement, now fixed in the report: the looser rule keeps paired accuracy at or below 8% on order and link swaps, not on missing evidence (at most 14%).

- Nov 18: `firstfault.show` (PR #28) prints one item's versions with what changed and each model's saved reply. A 2-minute demo is built from its real output on `test-0033-preempted` (original, red herring, missing evidence) and the `analyze` table for Phi-4-mini F2·P1.

- Nov 19: wrap-up. Decisions 0009 (shuffle-service refusals stay `cant_tell`; looser re-score stays exploratory) and 0010 (Hadoop real-log check is future work), recorded as defaults Karthik can reverse. Report set to its first complete version: the audit is described as an AI first pass with no open review, the Hadoop check is stated as not run, and the text still ends on page 8. Stale branches removed; `cpu-memfix` kept as tag `archive/cpu-memfix`.

- Nov 20: from Karthik's review list. (1) An audit review page (a web page, not in this repository) that saves his verdicts; `firstfault.audit_merge` folds them into `audit.csv`. (2) The 120 shuffle-service items: models said `network` on 285 of 294 answers that found the right line, so relabeling them `storage_service` changes no result (decision 0011, report Table 12). (3) Each answer split into right / right event, wrong cause / wrong event / invalid (report Figure 3a, Table 11): a third of Phi-4-mini's answers are format failures, Qwen3-4B's errors are wrong events, and P2's drop for Qwen3-4B is mostly replies cut off by the token limit. (4) Stale statuses fixed in the READMEs, PLAN, OPERATIONS, TASK_SPEC; dated amendment in the pre-registration. (5) Decision 0012 plans a second test story per family; `tests/test_frozen_test_set.py` locks the v1 test set's hash. (6) `inject/` and `firstfault.spark_logs`: fault injection on a real cluster, not run yet. Report text still ends on page 8.

## Open

- Hadoop label quality: the six disputed PageRank labels (issue #56) wait with the Hadoop check, now future work (decision 0010).
- Each family has one test story, so a family-level result is really a one-story result.
- The cheat-detector check now passes at the boundary (0 points above majority on order and link swaps), because majority is `cant_tell` at 74%.
- 3 message templates are modeled, not checked against source.
- Audit of 50 items: AI first pass done Nov 17 (`notes/audit_first_pass.md`); a human review was not done, and the report calls it an AI first pass.
- The answer-changing tests hinge on the `cant_tell` rule (gold on 74% of order and link swaps), and the models almost never say it. Done: the report adds the looser re-score as exploratory (Table 10), and the shuffle-service rule stays as registered (decision 0009).
- Phi-4-mini sometimes repeats itself until the token cap under greedy decoding (4 of 59 CPU dev answers: 3 evidence lists, 1 timeline). Reported as invalid, not fixed.

## To do (me)

- [x] Review TASK_SPEC cause rules (kept, Nov 2)
- [x] Accept or change decision 0004 (accepted, Nov 2)
- [x] Choose the two models (open-weight, no spend; Nov 2)
- [x] Run the Kaggle notebook: `smoke`, `dev-check`, `speed`, then `test` (done Nov 17)
- [x] Hypotheses worded at my request (AI_USE.md); pre-registration frozen Nov 16
- [x] Run the data notebook (Nov 8, PR #3)
- [x] Tools list in `AI_USE.md` checked against the repository's history (Nov 19)
- [x] Decide decision 0005, item 4 (paired, Nov 2)
- Nov 22: from an external review. No new model run (no GPU; weights can't be downloaded in the cloud workspace; GitHub CPU runners would take ~78 h). Added, all exploratory (decision 0013, amendment of Nov 22): (1) event, cause and `cant_tell` counted apart per test type; (2) swaps split by whether the new cause is knowable: Phi-4-mini gets 55% of knowable order swaps right (5 of 9 after a right original) and none of the `cant_tell` ones, while Qwen3-4B finds the new first fault of only 14% of knowable order swaps (1 of 22 after a right original); (3) the audit findings' effect: no reported effect moves by more than 2.3 points, but Qwen3-4B's H4 drops from 96% to 66% specific causes without Spark's generic loss message (still p < 0.001); (4) S1, a text-only rule program written on dev, is 100% on dev and, run once, 100% on test; (5) the known-cause split `kc` (360 items; oracle and S1 100%, first-error rule 0% paired); (6) a pilot on real Spark 3.5.3 with seven injected faults on one machine: S1 1/7, R1 4/7, R2 5/7 against proposed answers, and three wording gaps in the generator. The report's text still ends on page 8.
- Nov 26: report rewritten for clarity (no number changed). The main text now uses plain, full sentences; the worked example (`tab:example`) moved from Appendix B into Section 7 with a "Two examples" paragraph that compares the models with the first-error rule and S1 (rule answers from `firstfault.baselines` on the seed-388 test set) and with the demo item (`firstfault.show test-0033-preempted`); "Trends and outlook" and its figure moved to Appendix E, with the repair goal kept in the Conclusion. Everything the argument needs stays in the 8 pages of main text.

- Dec 25, 2026: Scope the arXiv v1 release to the original November study and revised related work. The additional hosted reasoning-model experiment is deferred to [its own research branch](https://github.com/knkarthik01/firstfault/tree/research/hosted-reasoning-cohort). The [original pre-inference protocol](https://github.com/knkarthik01/firstfault/blob/86a7d23db07d5f2a0194e5acc14db41210883d1e/projects/firstfault/preregistration.md#25-december-2026--exploratory-hosted-reasoning-model-cohort-pre-inference) and runner remain preserved at their original commit; the prospective protocol is not part of the v1 merge. No hosted-model outcomes are claimed, and the frozen November test design and findings are unchanged. The December construction, CPU feasibility and real-log studies remain exploratory follow-up evidence, separately documented.
