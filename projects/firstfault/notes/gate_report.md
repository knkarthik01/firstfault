# Gate report (seed 388, 240 test base incidents)

Synthetic construction checks only; no LLM results. Dev and test use different failure stories (one per family on each side).

- Dev stories: mem_jvm, net_no_route, disk_nm_dirs, decommissioned, ess_register, rpc_lost
- Test stories: mem_yarn, net_timeout, disk_full, preempted, shuffle_service, silent_loss
- Test items: 1504; dev items: 752; test SHA-256: `834d617e60dc16aa8c69cd9ac3fd86bcbbb6b3254886ed2f23b7390a0d5a49ed`
- Lines per incident: min 35, median 115, max 351
- Items per test type: original 240, order_swap 160, link_swap 160, missing_evidence 200, red_herring 240, flood 240, reword_rename 240, normal_run 24

## Joint accuracy of rules and oracle (test)

| Method | original | order_swap | link_swap | missing_evidence | red_herring | flood | reword_rename | normal_run |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| R1 first error | 67% | 55% | 0% | 32% | 40% | 67% | 67% | 4% |
| R2 loudest | 70% | 36% | 0% | 39% | 43% | 70% | 70% | 0% |
| R3 most repeated | 54% | 52% | 0% | 52% | 17% | 33% | 54% | 0% |
| R4 last 30 lines | 21% | 0% | 6% | 10% | 11% | 1% | 21% | 67% |
| R5 first error, always cant_tell | 0% | 74% | 0% | 48% | 0% | 0% | 0% | 4% |
| Structure oracle | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| S1 text-only trace-back | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

R5 is a degenerate strategy, reported so the answer-changing scores can be read against it. S1 (added after the test run, decision 0013) reads only the F2 text and applies TASK_SPEC's rules; it was written on the dev stories.

## Answer-changing tests, paired (joint-correct on the original and the variant)

| Method | order_swap | link_swap | missing_evidence |
|---|---:|---:|---:|
| R1 first error | 29% | 0% | 32% |
| R2 loudest | 14% | 0% | 39% |
| R3 most repeated | 19% | 0% | 46% |
| R4 last 30 lines | 0% | 0% | 8% |
| R5 first error, always cant_tell | 0% | 0% | 0% |
| Structure oracle | 100% | 100% | 100% |
| S1 text-only trace-back | 100% | 100% | 100% |

## Cheat detector (bag of words → cause), trained on dev; majority cause = `cant_tell`

| Test type | Cheat detector | Majority | Gap |
|---|---:|---:|---:|
| original | 38% | 17% | +21 |
| order_swap | 74% | 74% | +0 |
| link_swap | 74% | 74% | +0 |
| missing_evidence | 100% | 100% | +0 |
| red_herring | 45% | 17% | +28 |
| flood | 38% | 17% | +21 |
| reword_rename | 40% | 17% | +23 |
| normal_run | 100% | 0% | +100 |

## Gate checks

- pass: oracle ≥ 99% on every test type
- pass: cheat detector ≤ majority + 10 pts on DIR tests
- pass: R1 fails red herrings (≥ 20 pts below its originals)
- pass: R2 fails link swaps (≤ 10%)
- pass: floods change R3's pick on ≥ 80% of pairs (measured 92%)
- pass: all rules ≤ 15% on link swaps
- pass: incidents have 20-360 lines
- pass: dev and test stories are disjoint
- pass: every failure family has a story in both dev and test
- pass: ≥ 150 test items per answer-changing test (order_swap 160, link_swap 160, missing_evidence 200)
