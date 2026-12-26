"""The real-log adapter on a small hand-made run folder (log lines in Spark's and Hadoop's default formats)."""

import json

from firstfault import spark_logs

DRIVER = """24/11/20 10:00:00 INFO SparkContext: Running Spark version 3.5.3
24/11/20 10:00:05 INFO YarnClientSchedulerBackend: Application application_1700000000000_0007 has started running.
24/11/20 10:00:31 ERROR TaskSchedulerImpl: Lost executor 2 on worker2: Container killed by YARN for exceeding physical memory limits. 1.9 GB of 1.4 GB physical memory used.
24/11/20 10:00:33 WARN TaskSetManager: Lost task 17.0 in stage 1.0 (TID 210) (worker1 executor 1): FetchFailed(BlockManagerId(2, worker2, 38860, None), shuffleId=0, mapIndex=7, mapId=7, reduceId=17, message=Failed to fetch block)
"""
YARN = """Container: container_1700000000000_0007_01_000003 on worker1_8041
LogAggregationType: AGGREGATED
=============================================================
LogType:stderr
LogLength:300
LogContents:
24/11/20 10:00:32 ERROR ShuffleBlockFetcherIterator: Failed to get block(s) from worker2:38860
java.io.IOException: Connecting to worker2/10.0.0.3:38860 failed
\tat org.apache.spark.network.client.TransportClientFactory.createClient(TransportClientFactory.java:285)
End of LogType:stderr
"""
NM = """2024-11-20 10:00:30,512 WARN org.apache.hadoop.yarn.server.nodemanager.containermanager.monitor.ContainersMonitorImpl: Container [pid=4242,containerID=container_1700000000000_0007_01_000004] is running 512000000B beyond the 'PHYSICAL' memory limit. Killing container.
"""


def run_folder(tmp_path, fault):
    run = tmp_path / "run1"
    (run / "nm").mkdir(parents=True)
    (run / "driver.log").write_text(DRIVER)
    (run / "yarn-logs.txt").write_text(YARN)
    (run / "nm" / "worker2.log").write_text(NM)
    t = 1732096825.0                         # 2024-11-20 10:00:25 UTC, before the kill
    (run / "manifest.json").write_text(json.dumps({"fault": {"type": fault, "host": None, "injected_at": t},
                                                   "app_id": "application_1700000000000_0007"}))
    return run


def test_adapter_orders_lines_across_sources_and_proposes_the_memory_kill(tmp_path):
    inc = spark_logs.build_incident(run_folder(tmp_path, "memory_limit"))
    msgs = [e.message for e in inc.events]
    assert [e.host for e in inc.events] == ["driver", "driver", "worker2", "driver", "worker1", "driver"]
    assert msgs[2].startswith("ContainersMonitorImpl: Container [pid=4242")
    assert msgs[4].endswith("(+2 stack lines)")
    g = inc.meta["gold"]
    assert g["cause"] == "memory" and g["first_fault"] == [inc.events[2].event_id]
    assert inc.meta["synthetic"] is False and inc.meta["gold_status"] == "proposed"


def test_adapter_falls_back_to_cant_tell_when_no_reason_is_logged(tmp_path):
    inc = spark_logs.build_incident(run_folder(tmp_path, "sigterm"))     # no "RECEIVED SIGNAL TERM" line
    g = inc.meta["gold"]
    assert g["cause"] == "cant_tell"
    assert inc.events[int(g["first_fault"][0][1:]) - 1].message.startswith("TaskSchedulerImpl: Lost executor 2")


def test_adapter_reads_a_standalone_run_with_a_clock_offset_and_groups_same_second_matches(tmp_path):
    """inject/local_cluster.py writes executors/<id>.log; log times are local, so the manifest gives the offset."""
    run = tmp_path / "disk"
    (run / "executors").mkdir(parents=True)
    (run / "driver.log").write_text(
        "24/11/20 02:00:00 INFO SparkContext: Running Spark version 3.5.3\n"
        "24/11/20 02:00:09 WARN TaskSetManager: Lost task 5.0 in stage 0.0 (TID 5) (10.0.0.2 executor 2): "
        "java.io.IOException: No space left on device\n")
    (run / "executors" / "2.log").write_text(
        "Spark Executor Command: java -cp ...\n========================================\n"
        "24/11/20 02:00:01 INFO DiskBlockManager: Created local directory at /tmp/spark-1/executor-2\n"
        "24/11/20 02:00:09 ERROR DiskBlockObjectWriter: Uncaught exception: No space left on device\n"
        "java.io.IOException: No space left on device\n\tat java.io.FileOutputStream.writeBytes(Native Method)\n")
    t = 1732096800.0 + 5                     # 10:00:05 UTC = 02:00:05 at UTC-8, before the full disk
    (run / "manifest.json").write_text(json.dumps({"fault": {"type": "disk_full", "host": None, "injected_at": t},
                                                   "executor_host": "10.0.0.2", "log_utc_offset_s": -8 * 3600}))
    inc = spark_logs.build_incident(run)
    by = {e.event_id: e for e in inc.events}
    assert {by[i].component for i in inc.meta["gold"]["first_fault"]} == {"driver", "executor 2"}
    assert inc.meta["gold"]["cause"] == "disk"
    assert by[inc.meta["gold"]["first_fault"][-1]].message.endswith("(+2 stack lines)")
    assert all(e.host == "10.0.0.2" for e in inc.events if e.component == "executor 2")


def test_unconfirmed_injection_cannot_get_gold_from_unrelated_loss(tmp_path):
    run = run_folder(tmp_path, "sigterm")
    m = json.loads((run / "manifest.json").read_text())
    m["fault"]["injection_status"] = "not_confirmed"
    m["exit_code"] = 1
    (run / "manifest.json").write_text(json.dumps(m))
    inc = spark_logs.build_incident(run)
    assert inc.meta["gold_status"] == "injection_unconfirmed"
    assert inc.meta["gold"]["first_fault"] == []
    row = spark_logs.summarize([run])["runs"][0]
    assert row["R1"] is None and row["S1"] is None and row["job_exit_code"] == 1


def test_workload_attempt_without_target_marker_is_unobserved(tmp_path):
    run = run_folder(tmp_path, "oom")
    m = json.loads((run / "manifest.json").read_text())
    m["fault"]["injection_status"] = "workload_attempted"
    m["exit_code"] = 1
    (run / "manifest.json").write_text(json.dumps(m))
    inc = spark_logs.build_incident(run)
    assert inc.meta["gold_status"] == "target_marker_unobserved"
    assert inc.meta["gold"]["first_fault"] == []


def test_failed_normal_run_cannot_be_labeled_no_fault(tmp_path):
    run = run_folder(tmp_path, "normal")
    m = json.loads((run / "manifest.json").read_text())
    m["exit_code"] = 1
    (run / "manifest.json").write_text(json.dumps(m))
    inc = spark_logs.build_incident(run)
    assert inc.meta["gold_status"] == "unexpected_job_failure"
    assert inc.meta["gold"]["cause"] == "cant_tell"


def test_signal_marker_must_match_executor_target(tmp_path):
    run = run_folder(tmp_path, "sigterm")
    (run / "executors").mkdir()
    (run / "executors" / "3.log").write_text("24/11/20 10:00:30 ERROR CoarseGrainedExecutorBackend: RECEIVED SIGNAL TERM\n")
    (run / "executors" / "2.log").write_text("24/11/20 10:00:32 ERROR CoarseGrainedExecutorBackend: RECEIVED SIGNAL TERM\n")
    m = json.loads((run / "manifest.json").read_text())
    m["fault"].update(injection_status="signal_delivered", executor="2")
    (run / "manifest.json").write_text(json.dumps(m))
    inc = spark_logs.build_incident(run)
    by_id = {e.event_id: e for e in inc.events}
    assert by_id[inc.meta["gold"]["first_fault"][0]].component == "executor 2"
    assert inc.meta["observed_target_marker"] is True


def test_yarn_container_to_executor_mapping_is_provenance_not_inferred():
    rows = spark_logs.parse_yarn_logs(YARN, {"container_1700000000000_0007_01_000003": "7"})
    assert rows[0][1] == "worker1"
    assert rows[0][2] == "executor 7"
    assert spark_logs.parse_yarn_logs(YARN)[0][2] == "executor"
