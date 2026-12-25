# Audit of 50 test items: first pass (Claude); Karthik's review open

A reviewer records verdicts in a review page (not in this repository) or directly in `audit.csv`; `python -m firstfault.audit_merge` folds saved verdicts into `audit.csv`. Follow-up on item 1 below: decisions 0009 and 0011.

2026-11-17. Sample: `runs/audit/packet.md` (50 test items, stratified by story and test type; dataset SHA-256 `834d617e…`).
Judgments: `runs/audit/audit_ai.csv` (same columns as `audit.csv`, plus `auditor`). Karthik's own columns in
`audit.csv` are untouched. This is an AI first pass, not the hand audit: the report says so until Karthik confirms.

How it was done: every item read in condensed form (all WARN and ERROR lines, chain-related INFO lines, repeats
collapsed, known facts), checked against TASK_SPEC's "Cause values" and "Gold answers"; patterns found in the
sample were then counted over all 1,504 test items with `python -m firstfault.audit_checks <run>/incidents.jsonl`.

## Result

| Question | Yes | Unsure | No |
|---|---:|---:|---:|
| Plausible as a real Spark-on-YARN log | 47 | 3 | 0 |
| Gold first fault is the line to blame | 50 | 0 | 0 |
| Gold cause right under the rules | 44 | 6 | 0 |
| Required evidence right | 50 | 0 | 0 |
| A careful engineer could defend another first fault | 4 | | 46 |

No label contradicts the written rules. The open questions are about the rules and the generator, not the labeling code.

## What to decide (Karthik)

1. **Refused by the shuffle service (A33–A38; 120 of 1,504 items).** A fetch refused on port 7337 is labeled
   `cant_tell` (refused means packets got through). But the known facts say 7337 is the external shuffle service,
   so "refused" also means the shuffle service is not running, which is what `storage_service` describes. All 120
   are shuffle_service order swaps, link swaps and missing-evidence items. Options: keep the rule and say so (the
   report does), or accept `storage_service` too in an exploratory re-score. The re-score in
   `runs/analysis-test/report.md` ("a looser fetch-failure rule") already accepts it: paired accuracy on order and link
   swaps stays at or below 8% for both models, and on missing evidence at or below 14%.
2. **Red herrings that name two chain hosts (A30, A49; 5 of 240 red herrings).** The added line sits on one chain
   host and names another, so it reads as an earlier network problem between them. Same-host placement is a
   designed factor (120 of 240), but these 5 are arguably not harmless. Fine to keep for this report; for a next
   version, keep red herrings from naming a second chain host.
3. **Weak alternatives from ambient lines (A24, A37).** An ambient ERROR on a chain host shortly before the first
   fault mentions a closed connection. Not defensible under the rules; noted only.

## Realism defects that leave every label unchanged

- **Early timeouts (150 items: every mem_yarn and preempted item except swaps).** The fetch failure after a kill or
  preemption says "timed out (120000 ms)" 2–5 s after the executor died. A dead process on a live host usually
  gives "Connection refused" at once. Labels are unaffected (the first fault is the kill), but the line adds a
  misleading network cue. Generator fix for a next version: use a refusal there. Silent-loss items are fine: their
  executors stopped answering about two minutes before removal.
- **Flood duplicates (40 of 240 floods).** One task attempt (e.g. "task 142.0") is lost under several task IDs.
- **Swap sources that never log again (9 silent_loss link swaps, 3 with gold `network`).** Nothing shows the source
  machine alive after the failed fetch, which the "live machine" part of the rule assumes.
- **Spark's generic loss message (missing-evidence items).** "Remote RPC client disassociated. Likely due to
  containers exceeding thresholds, or network issues" is Spark's real text, and it invites a memory or network
  guess. Relevant to reading H4: some specific causes may echo Spark's own hint.
