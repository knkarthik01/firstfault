# Decisions

One short file per choice someone might later ask "why?" about. To reverse a decision, add a new file; don't edit the old one.

- [0001](0001-one-repo-many-projects.md) One repo; a separate clean repo per paper
- [0002](0002-public-data-and-licenses.md) Public data only; open licenses at release
- [0003](0003-firstfault-scope.md) FirstFault scope
- [0004](0004-task-decisions.md) Task details: baseline R4, normal runs, gold groups
- [0005](0005-held-out-stories.md) Dev/test split by failure story; paired scoring for answer-changing tests
- [0006](0006-open-weight-models.md) Two open-weight models on free GPUs; no API spend
- [0007](0007-cpu-dev-runs.md) CPU dev runs on GitHub Actions for prompt wording only
- [0008](0008-qwen3-4b-and-t4-serving.md) Qwen3-4B replaces Qwen3-8B-AWQ; serving settings for Kaggle's T4s
- [0009](0009-shuffle-service-refusal-rule.md) A refusal on the shuffle service's port stays `cant_tell` for this report
- [0010](0010-hadoop-check-future-work.md) The real-log check on Hadoop is future work
- [0011](0011-shuffle-service-investigation.md) What the 120 shuffle-service items show, and the fix for the next version
- [0012](0012-more-test-stories.md) More failure stories per family, in a second test set
- [0013](0013-review-followups-without-new-model-runs.md) Answering the review without new model runs: decomposition, text-only baseline, known-cause split, real-Spark pilot
- [0014](0014-public-release.md) Public release as its own repository: Apache-2.0, a clean single-commit snapshot

New decisions start from [TEMPLATE.md](TEMPLATE.md).
