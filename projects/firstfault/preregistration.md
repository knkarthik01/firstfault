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
