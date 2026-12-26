# Related work

Notes from a search on Nov 1, 2026, with additions from a second search on Nov 9, mostly from abstracts and HTML versions. Papers marked * still need a full read.

## LLMs diagnosing system failures

- OpenRCA* (Xu et al., ICLR 2025): 335 failure cases from three enterprise systems. The best agent fully solved about 11%. Step-by-step prompting did worse than direct answers, because models fixed on obvious anomalies.
- Riddell et al.* (FORGE 2026): 48,000 simulated LLM diagnoses on microservice data, coded into 16 failure types. Among them: confused provenance (blaming the symptom, not the source), temporal misordering, anchoring, and fabricated evidence. This is the closest work. It observes these failures in natural incidents; FirstFault isolates each one with a controlled variant.
- Cai et al.* (arXiv 2026): 503 expert-labeled microservice cases with evidence checkpoints. Argues that answer-only scoring rewards keyword matching.
- RCAEval (WWW 2025), AIOpsLab (MLSys 2025), ITBench (2025): injected-fault microservice benchmarks and live environments. ITBench agents resolved 13.8% of SRE scenarios. In AIOpsLab, only one agent recognized a healthy system.
- RCACopilot (EuroSys 2024), RCAgent (CIKM 2024; Alibaba Flink jobs), Ahmed et al. (ICSE 2023): industrial systems on private data, mostly scored by text similarity. Ahmed et al. found such metrics correlate with engineers' ratings anywhere from −0.42 to +0.62.
- LogDx-CI (arXiv 2026): how log-shrinking tools change LLM diagnosis of CI failures. TraceBench (arXiv 2026): controlled root-cause tests, but on simulated physics signals, not logs. LogEval (2024) and TriCalRAG (2026): LLMs on Loghub tasks; root-cause text not validated.

Added Nov 9:

- DistDebug-Bench* (arXiv, Nov 2, 2026; University of Michigan): 120 real historical bugs in 11 distributed systems; agents localize the faulty code (file, function, line range) from issue artifacts and the pre-fix repository. Reports agent "tunnel vision", flaky diagnoses on 17% of incidents for a leading setup, and 132K–2.8M tokens per run with no link between tokens spent and coverage. Concurrent work; code localization from real bugs, not log reasoning under controlled changes.
- Kim et al.* (arXiv 2026, "Why Do AI Agents Systematically Fail at Cloud Root Cause Analysis?"): 1,675 agent runs on OpenRCA coded into 12 pitfalls. Symptom-as-cause (treating the first anomaly as the root cause) appears in 39.9% of runs and timestamp errors in 23.3%; hypothesis-driven prompting did not improve root-cause identification. Observational support for the anchoring hypothesis.
- COCA* (arXiv 2025, CUHK): root-cause summarization and localization from issue reports plus code for MapReduce, HDFS, HBase, Cassandra and ZooKeeper. No Spark, no controlled variants.
- LogSieve* (MSR 2026): task-aware reduction of CI logs to cut the cost of LLM analysis. With LogDx-CI, the cost side of log diagnosis.

Candidate distinction: matched, one-factor-at-a-time interventions on Spark/Hadoop diagnosis, with explicit expectations for when an answer should change or remain stable. Controlled diagnosis studies and evidence-based evaluation already exist, including Riddell et al. and Cai et al. The narrower distinction needs checking against their full methods; the papers above mostly use microservices.

## Failures surface away from their cause

- Li et al. (ICSE 2013, SCOPE at Microsoft): 8% of root causes were outside the stage where the failure appeared.
- Xu et al. (ISSRE 2015): across 123 Hadoop/Spark out-of-memory errors, stack traces usually didn't reveal the cause.

## Behavioral testing in NLP, by test type

| FirstFault test | Precedent | Finding |
|---|---|---|
| all | CheckList (ACL 2020), contrast sets (EMNLP Findings 2020) | Edits that should and shouldn't change the answer |
| red herring | GSM-IC (Shi et al., ICML 2023) | One irrelevant sentence: CoT accuracy fell from 95.0% to 72.4%; accuracy across all distractor versions of a problem was 6.0% |
| flood | Lost in the Middle (TACL 2024) | Information in the middle of long inputs is used less |
| order swap | Premise order (ICML 2024); Test of Time (ICLR 2025); TORQUE (EMNLP 2020) | Reordering premises can cut accuracy by over 30%; temporal ordering is weak |
| link swap | Corr2Cause (ICLR 2024) | LLMs are near chance at inferring causation from correlation |
| missing evidence | SQuAD 2.0 (ACL 2018); AbstentionBench (NeurIPS 2025) | Reasoning-tuned models abstained about 24% less often |
| reword/rename | GSM-Symbolic (ICLR 2025) | Changing names and numbers moves accuracy |
| rule baselines | HANS (ACL 2019); hypothesis-only (NAACL 2018) | Models "right for the wrong reasons" fall below 16% where the shortcut fails |
| evidence IDs | ERASER (ACL 2020) | Score cited evidence by agreement and by whether removing it changes the answer |

## Positioning

As stated in the report (Section 2), with no claim of being first: FirstFault studies whether diagnoses respond appropriately to matched changes in event order, dependency links, available evidence, and distracting logs in synthetic Spark/Hadoop incidents. This is a proposed distinction, not a verified claim of being first. Recheck before each submission.

## Links

- OpenRCA: https://proceedings.iclr.cc/paper_files/paper/2025/file/d29b8d53678015079e1d245c023e49d2-Paper-Conference.pdf
- Riddell et al.: https://arxiv.org/abs/2601.22208
- Cai et al.: https://arxiv.org/abs/2606.29193
- RCAEval: https://arxiv.org/abs/2412.17015
- AIOpsLab: https://www.microsoft.com/en-us/research/publication/aiopslab-a-holistic-framework-for-evaluating-ai-agents-for-enabling-autonomous-cloud
- ITBench: https://arxiv.org/abs/2502.05352
- RCAgent: https://arxiv.org/abs/2310.16340
- Ahmed et al.: https://arxiv.org/abs/2301.03797
- LogDx-CI: https://arxiv.org/abs/2605.28876
- DistDebug-Bench: https://arxiv.org/abs/2611.03523
- Kim et al.: https://arxiv.org/abs/2602.09937
- COCA: https://arxiv.org/abs/2503.23051
- LogSieve: https://arxiv.org/abs/2601.20148
- TraceBench: https://arxiv.org/abs/2608.27182
- Li et al. 2013: https://microsoft.com/en-us/research/wp-content/uploads/2016/02/icse13seip.pdf
- Xu et al. 2015: https://wsdou.github.io/papers/2015-issre-oom.pdf
- GSM-IC: https://arxiv.org/abs/2302.00093
- AbstentionBench: https://arxiv.org/abs/2506.09038
- HANS: https://arxiv.org/abs/1902.01007
- ERASER: https://aclanthology.org/2020.acl-main.408/
- TORQUE: https://aclanthology.org/2020.emnlp-main.88
- Corr2Cause: https://arxiv.org/abs/2306.05836
- Loghub: https://arxiv.org/abs/2008.06448


## Added December 25, 2026

- [OpenRCA 2.0: From Outcome Labels to Causal Process Supervision](https://arxiv.org/abs/2606.27154)
  (Fang et al., 2026). PAVE uses fault-injection records to annotate causal propagation
  paths, with 500 cases and 11 frontier models. This overlaps our motivation to
  evaluate evidence-grounded diagnosis beyond final labels. Our specific
  proposed distinction is matched input interventions with expected label
  invariance or change, not causal evaluation in general. A full methods-level
  comparison is still needed before claiming priority.
- [Reasoning about Multi-hop Fault Propagation with LLM Agents for Root Cause
  Analysis in Cloud-based Systems](https://conf.researchr.org/details/forge-2026/forge-2026-papers/15/Reasoning-about-Multi-hop-Fault-Propagation-with-LLM-Agents-for-Root-Cause-Analysis-i)
  (Riddell et al., FORGE 2026). The conference abstract describes a controlled
  experimental framework for multi-hop RCA and sensitivity to input modalities.
  The distinction cannot be framed as all prior work using only natural
  incidents. Compare the full experimental interventions before submission.


- [LogRCA](https://arxiv.org/abs/2405.13599) (Wittkopp, Wiesner and Kao,
  Euro-Par 2024, DOI 10.1007/978-3-031-69766-1_25). Semi-supervised
  identification of candidate root-cause log lines; 80 expert-labeled
  failure windows from production Android-service logs. Section 6.1
  explains why the underlying production data cannot be made public.
  It addresses log-line evidence selection, rather than matched
  dependency perturbations.
- [LogDx-CI](https://arxiv.org/abs/2605.28876) (Qin, 2026), already listed
  in the November notes; verified Section 7 describes the public
  artifact for 35 real CI cases and log reduction comparisons. Its
  diagnosis rubric and CI domain differ from exact Spark event-ID
  paired sensitivity. Cite in the manuscript as complementary work,
  without treating the datasets or accuracy metrics as interchangeable.
