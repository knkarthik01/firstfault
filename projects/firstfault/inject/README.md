# Real faults on a Spark-on-YARN cluster

The next validation step: inject one known fault into a real Spark job, collect its logs, and ask whether the models' behavior on synthetic incidents carries over. Ground truth comes from the injection record, not from reading the logs afterwards. The YARN kit is written but **not yet run**. It needs a cluster you control, such as a laptop Docker cluster, a lab cluster or a personal cloud account. Only inject faults into machines you own or are explicitly authorized to test, never shared or production systems (AGENTS.md). A one-machine pilot without YARN has run (`local_cluster.py`, below; decision 0013).

## What is here

| File | What it does |
|---|---|
| `workload.py` | A small shuffle-heavy PySpark job with two stages, slow enough to inject into. `--hog-mb` makes one python worker exceed its container's memory |
| `faults.json` | The injection matrix and the cause each fault should produce under TASK_SPEC's rules |
| `inject.py` | Submits the workload, injects one fault on one worker at a set delay, then collects the driver log, `yarn logs` and the NodeManager logs. It also writes `manifest.json`, which says what was injected, where and when |
| `local_cluster.py` | The pilot: a JVM-only shuffle job on Spark's `local-cluster[3,1,1024]` master (three real executors on one machine, no YARN), one injected fault per run (none, SIGTERM, SIGKILL, dropped or rejected packets, out of heap, full disk). Writes `driver.log`, `executors/<id>.log` and `manifest.json` |
| `../firstfault/spark_logs.py` | Turns a run folder into a FirstFault incident with a proposed gold answer (`python -m firstfault.spark_logs <run>`); `--summary <dir>` also scores R1, R2 and S1 on every run |

## The matrix

| Fault | How | Cause the task's rules give |
|---|---|---|
| normal | nothing injected | `no_fault` |
| memory_limit | the workload allocates past the container limit; YARN kills it | `memory` |
| sigterm | `pkill -TERM` an executor | `process_lost` |
| kill_executor | `pkill -KILL` an executor | `process_lost` if YARN logs why (exit 137, external signal), else `cant_tell` |
| disk_full | fill the YARN local dir with `fallocate` | `disk` |
| network_delay | `tc netem` delay longer than `spark.network.timeout` | `network` |
| shuffle_service_down | `iptables` rejects port 7337 with the external shuffle service on | `storage_service` (decision 0011) |

## Steps

1. Write `cluster.json` (see the docstring in `inject.py`). Check that `spark-submit --master yarn workload.py` succeeds with no fault.
2. Run each fault 10 times with different seeds, which pick different target workers: `python inject/inject.py --cluster cluster.json --fault sigterm --seed 3 --out runs/real/sigterm-003`.
3. Convert each run: `python -m firstfault.spark_logs runs/real/sigterm-003`. Look at the proposed first fault and cause, and correct `incident.jsonl` by hand where the logs disagree with the injection. An injection can be recovered from, miss the critical path, or leave no line at all. Keep those runs and record why (OPERATIONS.md, "Validate transfer in stages").
4. Write a pre-registration for the real-log run. It should cover the same models, prompts and formats as the test run, and report per fault type. Then run the harness on the confirmed incidents.

## Limits to state when reporting

- Spark's default log format has one-second timestamps. Lines from different machines within the same second keep their file order, not their true order.
- The adapter keeps the first line of a stack trace and counts the rest.
- Real incidents carry no link facts, so F3 needs the facts reconstructed from the event log (block locations), or F3 is left out.

## The one-machine pilot (Nov 22)

```bash
pip install pyspark==3.5.3        # its own environment; Java 17 or 21
for f in normal sigterm kill_executor network_drop refused oom disk_full; do
  python inject/local_cluster.py --fault $f --out runs/real-local/$f-1     # network_drop, refused, disk_full need root
done
python -m firstfault.spark_logs runs/real-local/*-1 --summary runs/real-local
```

What it showed (report Table 17; proposed answers not yet confirmed by a person):
- The chains are real and match the generator's shape: a fault, `Lost executor N`, then `FetchFailed` and `Failed to get block(s) from`.
- Spark 3.5 also reports `ExecutorDeadException ... remote executor ... is dead` on these fetches, a wording the generator never writes.
- Dropped packets show up as `Connection ... has been quiet for 8000 ms ... Assuming connection is dead`, not "timed out". The adapter's network signature includes it.
- `Still have 1 requests outstanding when connection ... is closed`, a line the benchmark uses as harmless noise, appears inside a real network failure.
- Harmless start-up lines contain cause words (`DiskBlockManager: Created local directory`), so S1, perfect on the benchmark, misses six of seven runs. The first-error and loudest-line rules get four and five.
- Spark logs local time. `manifest.json` records `log_utc_offset_s`, and the adapter groups all matching lines in the first second, because whole-second timestamps cannot order them.
