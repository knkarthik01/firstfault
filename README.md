# FirstFault

**Does an AI diagnosis follow the cause of a failure, or the noise around it?**

[![ci](https://github.com/knkarthik01/firstfault/actions/workflows/ci.yml/badge.svg)](https://github.com/knkarthik01/firstfault/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Paper](https://img.shields.io/badge/paper-PDF-b31b1b.svg)](projects/firstfault/report/firstfault.pdf)

When a distributed job fails, the event that started it is usually one quiet line, buried under hundreds of loud symptoms. FirstFault is a benchmark that tests whether a language model finds that first line by following event order and data dependencies, or just blames the loudest error. It rewrites each incident in matched versions that change exactly one thing, and checks whether the model's answer moves when it should and holds still when it should not.

**Status (v1, December 2026).** The benchmark, a pre-registered evaluation of two small open-weight models on 1,504 held-out items, and the [paper](projects/firstfault/report/firstfault.pdf) are done. The benchmark generator, gate and scoring run on a laptop without a GPU, API key or cluster; reproducing the original model inference needs suitable compute. Where this goes next, from real clusters to automatic repair, is in the [roadmap](ROADMAP.md).

**Research v2 review checkpoint (December 25, 2026).** Start with the [review results](projects/firstfault/report/REVIEW_RESULTS.md) and [rebuild instructions](projects/firstfault/report/README.md#december-review-checkpoint). The November raw replies were recovered and rescored; the December supplement adds known-cause and task/stage pairs, quantized model feasibility pilots, repeated public CI Spark/YARN traces and a Hadoop parsing audit. The v1 manuscript retains the original November results, with updated related work. The December evidence is an exploratory follow-up, not part of the v1 preprint. Full-size GPU results, independent engineer review, and public artifact release remain pending. Additional hosted-model experiments are tracked on a [separate research branch](https://github.com/knkarthik01/firstfault/tree/research/hosted-reasoning-cohort).

[Quickstart](#quickstart) · [Results](#what-v1-found) · [How it works](#how-it-works) · [Repository map](#repository-map) · [Extend it](#extend-it) · [Roadmap](ROADMAP.md) · [For AI agents](AGENTS.md) · [Glossary](#glossary)

## Why this matters

- **On-call engineers** lose time on the loud symptom. One executor dies, and every machine that needed its data then logs a fetch failure.
- **AI agents** are now handed these logs. Published studies find they often blame the symptom instead of the source.
- **Automatic repair** is only as good as the diagnosis it acts on. A model that cannot say "the logs don't show the cause" will fix a cause it made up.
- **Cost.** Every wrong guess costs engineer time, compute and tokens. The long-term metric here is *cost per correct cause* ([roadmap](ROADMAP.md#the-north-star-cost-per-correct-cause)).

## What v1 found

Two small open-weight models (Qwen3-4B and Phi-4-mini), two prompts and three input formats, on 1,504 test items built from failure stories never used to develop the prompts. Hypotheses and analyses were [pre-registered](projects/firstfault/preregistration.md) before the test run.

| Change to the incident | What a cause-following model should do | What the models did |
|---|---|---|
| One harmless error line added | Keep the diagnosis | Accuracy fell 10–13 points |
| The loud symptom repeated ×10–150 | Keep the diagnosis | Accuracy fell 10–16 points |
| Harmless edits of any kind | Keep the diagnosis | 45–73% of diagnoses changed |
| Another fault now comes first, or the data came from another machine | Follow the new first fault | Right on both versions for only 0–3% of incidents |
| The causal evidence deleted | Say `cant_tell` | Named a specific cause in 74–100% of valid answers |

A short rule program that reads only the log text solves every item, so the right answers are fully determined by what the model sees. Simple keyword rules beat both models on unmodified incidents, which shows why accuracy on unmodified incidents alone overstates how well a model follows the cause. These results describe two small models on synthetic logs, not every model; the [paper](projects/firstfault/report/firstfault.pdf) has the full tables, intervals and limits.

## How it works

A worker runs out of memory and is killed. Another worker can't fetch the shuffle output it had written, and the driver logs fetch failures and retries the stage. Counting errors blames the fetch failure and misses the earlier memory kill. FirstFault asks for the first fault, its cause, and the event IDs that support the answer, then checks whether that answer follows the evidence across matched versions of the incident.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 440, "nodeSpacing": 28, "rankSpacing": 36}}}%%
flowchart TB
    subgraph S1["① In the cluster: YARN kills one executor, and three logs tell the story"]
        direction TB
        K["<b>[E245] 01:21:26 · host16 · NodeManager · WARN</b><br/>Container … is running … beyond the 'PHYSICAL'<br/>memory limit. … Killing container.<br/><b>← the first fault · cause: memory</b>"]
        L["<b>[E146] 01:21:27 · driver · ERROR</b><br/>Lost executor 2 on host16:38564: Container killed<br/>by YARN for exceeding physical memory limits …<br/><b>[E806]</b> INFO Shuffle files lost for executor: 2"]
        F["<b>[E759] 01:21:29 · host8 · executor · ERROR</b><br/>Failed to get block(s) from host16:38564:<br/>Connecting to host16 … timed out (120000 ms)<br/><i>in a real job every reader logs this: loud, but not the cause</i>"]
        V["<b>[E130] 01:21:29 · driver · INFO</b><br/>Marking ResultStage 2 … as failed due to a fetch<br/>failure from ShuffleMapStage 1 …<br/><b>[E391]</b> Resubmitting ShuffleMapStage 1 and ResultStage 2<br/><i>what the user sees: the stage reruns</i>"]
        K --> L --> F --> V
        F -. "known fact: the block<br/>host8 needed was<br/>written by executor 2" .-> K
    end

    subgraph S2["② FirstFault rewrites it into matched versions · built"]
        direction TB
        B["<b>Base incident</b> · 35–350 lines · driver + 3–8 workers<br/>gold answer recorded as it is built, not read off the logs"]
        subgraph CH["The answer should change"]
            direction TB
            O["<b>Order swap</b><br/>the fetch fails 30–45 s before the kill,<br/>while host16 is healthy → new first fault"]
            LS["<b>Link swap</b><br/>the block came from a healthy executor;<br/>the kill explains nothing → new first fault"]
            M["<b>Missing evidence</b><br/>kill lines deleted, reasons blanked<br/>→ cause: cant_tell"]
        end
        subgraph ST["The answer should stay"]
            direction TB
            H["<b>Red herring</b><br/>one harmless WARN or ERROR<br/>3–20 s before the fault"]
            FL["<b>Flood</b><br/>the fetch failure repeated<br/>×10, ×50, or ×150"]
            R["<b>Rename / reword</b><br/>new hosts and executor IDs,<br/>another Hadoop version's wording"]
        end
        B ~~~ CH ~~~ ST
    end

    G["<b>Gate before any model run · built</b><br/>a structure oracle solves 100%<br/>simple rules fail where they should<br/>where the answer should change, word counts alone<br/>can't beat guessing the commonest cause"]

    subgraph S3["③ Two models answer · run Nov 16–17, 2026"]
        direction TB
        IN["<b>Input</b><br/>F1 per-machine logs<br/>F2 one merged timeline<br/>F3 timeline + known facts"]
        PR["<b>Prompt</b><br/>P1 answer directly<br/>P2 list key events<br/>in order first"]
        A["<b>Answer</b><br/>first_fault: E245<br/>cause: memory<br/>evidence: E245, E806, E759"]
        IN --> A
        PR --> A
    end

    subgraph S4["④ Score · built"]
        direction TB
        J["<b>Joint correct</b><br/>first fault in the gold<br/>group, and the right cause"]
        X["<b>Across versions</b><br/>moved when it should?<br/>held when it should?"]
        EV["<b>Evidence</b><br/>one cited line for<br/>each causal step?"]
        J --> X
        J --> EV
    end

    RL["<b>⑤ Next: real faults · not run yet</b><br/>faults injected on a Spark-on-YARN cluster (inject/),<br/>then public Hadoop jobs with injected faults (Loghub)"]

    subgraph BOT["Evaluation on test stories only · prompts are tuned on dev stories"]
        direction LR
        S3 --> S4
    end
    S1 --> S2 --> G --> BOT --> RL

    classDef fault fill:#fde2e1,stroke:#b42318,color:#3b0d0c,stroke-width:2px
    classDef symptom fill:#fff3d6,stroke:#b7791f,color:#3d2a05
    classDef change fill:#dbe7fe,stroke:#2563eb,color:#0b1f4d
    classDef stay fill:#d5f0ec,stroke:#0f766e,color:#06302b
    classDef neutral fill:#eef0f3,stroke:#64748b,color:#1f2937
    classDef planned fill:#ffffff,stroke:#64748b,color:#1f2937,stroke-dasharray:5 4
    class K fault
    class L,F symptom
    class V,B,G,J,X,EV neutral
    class O,LS,M change
    class H,FL,R stay
    class IN,PR,A neutral
    class RL planned
    style S1 fill:none,stroke:#94a3b8
    style S2 fill:none,stroke:#94a3b8
    style S3 fill:none,stroke:#94a3b8
    style S4 fill:none,stroke:#94a3b8
    style BOT fill:none,stroke:#cbd5e1,stroke-dasharray:2 3
    style CH fill:none,stroke:#2563eb
    style ST fill:none,stroke:#0f766e
```

Red marks the first fault, amber the symptoms. Blue versions should change the answer; teal ones should not. Dashed boxes are not built yet. The log lines come from one generated incident (test story `mem_yarn`, background lines cut); their wording is checked against Spark 3.5.3 and Hadoop 3.3.6 source. The full incident and its versions are in the [worked example](projects/firstfault/notes/example_incident.md).

This is a behavioral evaluation: it shows what a model's answers follow, not what reasoning happens inside it.

## Quickstart

Requires Python 3.10+. No API key, GPU, Spark cluster or external dataset.

```bash
git clone https://github.com/knkarthik01/firstfault.git
cd firstfault
python -m venv .venv && source .venv/bin/activate      # Windows: .\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,baselines,charts]"
python -m firstfault.demo          # one incident, a changed dependency and an unrelated error, side by side
python -m pytest -q                # the test suite
make gate                          # build the benchmark and check it (oracle, rules, cheat detector)
make charts                        # re-score saved predictions and draw the charts
```

Open `runs/demo/walkthrough.md` first. Everything generated stays under the git-ignored `runs/`.

| Output | What to look at |
|---|---|
| `runs/demo/walkthrough.md` | What changed, the expected behavior, and the rule baselines' answers |
| `runs/gate/report.md` | Each validity check and whether it passes |
| `runs/gate/manifest.json` | Seed, dataset hash, checks, and split |
| `runs/gate/predictions.jsonl` | Saved baseline answers that the charts are re-scored from |

To run a model, serve it with any OpenAI-compatible server (vLLM, Ollama, LM Studio) and point the harness at it; see [the project README](projects/firstfault/README.md#run). The [Kaggle](projects/firstfault/notebooks/kaggle_run.ipynb) and [Colab](projects/firstfault/notebooks/open_weight_run.ipynb) notebooks run open-weight models on free GPUs.

## Benchmark checks

![Joint accuracy of simple rules and a privileged structure oracle on synthetic incidents](docs/figures/baseline_accuracy.svg)

Before any model is tested, the benchmark must pass a gate: a structure oracle solves 100% of items, simple rules fail where they were designed to fail, and a bag-of-words "cheat detector" cannot beat guessing the most common cause on the tests where the answer should change. R5 (earliest error, always `cant_tell`) scores 74% on order swaps alone but 0% when the original must also be right, which is why answer-changing tests are scored in pairs. These are checks on the benchmark, not model results. See the [gate report](projects/firstfault/notes/gate_report.md) and the [validation guide](projects/firstfault/VALIDATION.md).

## Repository map

| Path | What it is |
|---|---|
| [`projects/firstfault/`](projects/firstfault/) | The benchmark: generator, scoring, baselines, gate, model harness, analysis |
| [`projects/firstfault/TASK_SPEC.md`](projects/firstfault/TASK_SPEC.md) | Exact definitions: causes, gold rules, test types, scoring |
| [`projects/firstfault/preregistration.md`](projects/firstfault/preregistration.md) | Hypotheses and planned comparisons, frozen Nov 16, 2026 before the test run |
| [`projects/firstfault/report/`](projects/firstfault/report/) | The paper (LaTeX source and PDF) and how to rebuild it |
| [`projects/firstfault/inject/`](projects/firstfault/inject/) | Fault injection on real Spark clusters (the next validation step) |
| [`projects/firstfault/LOG.md`](projects/firstfault/LOG.md) | Dated lab notes, including what went wrong and how it was fixed |
| [`core/sysreason/`](core/sysreason/) | Shared, project-agnostic code (events, statistics) for future projects such as fault injection and repair |
| [`docs/decisions/`](docs/decisions/) | One short record per design decision, and why |
| [`docs/ideas/`](docs/ideas/) | The matched-version method, written to carry over to other systems |
| [`tests/`](tests/) | Automated tests, run in CI on Linux and Windows |

## Extend it

FirstFault is built to grow. The most useful contributions are new failure stories, new kinds of matched change, new models and real-log adapters. [CONTRIBUTING.md](CONTRIBUTING.md) says how to add each one and which checks it must pass. The pre-registered v1 test set is frozen by a test, so new work goes into new splits and never changes reported results.

## Roadmap

1. **Benchmark v2:** run the known-cause split, add a second held-out story per failure family, fix the labels the audit flagged.
2. **Real faults:** inject known faults on real Spark-on-YARN clusters, so ground truth comes from the injection rather than a generator.
3. **More models,** including larger and reasoning models, once costs are scoped, reported as cost per correct cause.
4. **Beyond Spark:** apply the matched-version method to other distributed systems.
5. **An open-source triage tool** that teams can test with FirstFault before trusting it with their logs.
6. **Repair,** checked by rerunning the job after the fix.

Details, status and where to start: [ROADMAP.md](ROADMAP.md).

## For AI agents

Agents working in this repository should read [AGENTS.md](AGENTS.md) first: commands, hard rules, and where common changes go. [`llms.txt`](llms.txt) is a short index of the documentation for language models.

## Glossary

- **First fault:** the earliest log line that directly reports the problem behind the visible failure.
- **Cause:** what that line reports: `memory`, `disk`, `network`, `process_lost`, `storage_service`, or `cant_tell` when the logs don't show it (`no_fault` for normal runs).
- **Matched version (variant):** a copy of an incident with exactly one controlled change and a known effect on the right answer.
- **Paired accuracy:** for changes that should move the answer, a model scores only if it is right on both the original and the changed version.
- **Gold answer:** the correct answer, recorded by the generator as it builds the incident, never read off the logs afterwards.
- **Structure oracle:** a program that reads the generator's hidden structure; it must score 100%, or the labels are wrong.
- **Spark, YARN, executor, shuffle:** Apache Spark runs a job as tasks on executors (worker processes); YARN is the cluster manager that starts and kills their containers; the shuffle is the data one stage writes and the next stage reads from other machines.

## Cite

If you use FirstFault, please cite the paper (citation details in [CITATION.cff](CITATION.cff)):

```bibtex
@misc{subbakrishna2026firstfault,
  title  = {Follow the Cause, Not the Noise: Behavioral Tests for First-Fault Diagnosis in Distributed Job Logs},
  author = {Subbakrishna, Karthik Prabhakar},
  year   = {2026},
  url    = {https://github.com/knkarthik01/firstfault}
}
```

## License, data and conduct

Code and documentation: [Apache-2.0](LICENSE). Released synthetic datasets: CC BY 4.0 ([NOTICE](NOTICE)). Generated data is never committed; it is rebuilt from a seed. Third-party logs are downloaded by scripts and keep their own licenses. Contributors follow the [Code of Conduct](CODE_OF_CONDUCT.md); report security issues as described in [SECURITY.md](SECURITY.md). How AI tools were used to build this repository: [AI_USE.md](AI_USE.md).

This is a personal research project. It uses only public datasets and open-source software, contains no private or customer data, and is not affiliated with or endorsed by any organization.
