# Contributing to FirstFault

Thanks for helping. FirstFault is meant to grow: more failure stories, more kinds of matched change, more models, real logs, and eventually other distributed systems ([ROADMAP.md](ROADMAP.md)). This guide covers the rules that keep results trustworthy and how to make the most common kinds of change.

## Ground rules

These protect the reported results. A pull request that breaks one will be asked to change.

1. **Public data and open-source software only.** No private, proprietary or customer data, including redacted copies.
2. **Never commit data.** `data/` and `runs/` are git-ignored. Generators rebuild everything from a seed; downloads go through `scripts/`. Release datasets and saved model replies as release assets, not commits.
3. **Never commit secrets.** API keys come from environment variables. The gitleaks pre-commit hook and CI scan every change.
4. **Tune on the development split only.** Prompts and methods are never adjusted after looking at test results.
5. **The v1 test set is frozen.** `tests/test_frozen_test_set.py` checks that it regenerates byte for byte. New stories and fixes go into new splits.
6. **Every reported number is recomputable** from a saved prediction file by a script in the repository. Never type a number into a table by hand.
7. **Synthetic data says so:** every generated incident carries `synthetic` in its `meta`.
8. **Pre-registration is append-only.** Never edit `preregistration.md` above its Amendments section; add a dated amendment, or write a new pre-registration for a new test run.
9. **Fault injection only on machines you own or are explicitly authorized to test.** Never on shared or production systems.

## Set up

```bash
git clone https://github.com/knkarthik01/firstfault.git && cd firstfault
python -m venv .venv && source .venv/bin/activate
python -m pip install -e ".[dev,baselines,charts]"
pre-commit install          # gitleaks and basic file checks on every commit
make test && make gate      # both must pass before you open a pull request
```

## How to make a change

1. For anything bigger than a fix, open an issue first so the design can be agreed before the work.
2. Branch from `main`, make the change with tests, and run `make test` and `make gate`.
3. If the change is a choice someone might later ask "why?" about, add a decision record in `docs/decisions/` ([template](docs/decisions/TEMPLATE.md)).
4. Open a pull request and fill in its checklist.

Commit messages: imperative mood, a short subject line, and the *why* in the body when it isn't obvious.

## Common extensions

### Add a failure story

A story is one way a failure unfolds, such as "YARN kills an executor for memory". Each cause family has two today, one for development and one for test.

1. Add any new log lines to `projects/firstfault/firstfault/messages.py`. Each entry records where its wording comes from (`spark-3.5.3:<file>:<line>`, `hadoop-3.3.6:<file>:<line>`), or `modeled:` if it could not be checked.
2. Write `t_<name>(rng) -> Plan` in `generator.py`, following an existing story such as `t_mem_yarn`. Mark each event's role (`fault`, `precursor`, `symptom`, …), group lines that report the same fault event, record the data links, and list which matched changes apply.
3. Register it in `TEMPLATES` and `FAMILY`. Put it in the development list or a new test split, never in `TEST_TEMPLATES` (that is the frozen v1 set).
4. Run the gate on the split that contains it. The structure oracle must score 100% on every test type, and the text-only rule program S1 should too; if not, the labels or the story are wrong.

### Add a kind of matched change

1. Define it in `projects/firstfault/TASK_SPEC.md`: what changes, and whether the right answer should move or stay.
2. Implement it in `generator.py` next to `order_swap` and `red_herring`. It must leave unrelated lines alone and update the gold answer as it builds the version.
3. Wire it into a new split builder (as `firstfault/kc.py` does) or behind a parameter that is off by default. Code that draws random numbers on the v1 build path changes the frozen test set, and the frozen-set test will fail.
4. Add scoring, gate checks and tests.

### Run a new model

No code change is needed for any model behind an OpenAI-compatible server (vLLM, Ollama, LM Studio):

```bash
python -m firstfault.harness --split dev --model openai:<model-id> --base-url http://localhost:8000/v1 --out runs/models/<name>-dev
python -m firstfault.analyze runs/models/<name>-dev --out runs/analysis/<name>-dev
```

`--model anthropic:<model-id>` uses the Anthropic API (`ANTHROPIC_API_KEY` from the environment). Use `--estimate` with `--price-in` and `--price-out` to see the cost before a run. A new provider goes in `make_model` in `harness.py`. The harness refuses the frozen test split; a new test run needs its own pre-registration.

### Add a baseline

Write a function from `Incident` to `Answer` in `baselines.py`, add it to the gate's list in `gate.py`, and say in the docstring what it reads. A baseline that reads hidden structure (as the oracle does) must be labeled as privileged and kept out of the surface-rule checks.

### Add a real-log adapter

`firstfault/spark_logs.py` (real Spark executor and YARN logs) and `firstfault/hadoop.py` (Loghub Hadoop jobs) show the pattern: parse raw logs into the shared incident format, propose a gold answer from the injection record, and flag every proposed answer for human confirmation. Raw logs stay out of the repository.

### Improve the docs

Plain language; define any term a non-specialist wouldn't know. Docs that describe status (README, PLAN, ROADMAP) should be updated in the same pull request as the change they describe.

## AI-assisted contributions

Welcome. You are responsible for every line you submit, as if you had written it yourself. Say in the pull request description which parts an AI tool drafted and how you checked them. Agents working in the repository should read [AGENTS.md](AGENTS.md).

## Conduct and security

This project follows the [Code of Conduct](CODE_OF_CONDUCT.md). Report security issues privately as described in [SECURITY.md](SECURITY.md), not in public issues.

By contributing, you agree that your contributions are licensed under the [Apache License 2.0](LICENSE).
