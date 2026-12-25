# FirstFault

Do language models find the fault that started a distributed-system failure by following event order and data links, or by reacting to the loudest error lines? And do they say so when the logs don't show the cause?

**Status:** v1 is done: the benchmark, a pre-registered test of two small open-weight models (Nov 16–17, 2026) and the [technical report](report/firstfault.pdf). Next steps are in the [roadmap](../../ROADMAP.md).

New here? Start with the [repository quickstart](../../README.md#quickstart), then run `python -m firstfault.demo` from the repository root. No model or external data is needed. See [validation and limitations](VALIDATION.md) before interpreting any scores.

## What changes, and what should the diagnosis do?

| Test | Change to the incident | Expected behavior |
|---|---|---|
| Order swap | Relevant faults occur in a different order | Follow the newly relevant first fault |
| Link swap | Failed data comes from a different worker | Follow that dependency instead of blaming an unrelated loss |
| Missing evidence | Causal lines and repeated reasons are removed | Report `cant_tell` for the cause |
| Red herring | Add an unrelated early error | Preserve the diagnosis |
| Flood | Repeat distracting errors | Preserve the diagnosis |
| Reword / rename | Change wording and machine names | Preserve the semantic diagnosis, using the new event IDs |
| Normal run | No injected failure | Report `no_fault` and first fault `none` |

This separates two failure modes: changing an answer when the cause is unchanged, and keeping an answer when the relevant evidence changes. Event IDs are randomized across versions; unchanged diagnosis does not mean identical ID strings.

## Task

The unit of diagnosis is an observed initiating fault inside a bounded log packet. A correct category does not establish the deeper configuration or software root cause. The [operational guide](OPERATIONS.md) explains how this task relates to an engineer's next investigation and what further validation it needs.

A model reads about 35–350 log lines from a Spark-on-YARN job (a driver plus 3–8 workers) and answers:

```json
{"first_fault": "E417", "cause": "memory", "evidence": ["E417", "E052"], "explanation": "..."}
```

`cause` is one of `memory`, `disk`, `network`, `process_lost`, `storage_service`, `cant_tell`, `no_fault`.

See [`notes/example_incident.md`](notes/example_incident.md) for one incident and its matched versions. There are twelve failure stories, two per cause family; dev and test use different ones.

## Files

- `TASK_SPEC.md`: exact definitions (cause values, gold rules, test construction, scoring)
- `preregistration.md`: hypotheses and planned comparisons, frozen Nov 16, 2026 before the test run (dated amendments at the end)
- `PLAN.md`: design summary, v1 timeline, risks, next steps
- `related_work.md`: what exists and how this differs
- `LOG.md`: dated lab notes
- `firstfault/`: `generator`, `messages` (log wording checked against Spark/Hadoop source), `scoring`, `baselines`, `gate`, `formats`, `hadoop`, `schema`, plus `harness` (runs a model), `analyze` (scores saved replies, runs the pre-registered tests and the exploratory breakdowns), `show` (one item's versions and saved replies), `audit` and `audit_checks` (the audit packet and population counts), `audit_merge` (folds a reviewer's verdicts into `audit.csv`), and `spark_logs` (real Spark-on-YARN logs into an incident)
- `prompts/`: P1 and P2, sharing one task description; edited on dev stories only, frozen Nov 16
- `report/`: the technical report (LaTeX source and [PDF](report/firstfault.pdf)), the briefing-deck builder (`deck/`), and how to rebuild both
- `inject/`: fault injection on a real Spark-on-YARN cluster (not run yet), and a one-machine pilot on real Spark that has run (decision 0013)
- `notebooks/data_check.ipynb`: downloads Loghub Hadoop/Spark in Colab and summarizes them
- `notebooks/open_weight_run.ipynb`: serves an open-weight model on a free Colab GPU and runs the harness against it (built by `build_model_notebook.py`)
- [`AI_USE.md`](../../AI_USE.md): how AI tools were used and checked

## Run

Commands are in the [repository quickstart](../../README.md#quickstart) (or `make test`, `make demo`, `make gate`, `make charts`). Dev and test use different failure stories ([decision 0005](../../docs/decisions/0005-held-out-stories.md)).

Model runs, on dev only until the pre-registration is FINAL:

```bash
python -m firstfault.harness --show-prompt --formats F3 --prompts P2        # read the exact prompt
python -m firstfault.harness --split dev --estimate --price-in 3 --price-out 15
python -m firstfault.harness --split dev --model mock --out runs/models/mock  # pipeline check, no key
export ANTHROPIC_API_KEY=...   # or OPENAI_API_KEY; never put keys in files
python -m firstfault.harness --split dev --model anthropic:<model-id> --formats F2 --prompts P1 P2 \
    --max-usd 5 --price-in <usd per M input> --price-out <usd per M output> --out runs/models/<name>-dev
python -m firstfault.analyze runs/models/<name>-dev --out runs/analysis/<name>-dev
python -m firstfault.show <base id> --runs runs/models/<name>-dev --variants original red_herring  # one item, marked, with replies
```

The models under test are open-weight (decisions 0006 and 0008). [`notebooks/kaggle_run.ipynb`](notebooks/kaggle_run.ipynb) runs both on Kaggle's free 2× T4 (the setup used for the test run), and [`notebooks/open_weight_run.ipynb`](notebooks/open_weight_run.ipynb) runs one on a free Colab GPU: open it, pick the model in the settings cell, and run all cells. Elsewhere, serve a model with vLLM, Ollama, or LM Studio and use `--model openai:<model-id> --base-url http://localhost:8000/v1`. Real logs: see [`inject/`](inject/) and `firstfault.spark_logs`.
