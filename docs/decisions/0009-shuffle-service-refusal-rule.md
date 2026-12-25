# 0009. A fetch refused on the shuffle service's port stays `cant_tell` for this report

2026-11-19. Recorded as the default for the first report when Karthik asked to close every open item; he can reverse it with a new decision.

1. **The question.** The audit's first pass (`notes/audit_first_pass.md`) found that a fetch refused on port 7337 is labeled `cant_tell` under TASK_SPEC's rule ("refused means the packets got through"). The known facts name 7337 as the external shuffle service, so a refusal there also reads as the service being down, which is `storage_service`. It affects 120 of the 1,504 test items: shuffle-service order swaps, link swaps and missing-evidence items.
2. **Decision.** Keep the rule as written for this report. It was fixed in TASK_SPEC and the frozen pre-registration before the test run; relabeling after seeing the results would be a post-hoc change. The report states the rule, shows a looser exploratory re-score that also accepts `network` and, on port 7337, `storage_service` (Table 10), and names the issue in Limitations and Appendix C.
3. **Why the conclusions stand.** Under the looser rule, Phi-4-mini's order swaps scored alone rise from 14–19% to 54–66%, but paired accuracy stays at or below 8% on order and link swaps and at or below 14% on missing evidence (`runs/analysis-test/report.md`, "a looser fetch-failure rule").
4. **Next version.** Label a refusal on the shuffle service's port `storage_service` when the known facts name that service, or drop the fact; re-register before any new test run.
