# 0005. Held-out failure stories, and how to score answer-changing tests

2026-11-01. Items 1–3 implemented; item 4 accepted by Karthik, 2026-11-02.

1. **Split by story.** There are now 12 templates (failure stories), two per failure family. Each family has one story in dev and one in test:

   | Family | Dev | Test |
   |---|---|---|
   | memory | `mem_jvm` (JVM out of heap) | `mem_yarn` (YARN memory kill) |
   | network | `net_no_route` (no route to a live machine) | `net_timeout` (timeout to a live machine) |
   | disk | `disk_nm_dirs` (NodeManager disk check reports first) | `disk_full` (task write fails) |
   | process_lost | `decommissioned` (INFO-level decommission line) | `preempted` (YARN preemption) |
   | storage_service | `ess_register` (executor can't register with its shuffle service) | `shuffle_service` (shuffle service fails on a machine) |
   | cant_tell | `rpc_lost` (generic "RPC client disassociated") | `silent_loss` (missing heartbeats) |

   Why: with shared stories, test measures whether a prompt tuned on dev works on more samples of the same stories. With held-out stories, it measures transfer to stories the prompt never saw. Test keeps six of the original seven stories (all but `mem_jvm`), so the test stories are the ones the gate has checked since v0; the new stories went to dev.

2. **More answer-changing items.** Order swap now also applies to `shuffle_service`, `silent_loss`, `decommissioned`, `ess_register`, and `rpc_lost`; link swap to the shuffle-service and decommission stories and `rpc_lost`. At 240 test base incidents that gives 160 order swaps, 160 link swaps, and 200 missing-evidence items, above the 150 minimum, which is now a gate check. Two construction details made this work:
   - Order swap measures its 30–45 s gap from the earlier of the first fault and the moment the source went quiet (`Plan.stop_t`). For a silent loss the heartbeat timeout comes about two minutes after the executor stopped, so measuring from the timeout would put the "live machine" fetch failure after the machine had died.
   - The shuffle-service link fact now says the service listens on port 7337 on every machine, and a link swap keeps that port. Otherwise the swapped fetch line would name a block-manager port for a shuffle-service read.

3. **Line bound 330 → 360.** At 240 base incidents, four ×150 floods of the longest disk incidents reached 326–351 lines. The bound is a cost limit, not a validity check, so it was raised rather than changing the disk stories. Noted here because the gate threshold moved.

4. **Score answer-changing tests paired.** A new degenerate baseline, R5 (earliest ERROR line, always `cant_tell`), gets 74% joint accuracy on order swaps and 48% on missing evidence, because most fetch failures read as plain or refused and so are `cant_tell` after the swap. Paired with the original (correct on both), R5 gets 0% on all three answer-changing tests, and the other rules drop as well (R1 on order swaps: 55% → 29%). Decision: the per-item outcome for answer-changing tests is "joint-correct on the original and the variant", with both answers from the same model, format, and prompt. Variant-only accuracy stays as a secondary number. This changes how H1, H2, and comparisons 5–6 are scored; H4 is about the cause on missing evidence and is unaffected.
