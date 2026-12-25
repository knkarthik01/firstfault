"""Run the workload on a Spark-on-YARN cluster, inject one fault on one worker, and collect the logs.

    python inject/inject.py --cluster cluster.json --fault sigterm --out runs/real/sigterm-001

Untested here: it needs a cluster you control (a laptop Docker cluster, a lab cluster or a personal cloud
account; never shared or production systems). cluster.json says how to reach the machines:

    {"submit": "docker exec master",            # prefix for spark-submit and yarn commands
     "on_host": "docker exec {host}",           # prefix for running a command on a worker
     "workers": ["worker1", "worker2", "worker3"],
     "local_dir": "/tmp/hadoop-yarn/nm-local-dir", "iface": "eth0",
     "workload": "/opt/firstfault/workload.py", "nm_log": "/opt/hadoop/logs/yarn-*-nodemanager-*.log"}

Writes manifest.json (what was injected, where and when), driver.log, yarn-logs.txt and nm/<host>.log, which
`python -m firstfault.spark_logs <out>` turns into an incident with a proposed gold answer.
"""

import argparse
import json
import random
import re
import shlex
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).parent
EXEC_PATTERN = "CoarseGrainedExecutorBackend"


def sh(cmd: str, check: bool = True, **kw) -> subprocess.CompletedProcess:
    print("+", cmd, flush=True)
    return subprocess.run(cmd, shell=True, check=check, text=True, **kw)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cluster", type=Path, required=True)
    ap.add_argument("--fault", required=True, choices=sorted(k for k in json.loads((HERE / "faults.json").read_text())
                                                              if not k.startswith("_")))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--delay", type=float, default=25.0, help="seconds after submit before injecting")
    ap.add_argument("--seed", type=int, default=0, help="picks the target worker")
    a = ap.parse_args(argv)
    cluster = json.loads(a.cluster.read_text())
    fault = json.loads((HERE / "faults.json").read_text())[a.fault]
    a.out.mkdir(parents=True, exist_ok=False)
    host = random.Random(a.seed).choice(cluster["workers"])
    fill = {"host": host, "exec_pattern": EXEC_PATTERN, "local_dir": cluster.get("local_dir", ""),
            "iface": cluster.get("iface", "eth0")}

    conf = " ".join(f"--conf {k}={v}" for k, v in fault.get("submit_conf", {}).items())
    args = " ".join(fault.get("workload_args", []))
    submit = (f"{cluster['submit']} spark-submit --master yarn --deploy-mode client --num-executors 3 {conf} "
              f"{cluster['workload']} {args}")
    driver_log = (a.out / "driver.log").open("w")
    proc = subprocess.Popen(submit, shell=True, stdout=driver_log, stderr=subprocess.STDOUT, text=True)
    started = time.time()
    injected_at, command = None, None
    if fault.get("inject"):
        time.sleep(a.delay)
        command = cluster["on_host"].format(host=host) + " sh -c " + shlex.quote(fault["inject"].format(**fill))
        injected_at = time.time()
        sh(command, check=False)
    proc.wait()
    driver_log.close()
    if fault.get("cleanup"):
        sh(cluster["on_host"].format(host=host) + " sh -c " + shlex.quote(fault["cleanup"].format(**fill)), check=False)

    text = (a.out / "driver.log").read_text(errors="replace")
    app = re.search(r"(application_\d+_\d+)", text)
    if app:
        logs = sh(f"{cluster['submit']} yarn logs -applicationId {app.group(1)}", check=False, capture_output=True)
        (a.out / "yarn-logs.txt").write_text(logs.stdout)
    (a.out / "nm").mkdir()
    for w in cluster["workers"]:
        nm = sh(cluster["on_host"].format(host=w) + f" sh -c {shlex.quote('cat ' + cluster['nm_log'])}",
                check=False, capture_output=True)
        (a.out / "nm" / f"{w}.log").write_text(nm.stdout)
    # memory_limit has no command: YARN picks which container to kill, so the adapter matches the kill on any host
    manifest = {"fault": {"type": a.fault, "host": host if fault.get("inject") else None,
                          "injected_at": injected_at or started, "command": command,
                          "expected_cause": fault["expected_cause"]},
                "app_id": app.group(1) if app else None, "submitted_at": started, "exit_code": proc.returncode,
                "workload": {"script": cluster["workload"], "args": args, "conf": fault.get("submit_conf", {})},
                "synthetic": False,
                "log_utc_offset_s": 0}   # set to the cluster's offset from UTC if its logs are not in UTC
    (a.out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(f"wrote {a.out}; next: python -m firstfault.spark_logs {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
