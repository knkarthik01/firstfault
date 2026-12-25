# From a failed job to a defensible diagnosis

FirstFault evaluates one part of incident response: selecting an evidence-supported initiating fault after a job failure has been detected. The executable walkthrough uses synthetic logs and baselines. This document specifies a proposed operational workflow and evaluation protocol; it does not report a deployed integration or completed production experiments.

## 1. The operator and the decision

An on-call data-platform engineer sees a failed batch application with repeated fetch errors. The useful answer identifies which earlier event explains them, cites supporting records, and states what remains unknown. That helps choose the next investigation: resource pressure, process termination, connectivity, or storage availability.

A `memory` label can identify a container memory-limit kill without explaining whether the underlying problem was data skew, an undersized allocation, a leak, or off-heap growth. FirstFault does not determine a safe retry policy, prescribe a configuration change, or authorize a repair.

## 2. Assemble an incident packet

Use public research data or an isolated lab. This repository excludes private and customer data, including redacted copies. Using it on production systems is outside its scope.

| Required context | Purpose | If unavailable |
|---|---|---|
| Application/attempt IDs and time window | Avoid mixing jobs and retries | Mark the packet incomplete |
| Versions, deployment mode, relevant configuration | Interpret messages in context | Record unknown values |
| Driver, executor, NodeManager records | Connect symptoms to process lifecycle | List missing sources |
| Original timestamps, timezone, known clock offsets | Establish reliable ordering | Treat cross-host order as uncertain |
| Executor/container/host and output-source relationships | Follow the affected dependency | Leave unobserved links unknown |
| Source file and record location for each event | Verify citations | Do not claim exact traceability |
| Filtering, retention, truncation notes | Explain missing evidence | Report limitations with the diagnosis |
| Independently recorded outcome and injection record | Evaluate without circular labeling | Treat the case as unlabeled |

Keep raw records and immutable packets under ignored `data/` or `runs/`. Apply one predeclared extraction policy to all methods. The current Hadoop loader does not implement this entire packet: it infers hosts from text, merges timestamps, and can retain only the first N records. Audit those transformations before interpreting scores.

## 3. Collect evidence in a lab

With YARN log aggregation enabled, `yarn logs -applicationId <application_id>` collects application container logs. A client-mode Spark driver runs in the client process and may require separate collection. See the version-pinned [Spark YARN guide](https://github.com/apache/spark/blob/v3.5.3/docs/running-on-yarn.md#debugging-your-application).

For a new lab run, set `spark.eventLog.enabled=true` and configure `spark.eventLog.dir` before submission. Event logs support reconstruction of the application UI through the History Server; retain textual logs as additional evidence. See [Spark monitoring](https://github.com/apache/spark/blob/v3.5.3/docs/monitoring.md#viewing-after-the-fact). Collection alone does not establish causality.

Use the F1/F2/F3 renderers for model input. Never expose generator-only `gold`, `role`, `uid`, or `template_id` fields. The structure oracle deliberately uses privileged information and is not an operational competitor.

## 4. Six realistic diagnostic situations

These are illustrative investigations, not observed experimental results or universal label rules.

| Observations | Initial interpretation | Next evidence to check | Unsupported shortcut |
|---|---|---|---|
| Memory-limit kill, executor loss, dependent fetch failures | Memory-related termination may explain the chain | Match container/executor/output source; inspect allocation and workload context | Increasing memory must fix it |
| Fetch timeout and an unrelated executor failure | The timeout may have a different source | Actual source identity and endpoint/service state in that window | Earliest severe line is the cause |
| Refused connection without source-side records | Service/endpoint state is unresolved | Listener lifecycle and connectivity evidence | Refusal uniquely proves a network or storage fault |
| Executor disappears; generic reasons repeat downstream | Initiating cause is not established | Exit diagnostics, scheduler events, host lifecycle | Generic wording proves an OOM kill |
| Local disk reports no space before affected tasks fail | Disk capacity is a candidate initiating fault | Match path/process and check recovery | Any disk warning explains the job failure |
| Retries recover and the job completes | Transient faults and final outcome differ | Retry history and final status | Successful job means no fault occurred |

The last case is outside the current synthetic normal-run definition. Real successful jobs with recovered failures cannot automatically receive `no_fault`.

## 5. Make the answer useful to an engineer

A useful report states the observed outcome, proposed initiating event, cited chain, alternatives, missing evidence, and a read-only check that could distinguish the alternatives. The existing JSON schema supports first fault, cause, evidence IDs, and explanation; it does not enforce this full report or validate remediation advice.

Example report outline: “The NodeManager record reports a memory-limit kill for the executor that produced the missing output. The driver records its loss before the dependent fetch failure. This supports a memory-related initiating event. It does not explain why memory exceeded the limit. Next inspect allocation and workload/resource history.” Populate this outline with actual source citations before treating it as a diagnosis.

`cant_tell` acknowledges insufficient evidence for the initiating cause. `no_fault` claims that no fault occurred under the task definition. Missing records are not evidence for `no_fault`.

## 6. Validate transfer in stages

| Stage | Procedure | Deliverable / exit criterion |
|---|---|---|
| Synthetic construction, implemented | Run quickstart tests and gate | Passing checks, saved inputs/predictions; validates construction only |
| Semantic audit, first pass done | Two reviewers independently inspect 50 sampled base incidents and their variants (AI first pass Nov 17, `notes/audit_first_pass.md`; Karthik's review open on the review page) | Plausible timelines, justified dependencies, disagreements and adjudications recorded |
| Held-out stories, implemented and frozen | Twelve stories, one per failure family on each side, fixed before model runs | No story overlap (gate check); prompts, model versions and test-set hash frozen Nov 16 (pre-registration); more test stories per family planned (decision 0012) |
| Public Hadoop transfer, deferred (decision 0010) | Audit parser output and job labels before fixed-prompt evaluation | Per-label denominators, unmapped cases, cause-only results; no event-level accuracy without additional gold |
| Real Spark lab, kit ready, not run (`inject/`) | Run normal workloads and isolated fault scenarios with independent injection records | Reproducible workload/configuration, real logs, final outcome, independently reviewed observable cause |
| Engineer usefulness, future work | Counterbalance unaided and assisted diagnosis across cases and participants | Time to supported conclusion, correctness, unsupported claims, reviewer acceptance and uncertainty |

Begin lab work with a normal run and an executor termination in a disposable environment, then expand to resource and service failures. Specify the intended affected dependency beforehand. Injection may be recovered, miss the critical path, or leave no retained evidence. Preserve those outcomes instead of discarding inconvenient runs. Fault-injection automation is not implemented here.

## 7. Measure useful outcomes

| Measure | Interpretation | Limitation |
|---|---|---|
| Joint first-fault/cause accuracy | Localization and category under task rules | Needs event-level gold, not just job labels |
| Evidence precision/recall | Support for the cited chain | Not an independent proof of causality |
| Correct abstention and false confident diagnosis | Recognition of missing evidence | Also report answerable-case accuracy to expose always-abstain behavior |
| Normal-case false alarms | Invented diagnoses on normal lab runs | Separate recovered failures from genuinely fault-free runs |
| Time to supported conclusion | Potential value to an engineer | Requires a user study |
| Latency, tokens, cost per incident | Operational feasibility | Record versions, retries, context policy, and invalid responses |

Report counts and uncertainty by failure family and evidence availability. Resample whole base incidents for synthetic matched variants; preserve application/attempt grouping for real cases. Agree on acceptance thresholds with intended users before held-out evaluation. Until these studies exist, describe the project as a diagnostic evaluation prototype.
