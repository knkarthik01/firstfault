# 0012. More failure stories per family, in a second test set

2026-11-20. Proposed by Claude at Karthik's request; Karthik confirms the stories and their wording before any is built.

1. **Problem.** Each failure family has one test story and one dev story (decision 0005), so a family result is a one-story result. Raising `--n-base` adds more samples of the same stories, not new failure patterns.
2. **Rule.** The pre-registered test set stays exactly as it is. `tests/test_frozen_test_set.py` regenerates it and checks its SHA-256 (`834d617e…`) on every push. New stories go into a second test set (v2), with its own pre-registration, run and report section. They are never mixed into v1 results.
3. **Proposed v2 stories, one new test story per family.** Each takes a failure path that neither existing story of its family uses. Each message's wording must be traced to Spark 3.5.3 or Hadoop 3.3.6 source (file and line in `messages.py`) before the story is built. The memory story reuses a traced message; the other five need a new trace or a re-check of a modeled one.

   | Family | New story | First fault line (source to trace) | Why it is a different path |
   |---|---|---|---|
   | memory | YARN virtual-memory kill | NodeManager `ContainersMonitorImpl`: "beyond the 'VIRTUAL' memory limit" | Same component as `mem_yarn`, different limit and a different fix (vmem-check, overcommit) |
   | network | IPC connect retries to a NodeManager | Hadoop `Client`: "Retrying connect to server … Already tried N time(s)" | Not a shuffle fetch: the reader keeps retrying a control-plane connection |
   | disk | Executor cannot create a local directory | Spark `DiskBlockManager`: "Failed to create local dir in …" (in the message bank, unused) | The executor fails on start-up, not inside a task's write |
   | process_lost | Executor receives SIGTERM (node drain) | Spark `SignalUtils`: "RECEIVED SIGNAL TERM" (in the bank as modeled; re-check) | The process is told to stop; no YARN preemption or decommission line |
   | storage_service | HDFS block unavailable | Hadoop `DFSInputStream`: "Could not obtain block …" (`BlockMissingException`) | Storage service is HDFS, not the shuffle service |
   | cant_tell | Container exits with a bare non-zero code | Spark `YarnAllocator`: container completed with exit status 1 and no diagnostics | The loss is logged, but nothing says why |

4. **Fixes for v2 only**, from the audit (`notes/audit_first_pass.md`) and decision 0011:
   - Refusals on the shuffle service's port get the label `storage_service`, and the link-swap and missing-evidence variants change as 0011 says.
   - A fetch from an executor that was just killed reports a refusal, not a 120-second timeout a few seconds later.
   - A flood reports each task attempt under one task ID.
   - A red herring does not name a second chain host.
5. **Before a v2 run:**
   - Run the gate on v2. The oracle must reach 100%, and the rule and cheat-detector checks must pass as in v1.
   - Karthik reviews 5 items per new story on the review page.
   - Freeze a v2 pre-registration that names the same hypotheses, plus a per-story analysis.
6. **Analysis.** Report v2 results per story as well as per family. A family effect counts only if it holds in both of the family's test stories.
