# 0014. Public release as its own repository

2026-12-23. Proposed by Karthik; accepted 2026-12-25, when the repository went public.

1. **The question.** v1 is finished: the benchmark, the pre-registered test run, the exploratory follow-ups and the paper. Releasing it lets others check the results and extend the work, which is the point of the long-term plan ([ROADMAP.md](../../ROADMAP.md)).
2. **Decision.** Release a clean snapshot as a new repository, `firstfault`, in a single commit, as planned in 0001 ("a separate clean repo per paper"). The development history stays private.
   - **License:** Apache-2.0 for code and documentation; CC BY 4.0 for released synthetic datasets (NOTICE). This applies the licenses planned in 0002.
   - **Left out:** a few files that served only the first report (planning notes and a packaging script). No result, method or code path depends on them.
   - **Unchanged:** the generator, the frozen v1 test set and its hash, the prompts, the pre-registration, the analysis code, and every reported number.
   - **Added:** documentation for new readers and contributors (README, ROADMAP, CONTRIBUTING, AGENTS.md, llms.txt), community files (code of conduct, security policy, citation, templates), and the paper's PDF next to its source.
   - **Notebooks** clone the public repository; a token is needed only to run a private fork.
3. **Still to release later.** The test run's saved model replies, as a release asset rather than a commit (data is never committed), so every model number can be recomputed by anyone.
4. **Unchanged rules.** Public data and open-source software only; no private or customer data; fault injection only on machines the user controls.
