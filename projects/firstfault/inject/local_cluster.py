"""Inject one fault into a real Spark job on a one-machine standalone cluster and collect its logs.

    pip install pyspark==3.5.3            # into its own environment; needs Java 17 or 21
    python inject/local_cluster.py --fault sigterm --out runs/real-local/sigterm-1
    python -m firstfault.spark_logs runs/real-local/sigterm-1

A pilot for the real-log check (decision 0013): Spark's `local-cluster[3,1,1024]` master runs a master, three
workers and three executor JVMs on this machine, so the processes, the shuffle and every log line are real Spark
3.5.3, but there is no YARN (no NodeManager lines, no container kills) and every executor shares one host. The
workload is JVM-only (DataFrame operations, no Python workers): a shuffle of a few million rows whose reduce
stage is slowed so a fault lands between the stages. Faults:

  normal         nothing injected
  sigterm        SIGTERM to executor 1 after the map stage            -> process_lost (it logs RECEIVED SIGNAL TERM)
  kill_executor  SIGKILL to executor 1 after the map stage            -> cant_tell (no reason is logged)
  network_drop   drop packets to executor 1's block manager port      -> network (fetches time out)
  refused        reject connections to that port with a TCP reset     -> cant_tell (a refusal, TASK_SPEC)
  oom            one reduce task collects ~700 MB into one list (512 MB heap) -> memory
  disk_full      shuffle files go to an 8 MB RAM disk                 -> disk

network_drop, refused and disk_full need root (iptables, mount). Writes manifest.json, driver.log and
executors/<id>.log; the adapter turns them into an incident with a *proposed* gold answer.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

LOG4J = """\
rootLogger.level = info
rootLogger.appenderRef.stderr.ref = console
appender.console.type = Console
appender.console.name = console
appender.console.target = SYSTEM_ERR
appender.console.layout.type = PatternLayout
appender.console.layout.pattern = %d{yy/MM/dd HH:mm:ss} %p %c{1}: %m%n%ex
logger.jetty.name = org.sparkproject.jetty
logger.jetty.level = warn
# PySpark counts as a shell: Spark sets the root level to its gateway logger's level (WARN if unset)
logger.gateway.name = org.apache.spark.api.python.PythonGatewayServer
logger.gateway.level = info
"""

EXPECTED = {"normal": "no_fault", "sigterm": "process_lost", "kill_executor": "cant_tell", "network_drop": "network",
            "refused": "cant_tell", "oom": "memory", "disk_full": "disk"}

JOB = """\
import sys
from pyspark.sql import SparkSession, functions as F
fault, rows, sleep_ms, local_dir = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
b = (SparkSession.builder.master("local-cluster[3,1,1024]").appName("firstfault-local-" + fault)
     .config("spark.executor.memory", "512m").config("spark.ui.enabled", "false")
     .config("spark.sql.adaptive.enabled", "false").config("spark.sql.shuffle.partitions", "12")
     .config("spark.shuffle.io.connectionTimeout", "8s").config("spark.shuffle.io.maxRetries", "1")
     .config("spark.shuffle.io.retryWait", "1s"))
if local_dir:
    b = b.config("spark.local.dir", local_dir)
spark = b.getOrCreate()
if fault == "oom":            # one reduce task collects every row into one list; summing its size keeps it
    df = spark.range(0, rows // 100, 1, 12).selectExpr("0 as k", "repeat(cast(id as string), 4000) as s")
    out = df.groupBy("k").agg(F.collect_list("s").alias("l")).selectExpr("k", "size(l) as n")
    res = out.agg(F.sum("n")).collect()[0][0]
elif fault == "disk_full":   # ~100 MB of hard-to-compress shuffle data for an 8 MB disk
    df = spark.range(0, rows, 1, 12).selectExpr("id", "sha2(cast(id as string), 256) as s")
    res = df.repartition(12, "id").where("length(s) = 64").count()
else:
    df = spark.range(0, rows, 1, 12).selectExpr("id % 5000 as k", "id")
    agg = df.groupBy("k").agg(F.count("*").alias("n"))
    out = agg.selectExpr("k", "n", f"if(k % 400 = 0, reflect('java.lang.Thread', 'sleep', cast({sleep_ms} as bigint)), null) as z")
    # Materialize the reflected expression instead of using a tautological
    # filter that Catalyst could remove, shortening the injection window.
    res = out.agg(F.sum("n"), F.sum(F.length(F.coalesce(F.col("z"), F.lit(""))))).collect()[0][0]
print("firstfault-local result", res, flush=True)
spark.stop()
"""


def _pids(exec_id: str, process_group: int) -> list[int]:
    out = subprocess.run(["pgrep", "-f", f"CoarseGrainedExecutorBackend.*--executor-id {exec_id} "],
                         capture_output=True, text=True).stdout.split()
    pids = []
    for raw in out:
        pid = int(raw)
        try:
            if os.getpgid(pid) == process_group:
                args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\x00")
                if b"org.apache.spark.executor.CoarseGrainedExecutorBackend" in args and b"--executor-id" in args:
                    if args[args.index(b"--executor-id") + 1] == exec_id.encode():
                        pids.append(pid)
        except (ProcessLookupError, FileNotFoundError, PermissionError, IndexError):
            continue
    return pids


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fault", required=True, choices=sorted(EXPECTED))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--python", default=sys.executable, help="a Python with pyspark installed")
    ap.add_argument("--rows", type=int, default=3_000_000)
    ap.add_argument("--sleep-ms", type=int, default=1500)
    ap.add_argument("--delay", type=float, default=1.0, help="seconds after the map stage ends before injecting")
    ap.add_argument("--target", default="1", help="executor id to hit")
    ap.add_argument("--map-timeout", type=float, default=240, help="seconds to wait for map completion")
    ap.add_argument("--job-timeout", type=float, default=600, help="seconds to wait after injection attempt")
    a = ap.parse_args(argv)
    if not a.target.isdigit() or a.map_timeout <= 0 or a.job_timeout <= 0:
        ap.error("target must be numeric and timeouts positive")
    a.out.mkdir(parents=True, exist_ok=False)
    work = Path(tempfile.mkdtemp(prefix="ff-local-"))
    conf = work / "conf"
    conf.mkdir()
    (conf / "log4j2.properties").write_text(LOG4J)
    (work / "job.py").write_text(JOB)
    opt = f"-Dlog4j.configurationFile=file:{conf / 'log4j2.properties'}"
    env = dict(os.environ, SPARK_CONF_DIR=str(conf), PYSPARK_PYTHON=a.python,
               PYSPARK_SUBMIT_ARGS=f'--driver-java-options "{opt}" --conf spark.executor.extraJavaOptions={opt} '
                                   "pyspark-shell")
    env.pop("JAVA_TOOL_OPTIONS", None)
    local_dir = ""
    if a.fault == "disk_full":
        local_dir = str(work / "small-disk")
        os.makedirs(local_dir)
        subprocess.run(["mount", "-t", "tmpfs", "-o", "size=8m", "tmpfs", local_dir], check=True)
        env["SPARK_LOCAL_DIRS"] = local_dir       # standalone executors take their dirs from the cluster, not the conf
    driver_log = (a.out / "driver.log").open("w")
    started = time.time()
    proc = subprocess.Popen([a.python, str(work / "job.py"), a.fault, str(a.rows), str(a.sleep_ms), local_dir],
                            stdout=driver_log, stderr=subprocess.STDOUT, env=env, cwd=work, start_new_session=True)
    injected_at, command, cleanup = None, None, None
    injection_status = "not_applicable" if a.fault == "normal" else "not_confirmed"
    injected_pids = []
    map_finished = False
    if a.fault in ("sigterm", "kill_executor", "network_drop", "refused"):
        deadline = time.time() + a.map_timeout
        port = None
        while time.time() < deadline and proc.poll() is None:
            text = (a.out / "driver.log").read_text(errors="replace")
            m = re.search(rf"BlockManagerId\({a.target}, [^,]+, (\d+)", text)
            port = port or (m.group(1) if m else None)
            if re.search(r"ShuffleMapStage \d+ \(.*\) finished in", text):
                map_finished = True
                break
            time.sleep(0.2)
        if map_finished and proc.poll() is None:
            time.sleep(a.delay)
            if a.fault in ("sigterm", "kill_executor"):
                sig = signal.SIGTERM if a.fault == "sigterm" else signal.SIGKILL
                pids = _pids(a.target, proc.pid)
                for pid in pids:
                    try:
                        os.kill(pid, sig)
                        injected_pids.append(pid)
                    except ProcessLookupError:
                        pass
                if injected_pids:
                    injected_at = time.time()
                    injection_status = "signal_delivered"
                    command = f"kill -{sig.name} {' '.join(map(str, injected_pids))} (executor {a.target})"
            elif port is not None:
                rule = ["-p", "tcp", "--dport", str(port), "-j"] + (["DROP"] if a.fault == "network_drop" else
                                                                   ["REJECT", "--reject-with", "tcp-reset"])
                subprocess.run(["iptables", "-I", "INPUT"] + rule, check=True)
                injected_at = time.time()
                injection_status = "rule_installed"
                command = "iptables -I INPUT " + " ".join(rule)
                cleanup = ["iptables", "-D", "INPUT"] + rule
    timed_out = False
    try:
        proc.wait(timeout=a.job_timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
    finally:
        if cleanup:
            subprocess.run(cleanup, check=False)
        if local_dir:
            subprocess.run(["umount", local_dir], check=False)
    driver_log.close()
    text = (a.out / "driver.log").read_text(errors="replace")
    map_finished = map_finished or bool(re.search(r"ShuffleMapStage \d+ \(.*\) finished in", text))
    if a.fault in ("oom", "disk_full"):
        injection_status = "workload_attempted"  # observed effect still needs log evidence
    app = re.search(r"(app-\d{14}-\d{4})", text)
    spark_home = subprocess.run([a.python, "-c", "import pyspark, os; print(os.path.dirname(pyspark.__file__))"],
                                capture_output=True, text=True).stdout.strip()
    (a.out / "executors").mkdir()
    apps = sorted(glob.glob(os.path.join(spark_home, "work", "app-*")), key=os.path.getmtime)
    app_dir = os.path.join(spark_home, "work", app.group(1)) if app else (apps[-1] if apps else None)
    if app_dir and os.path.getmtime(app_dir) >= started - 5:
        for f in glob.glob(os.path.join(app_dir, "*", "stderr")):
            shutil.copy(f, a.out / "executors" / f"{Path(f).parent.name}.log")
    host = re.search(r"Registering block manager ([\d.]+):\d+ with", text)
    manifest = {"fault": {"type": a.fault, "host": None, "executor": a.target if injected_at else None,
                          "injected_at": injected_at or started, "command": command,
                          "expected_cause": EXPECTED[a.fault], "injection_status": injection_status,
                          "injected_pids": injected_pids, "map_finished": map_finished},
                "app_id": app.group(1) if app else None, "exit_code": proc.returncode, "submitted_at": started,
                "cluster": "local-cluster[3,1,1024], Spark " + subprocess.run(
                    [a.python, "-c", "import pyspark; print(pyspark.__version__)"], capture_output=True,
                    text=True).stdout.strip(), "executor_host": host.group(1) if host else None,
                "workload": {"rows": a.rows, "sleep_ms": a.sleep_ms, "version": "materialized_reduce_v2"},
                "timed_out": timed_out, "result_marker": "firstfault-local result" in text, "synthetic": False,
                "log_utc_offset_s": time.localtime(started).tm_gmtoff}   # Spark logs local time
    (a.out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    shutil.rmtree(work, ignore_errors=True)
    print(textwrap.dedent(f"""\
        wrote {a.out} (exit {proc.returncode}, {len(list((a.out / 'executors').glob('*.log')))} executor logs);
        next: python -m firstfault.spark_logs {a.out}"""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
