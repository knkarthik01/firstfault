# 0010. The real-log check on Hadoop is future work

2026-11-19. Recorded as the default for the first report when Karthik asked to close every open item; he can reverse it with a new decision.

1. **The question.** The pre-registration lists a check on real Hadoop logs (Loghub's Hadoop jobs with injected failures) as exploratory. The parser and the data audit exist (`firstfault.hadoop`, PR #3), but no model was run on those logs.
2. **Decision.** Not run for this report. The free GPU time went to the pre-registered test run (3,808 calls per model plus three dev repeats), and Loghub's jobs are MapReduce, not Spark on YARN, so a result would measure domain transfer rather than validate the benchmark. The report says the check was not run (Limitations).
3. **Next.** The planned transfer test is real faults injected on a local Spark cluster (memory limit, killed executor, full disk, network delay), where ground truth comes from the injection (PLAN.md, "Next", and ROADMAP.md). The Hadoop check can follow with the same harness.
