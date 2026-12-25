# AGENTS.md

Instructions for AI coding agents (and people) working in this repository. Humans should start with [README.md](README.md) and [CONTRIBUTING.md](CONTRIBUTING.md); this file is the short, strict version.

## What this is

FirstFault: a benchmark that tests whether language models find the first fault in distributed-job logs by following event order and data links, or by reacting to the loudest errors. Synthetic Spark-on-YARN incidents in matched versions; a validity gate; a model harness; a pre-registered analysis; a paper. Long-term direction: diagnosis, then repair, of distributed systems ([ROADMAP.md](ROADMAP.md)).

Read before changing anything substantive: [`projects/firstfault/TASK_SPEC.md`](projects/firstfault/TASK_SPEC.md) (exact definitions) and [`projects/firstfault/PLAN.md`](projects/firstfault/PLAN.md) (design and status).

## Commands

```bash
python -m pip install -e ".[dev,baselines,charts]"   # Python >= 3.10
make test        # python -m pytest -q; run before every commit
make gate        # build the benchmark (seed 388) and run the validity checks
make demo        # local walkthrough, no model calls
make charts      # re-score saved predictions and draw charts
```

All generated output goes under `runs/` (git-ignored).

## Hard rules

- No private, proprietary or customer data or knowledge. Public datasets and open-source software only. If a task would need internal information, stop and say so.
- Never commit data. `data/` and `runs/` are git-ignored; generators rebuild from a seed; downloads go through `scripts/`.
- Never commit secrets. API keys come from environment variables. The gitleaks pre-commit hook and CI must pass.
- Never edit `projects/firstfault/preregistration.md` above its Amendments section. Append dated amendments only.
- Never tune prompts or methods on the test split. Dev split only.
- Never change the frozen v1 test set. `tests/test_frozen_test_set.py` must keep passing; new stories and variants go into new splits, and must not draw random numbers on the v1 build path.
- Every reported number must be recomputable from a saved prediction file by a script in the repo. Never type numbers into tables or docs by hand without saying where they come from.
- Synthetic data is always labeled `synthetic` in its `meta`.
- Fault injection (`projects/firstfault/inject/`) runs only on machines the user owns or is explicitly authorized to test.

## Layout

- `core/sysreason/`: shared, project-agnostic code. It must not import from `projects/`.
- `projects/<name>/`: one self-contained project each (today: `firstfault`), depending only on `core/`.
- `projects/firstfault/firstfault/`: `generator` (stories and matched changes), `messages` (log wording with source references), `scoring`, `baselines`, `gate`, `harness` (runs a model), `analyze`, `kc` (known-cause split), `spark_logs` and `hadoop` (real-log adapters), `report_assets` (paper tables and figures).
- `docs/decisions/NNNN-*.md`: one record per significant choice. Add a new file to reverse one; don't rewrite old ones.
- `tests/`: pytest, run in CI on Linux and Windows.

## Where common changes go

| Task | Files |
|---|---|
| New failure story | `messages.py` (wording + source), `generator.py` (`t_<name>`, `TEMPLATES`, `FAMILY`), a non-frozen split |
| New matched change | `TASK_SPEC.md`, `generator.py` or a new split builder like `kc.py`, `scoring.py`, `gate.py`, tests |
| New model provider | `harness.py` (`make_model`) |
| New baseline | `baselines.py`, `gate.py` |
| Real logs | `spark_logs.py`, `hadoop.py`, `inject/` |
| Paper numbers | `analyze.py`, `report_assets.py`; never edit generated tables |

## Conventions

- Python >= 3.10, standard library first. Add a dependency only when needed, under an optional extra in `pyproject.toml`.
- Plain language in docs; define any term a non-specialist wouldn't know. Update status docs in the same change.
- Commit messages: imperative mood, a short subject line, the *why* in the body when it isn't obvious.
- Commits carry the human contributor as author. Don't add AI co-author or session trailers; describe AI assistance in the pull request description instead.
