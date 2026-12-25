# How AI tools were used

AI assistants helped build this repository. This file says what they did and how their work was checked, because commit metadata does not.

- **Tools.** Claude (Anthropic) and OpenAI Codex, from October to December 2026.
- **What they did.** They drafted most of the code and tests, the documentation, and drafts of the paper, at the author's direction.
- **What the author did.** The research idea, the design decisions, the choice of claims, and review of every change before it was merged. The author is responsible for every claim.
- **What they did not do.** They did not generate the benchmark data: incidents come from deterministic code and a seed, and gold answers come from how each incident is built. They did not produce the results: the answers come from the models under test (Qwen3-4B and Phi-4-mini, from neither company). They saw no private data.
- **How their work was checked.** Tests and the validity gate run in CI on every change. The structure oracle must score 100%. Log wording is traced to Spark and Hadoop source by file and line. Charts and tables are re-scored from saved predictions. Every citation was checked against its source.

Commits are authored under the maintainer's name, including changes an AI tool drafted. The 50-item label audit is so far an AI first pass; the paper says so.

### 2026-12-25 research branch (not merged)

At the author's request, Codex investigated reviewer concerns, drafted
separately versioned benchmark construction changes, implemented bounded
free-compute experiments and re-ran tests. The sprint code and proposed
real-log labels remain subject to the author's review. The author has not
yet completed an independent human label audit; these AI-generated changes
and structural checks are not a substitute for one. No private/customer data
or credentials are included in the branch or artifacts.
