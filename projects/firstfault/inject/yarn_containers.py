"""Bounded Spark-on-YARN feasibility in disposable Docker containers.

Run on an explicitly authorized CI runner, not an existing cluster. Only
the new private Docker network and containers are created or removed.
The only injected fault is SIGTERM to a verified executor of this app.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess as sp
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

IMAGE = "ghcr.io/apache/hadoop:3.3.6@sha256:ede68c4f0e730de6d1cab22cf2a44558bb9c61372b2caf409bbffd70f155fe17"
WORKLOAD = """import org.apache.spark.sql.*;
import static org.apache.spark.sql.functions.*;
public class FirstFaultYarnJob {
    public static void main(String[] args) {
        SparkSession spark = SparkSession.builder().appName("firstfault-yarn").getOrCreate();
        Dataset<Row> df = spark.range(0, 300000, 1, 12).selectExpr("id % 5000 as k", "id");
        Dataset<Row> agg = df.groupBy("k").agg(count("*").alias("n"));
        Dataset<Row> out = agg.selectExpr("k", "n",
          "if(k % 400 = 0, reflect('java.lang.Thread', 'sleep', cast(1500 as bigint)), null) as z");
        Row result = out.agg(sum("n"), sum(length(coalesce(col("z"), lit(""))))).collectAsList().get(0);
        System.out.println("firstfault-yarn result " + result.getLong(0));
        spark.stop();
    }
}
"""
APP = re.compile(r"application_\d+_\d+")
MAP_DONE = re.compile(r"ShuffleMapStage \d+ \(.*\) finished in")


def run(*args, check=True, timeout=90):
    r = sp.run(args, text=True, stdout=sp.PIPE, stderr=sp.STDOUT, timeout=timeout)
    if check and r.returncode != 0:
        raise RuntimeError(f"{args[:3]} exit {r.returncode}: {r.stdout[-2000:]}")
    return r


def xml(path, properties):
    root = ET.Element("configuration")
    for k, v in properties.items():
        p = ET.SubElement(root, "property")
        ET.SubElement(p, "name").text = k
        ET.SubElement(p, "value").text = str(v)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def setup_assets(out):
    import pyspark
    spark = Path(pyspark.__file__).resolve().parent
    conf = out / "conf"
    assets = out / "assets"
    conf.mkdir()
    assets.mkdir()
    xml(conf / "core-site.xml", {"fs.defaultFS": "hdfs://master:9000",
                                "hadoop.tmp.dir": "/tmp/ff-yarn", "hadoop.security.authentication": "simple"})
    xml(conf / "hdfs-site.xml", {"dfs.namenode.name.dir": "file:///tmp/ff-yarn/nn",
        "dfs.datanode.data.dir": "file:///tmp/ff-yarn/dn", "dfs.replication": 1,
        "dfs.permissions.enabled": "false", "dfs.namenode.rpc-bind-host": "0.0.0.0",
        "dfs.datanode.use.datanode.hostname": "true", "dfs.client.use.datanode.hostname": "true",
        "dfs.namenode.datanode.registration.ip-hostname-check": "false"})
    xml(conf / "yarn-site.xml", {"yarn.resourcemanager.hostname": "master",
        "yarn.resourcemanager.bind-host": "0.0.0.0",
        "yarn.nodemanager.resource.memory-mb": 3072, "yarn.nodemanager.resource.cpu-vcores": 2,
        "yarn.scheduler.minimum-allocation-mb": 128, "yarn.scheduler.maximum-allocation-mb": 3072,
        "yarn.nodemanager.vmem-check-enabled": "false", "yarn.nodemanager.pmem-check-enabled": "true",
        "yarn.nodemanager.local-dirs": "/tmp/ff-yarn/local",
        "yarn.nodemanager.log-dirs": "/tmp/ff-yarn/containerlogs",
        "yarn.nodemanager.delete.debug-delay-sec": 3600, "yarn.log-aggregation-enable": "true"})
    (assets / "FirstFaultYarnJob.java").write_text(WORKLOAD)
    run("javac", "--release", "8", "-cp", str(spark / "jars" / "*"),
        "-d", str(assets), str(assets / "FirstFaultYarnJob.java"), timeout=120)
    run("jar", "cf", str(assets / "ff.jar"), "-C", str(assets), "FirstFaultYarnJob.class")
    # Archive contains only the standard, pinned Spark distribution jars.
    with zipfile.ZipFile(assets / "spark-jars.zip", "w", compression=zipfile.ZIP_STORED) as z:
        for p in sorted((spark / "jars").glob("*.jar")):
            z.write(p, p.name)
    return spark, conf, assets


class Cluster:
    def __init__(self, out, spark, conf, assets):
        self.out, self.spark, self.conf, self.assets = out, spark, conf, assets
        suffix = str(os.getpid())
        self.net = f"firstfault-yarn-{suffix}"
        self.nodes = {h: f"firstfault-{h}-{suffix}" for h in ("master", "worker1", "worker2")}
        self.created = []

    def exec(self, host, *args, **kwargs):
        return run("docker", "exec", self.nodes[host], *args, **kwargs)

    def start(self):
        run("docker", "pull", IMAGE, timeout=300)
        run("docker", "network", "create", self.net)
        for h, name in self.nodes.items():
            run("docker", "run", "-d", "--name", name, "--hostname", h, "--network", self.net,
                "--network-alias", h, "-e", "HADOOP_CONF_DIR=/tmp/ff-conf",
                "-e", "HADOOP_LOG_DIR=/tmp/ff-hadoop-logs", "-e", "HADOOP_PID_DIR=/tmp/ff-hadoop-pids",
                "-e", "HADOOP_HEAPSIZE_MAX=512m", "-e", "SPARK_HOME=/opt/spark", "-e", "TZ=UTC",
                "-v", f"{self.conf}:/ff-conf:ro", "-v", f"{self.spark}:/opt/spark:ro",
                "-v", f"{self.assets}:/ff-assets:ro", "--entrypoint", "/bin/bash", IMAGE, "-c", "sleep infinity")
            self.created.append(name)
            self.exec(h, "bash", "-ec",
                'mkdir -p /tmp/ff-hadoop-logs /tmp/ff-hadoop-pids /tmp/ff-conf; '
                'cp -a "${HADOOP_HOME:-/opt/hadoop}/etc/hadoop/." /tmp/ff-conf/; '
                'cp /ff-conf/*.xml /tmp/ff-conf/; test -s /tmp/ff-conf/log4j.properties')
            (self.out / f"{h}-runtime.txt").write_text(self.exec(h, "bash", "-ec",
                'id; java -version; hadoop version; command -v yarn; ls -ld /tmp/ff-conf /tmp/ff-hadoop-logs').stdout)
        topology = {h: run("docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", n).stdout.strip()
                    for h, n in self.nodes.items()}
        assert len(set(topology.values())) == 3 and all(topology.values())
        (self.out / "topology.json").write_text(json.dumps({"image": IMAGE, "distinct_container_ips": topology,
            "physical_hosts": 1, "spark": "3.5.3", "hadoop": "3.3.6"}, indent=2))
        self.exec("master", "hdfs", "namenode", "-format", "-force", "-nonInteractive", timeout=90)
        self.daemon("master", "hdfs", "namenode")
        self.daemon("master", "yarn", "resourcemanager")
        for w in ("worker1", "worker2"):
            self.daemon(w, "hdfs", "datanode")
            self.daemon(w, "yarn", "nodemanager")
        for _ in range(40):
            hdfs = self.exec("master", "hdfs", "dfsadmin", "-report", check=False, timeout=20)
            yarn = self.exec("master", "yarn", "node", "-list", "-all", check=False, timeout=20)
            (self.out / "hdfs-report.txt").write_text(hdfs.stdout)
            (self.out / "yarn-nodes.txt").write_text(yarn.stdout)
            if "Live datanodes (2)" in hdfs.stdout and len(re.findall(r"\bRUNNING\b", yarn.stdout)) >= 2:
                break
            time.sleep(3)
        else:
            raise RuntimeError("two DataNodes and running NodeManagers not observed")
        self.exec("master", "hdfs", "dfsadmin", "-safemode", "wait", timeout=90)
        self.exec("master", "hdfs", "dfs", "-mkdir", "-p", "/tmp", "/ff", "/user")
        self.exec("master", "hdfs", "dfs", "-chmod", "777", "/tmp", "/ff", "/user")
        self.exec("master", "hdfs", "dfs", "-put", "/ff-assets/spark-jars.zip", "/ff/spark-jars.zip", timeout=120)

    def daemon(self, host, binary, name):
        # Foreground Java daemon under a detached Docker exec, with explicit
        # stdout/stderr capture even when the native daemon wrapper fails.
        run("docker", "exec", "-d", self.nodes[host], "bash", "-ec",
            f"exec {binary} {name} > /tmp/ff-hadoop-logs/{name}-foreground.log 2>&1")

    def target(self, app, preferred_worker=None):
        # Only Java processes inside the two disposable worker containers,
        # with exact executor and current application arguments, are eligible.
        for w in ((preferred_worker,) if preferred_worker else ("worker1", "worker2")):
            result = self.exec(w, "ps", "-ww", "-eo", "pid,comm,args", check=False)
            for line in result.stdout.splitlines():
                fields = line.strip().split(None, 2)
                if len(fields) != 3 or not fields[0].isdigit() or fields[1] != "java":
                    continue
                args = fields[2].split()
                if not any(x.endswith("YarnCoarseGrainedExecutorBackend") for x in args):
                    continue
                if "--app-id" not in args or "--executor-id" not in args:
                    continue
                if args[args.index("--app-id")+1] != app:
                    continue
                pid, ex = int(fields[0]), args[args.index("--executor-id")+1]
                # Read only the non-secret YARN container identity from the
                # target process environment, never the whole environment.
                cid = self.exec(w, "bash", "-c", f"tr '\\0' '\\n' < /proc/{pid}/environ | grep '^CONTAINER_ID='",
                                check=False).stdout.strip()
                cid = cid.removeprefix("CONTAINER_ID=")
                if not re.fullmatch(r"container_\S+", cid):
                    cid = None
                return w, pid, ex, cid
        return None

    def collect(self, path, app):
        if app is None:
            return
        # Prefer locally collected log files, with independently known host
        # identity. Save the actual aggregation response separately.
        plain = []
        for w in ("worker1", "worker2"):
            found = self.exec(w, "find", f"/tmp/ff-yarn/containerlogs/{app}", "-name", "stderr", "-type", "f", check=False)
            for file in found.stdout.splitlines():
                if not file.startswith(f"/tmp/ff-yarn/containerlogs/{app}/") or not file.endswith("/stderr"):
                    continue
                cid = Path(file).parent.name
                content = self.exec(w, "cat", file, check=False).stdout
                if content:
                    plain += [f"Container: {cid} on {w}", "LogType:stderr", "LogContents:", content, "End of LogType:stderr"]
        aggregated = self.exec("master", "yarn", "logs", "-applicationId", app, check=False, timeout=120).stdout
        (path / "yarn-logs-aggregated.txt").write_text(aggregated)
        (path / "yarn-logs.txt").write_text("\n".join(plain) if plain else aggregated)
        (path / "log-provenance.json").write_text(json.dumps({"collection": "direct container stderr" if plain else "yarn aggregation"}))
        (path / "nm").mkdir()
        for w in ("worker1", "worker2"):
            (path / "nm" / f"{w}.log").write_text(self.exec(w, "bash", "-c",
                "cat /tmp/ff-hadoop-logs/*nodemanager*.log", check=False).stdout)

    def attempt(self, fault, replicate=1, preferred_worker=None):
        path = self.out / f"{fault}-{replicate}"
        path.mkdir()
        cmd = ["docker", "exec", self.nodes["master"], "/opt/spark/bin/spark-submit",
               "--master", "yarn", "--deploy-mode", "client", "--num-executors", "2", "--executor-cores", "1",
               "--executor-memory", "512m", "--driver-memory", "768m", "--class", "FirstFaultYarnJob"]
        for k, v in {"spark.yarn.archive":"hdfs://master:9000/ff/spark-jars.zip",
            "spark.driver.host":"master", "spark.driver.bindAddress":"0.0.0.0", "spark.ui.enabled":"false",
            "spark.sql.adaptive.enabled":"false", "spark.sql.shuffle.partitions":"12",
            "spark.dynamicAllocation.enabled":"false", "spark.executor.memoryOverhead":"384m",
            "spark.yarn.am.memory":"512m", "spark.yarn.maxAppAttempts":"1"}.items():
            cmd += ["--conf", f"{k}={v}"]
        cmd += ["/ff-assets/ff.jar"]
        started = time.time()
        delivered = False
        target = None
        app = None
        inj_at = None
        timed_out = False
        with (path / "driver.log").open("w") as log:
            proc = sp.Popen(cmd, stdout=log, stderr=sp.STDOUT)
            if fault == "sigterm":
                end = time.time() + 150
                while proc.poll() is None and time.time() < end:
                    text = (path / "driver.log").read_text(errors="replace")
                    m = APP.search(text)
                    if m and MAP_DONE.search(text):
                        app = m.group()
                        target = self.target(app, preferred_worker)
                        if target:
                            host, pid, ex, cid = target
                            delivery = self.exec(host, "kill", "-TERM", str(pid), check=False)
                            delivered = delivery.returncode == 0
                            inj_at = time.time() if delivered else None
                        break
                    time.sleep(.2)
            try:
                proc.wait(timeout=240)
            except sp.TimeoutExpired:
                timed_out = True
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except sp.TimeoutExpired:
                    proc.kill(); proc.wait()
        text = (path / "driver.log").read_text(errors="replace")
        m = APP.search(text)
        app = m.group() if m else app
        if timed_out and app:
            self.exec("master", "yarn", "application", "-kill", app, check=False, timeout=60)
        host, pid, ex, cid = target or (None, None, None, None)
        record = {"fault":{"type":fault,"host":host,"executor":ex,"target_container":cid,
                  "injected_at":inj_at or started,"command":f"docker exec {host} kill -TERM {pid}" if delivered else None,
                  "injection_status":"not_applicable" if fault=="normal" else ("signal_delivered" if delivered else "not_confirmed"),
                  "injected_pids":[pid] if delivered else [],"map_finished":bool(MAP_DONE.search(text)),
                  "preferred_worker":preferred_worker},
                  "container_executor_map":{cid:ex} if cid else {}, "app_id":app, "exit_code":proc.returncode,
                  "submitted_at":started, "synthetic":False, "log_utc_offset_s":0,
                  "cluster":"Hadoop 3.3.6 YARN, 2 separately addressed worker containers on one CI host",
                  "workload":{"rows":300000,"sleep_ms":1500,"version":"yarn-materialized-v2"},
                  "timed_out":timed_out,"result_marker":"firstfault-yarn result" in text}
        (path / "manifest.json").write_text(json.dumps(record, indent=2))
        self.collect(path, app)
        print(f"{fault}: exit {proc.returncode}, injection {record['fault']['injection_status']}", flush=True)

    def cleanup(self):
        for h, name in self.nodes.items():
            if name not in self.created:
                continue
            try:
                text = self.exec(h, "bash", "-c", "tail -n 150 /tmp/ff-hadoop-logs/*.log", check=False, timeout=15).stdout
                (self.out / f"{h}-daemon-tail.log").write_text(text)
            except Exception:
                pass
            run("docker", "rm", "-f", name, check=False, timeout=30)
        run("docker", "network", "rm", self.net, check=False, timeout=30)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--replicates", type=int, choices=(1, 2), default=1)
    a = p.parse_args()
    out = a.out.resolve()
    out.mkdir(parents=True)
    spark, conf, assets = setup_assets(out)
    c = Cluster(out, spark, conf, assets)
    try:
        c.start()
        for i in range(1, a.replicates + 1):
            c.attempt("normal", i)
            # Both worker-targeted replication attempts are retained, even
            # when the intended worker has no eligible executor.
            preferred = f"worker{i}" if a.replicates == 2 else None
            c.attempt("sigterm", i, preferred)
    except Exception as exc:
        (out / "setup-or-run-error.txt").write_text(str(exc))
        raise
    finally:
        c.cleanup()
        # Never package the Spark distribution archive with experiment logs.
        (assets / "spark-jars.zip").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
