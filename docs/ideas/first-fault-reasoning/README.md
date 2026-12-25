# First-fault reasoning (idea note)

When a distributed job fails, the line that started it is often quiet and early, while its consequences are loud and repeated. An AI that triages failures from logs is only useful if it follows the chain of events back to that first line. This note describes a reusable way to test that, and where the cost of log-based diagnosis actually goes. FirstFault (`projects/firstfault/`) is the first application, on Spark-on-YARN incidents; the method is meant to carry over to other systems.

![Does an AI diagnosis follow the cause, or the noise?](diagram.svg)

## The problem

- One fault, many symptoms. An executor killed for memory produces one warning; every task that tried to read its output then logs a fetch failure, and the driver retries the stage. Counting errors blames the fetch failures.
- Engineers lose time chasing the loud symptom, and teams want AI to do this triage.
- End-to-end benchmarks report low success rates but say little about *why* an answer was wrong. A model can also reach the right answer for the wrong reason, which only shows up when the incident changes.

## The method: matched versions

Take one incident and rewrite it in controlled ways, each with a known expected effect on the diagnosis:

| The answer should change | The answer should stay the same |
|---|---|
| **Order swap**: a different fault now happens first | **Red herring**: one harmless early error is added |
| **Link swap**: the failed data came from a different machine | **Flood**: the loud symptom is repeated many times |
| **Missing evidence**: the causal lines are removed, so the right answer is "can't tell" | **Rename / reword**: new host names and log wording |

A diagnosis that follows the cause moves in the left column and holds in the right one. A diagnosis that follows the noise does the opposite. Scoring the pairs, not single answers, separates the two. Gold answers come from how each version was built, not from reading the logs afterwards. Simple rule baselines (first error, loudest line, most repeated line) and a word-count "cheat detector" show which tests a shortcut can pass.

## Where the cost goes

Measured on FirstFault's synthetic development incidents (250 items, no model calls; `python scripts/measure_input_size.py`):

- **A diagnosis needs little of the log.** The first fault plus the lines that support it are a median 6% of the lines in an incident (mean 11%). The rest is repetition and routine chatter.
- **Restructuring alone saves nothing.** Rendering the logs as one merged timeline plus known data links is 1.5% *longer* than the plain timeline; one block per machine is 5% shorter.
- **So the lever is filtering before the model**, and the risk is a filter that drops the quiet first fault. The "missing evidence" test is the check for that: run it on the filtered input and the model should either still find the fault or say it can't tell.

Synthetic incidents are cleaner than real ones, so treat 6% as an upper bound on what a filter could safely drop. Real savings need measuring on real logs.

## Hypotheses worth testing (no results yet)

1. Models anchor on the loudest or most repeated error, so they fail order swaps and floods more than the other tests.
2. Giving the model explicit data links ("block X was written by executor 7") helps most on link swaps.
3. Asking for the supporting log lines, and allowing "can't tell", reduces confident wrong answers on missing evidence.
4. A line filter can cut input size by a large factor without losing the first fault, but only if it keeps rare, early, low-severity lines, not just errors.

## Where else this applies

Anything where a quiet cause precedes loud symptoms:

- Kubernetes: an OOM-killed pod followed by readiness-probe failures and restarts across dependents.
- Kafka or other streaming systems: a broker or disk problem followed by consumer lag and rebalances.
- Databases: a slow disk or lock followed by timeouts in every client.
- CI pipelines: a flaky dependency download followed by dozens of test failures.
- AI agent traces: an early wrong tool result followed by a long, confident wrong plan.

To apply it to a new system:

1. Write down 2–3 failure stories per cause family, with log wording taken from the system's source code.
2. Build each incident from a seed so the gold first fault and cause are known by construction.
3. Generate the six matched versions plus normal runs with no failure.
4. Run the rule baselines and the cheat detector first. If a shortcut passes an answer-changing test, fix the generator before running any model.
5. Score pairs, and report "moved when it should" and "held when it should" separately.

## Closest prior work

See [`projects/firstfault/related_work.md`](../../../projects/firstfault/related_work.md) for the full list and links. In short: root-cause benchmarks such as OpenRCA, RCAEval and recent microservice datasets score final answers in natural incidents; studies of agent failures (Riddell et al.; Kim et al.) observe symptom-as-cause errors, anchoring and temporal misordering, but in natural incidents rather than with controlled changes; and log-reduction work on CI failures (LogSieve, LogDx-CI) studies cost and how shrinking logs changes a diagnosis. Whether the matched-version approach is new for system diagnosis is still to be confirmed against the closest papers in full.

## Status

FirstFault has the generator, scoring, baselines, validation gate and model harness built. No model has been evaluated yet; first runs use two small open-weight models.
